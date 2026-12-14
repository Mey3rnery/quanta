"""Calendar backends with one small interface:

    calendars() -> [{"id", "name"}]
    events(start, end) -> [Ev]
    put(remote_id | None, uid, item) -> remote_id   (create or update)
    delete(remote_id)
"""

import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote, urlencode, urlsplit

import httpx
from icalendar import Calendar as ICal
from icalendar import Event as IEvent


class CalError(Exception):
    pass


@dataclass
class Item:
    """A Quanta item to place in someone's calendar."""

    title: str
    start: datetime
    end: datetime
    location: str = ""
    description: str = ""
    url: str = ""
    all_day: bool = False  # then start and end are midnights in UTC, and the end is the day after the last one


@dataclass
class Ev:
    remote_id: str
    title: str
    start: datetime
    end: datetime
    all_day: bool = False
    location: str = ""


def _aware(v) -> tuple[datetime, bool]:
    """icalendar/JSON value → (UTC datetime, all_day)."""
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=UTC)).astimezone(UTC), False
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, tzinfo=UTC), True
    raise CalError(f"bad date {v!r}")


# ================================================================ CalDAV


class CalDAV:
    def __init__(self, url: str, username: str, password: str, calendar_id: str = "", allow_http: bool = False):
        import caldav

        self.calendar_id = calendar_id
        if urlsplit(url).scheme != "https" and not allow_http:
            raise CalError("use an https:// CalDAV address")
        try:
            self.client = caldav.DAVClient(url=url, username=username, password=password, timeout=20,
                                           require_tls=not allow_http)
        except Exception as e:
            raise CalError(f"CalDAV: {e}") from None

    def _err(self, e: Exception) -> CalError:
        msg = str(e) or e.__class__.__name__
        if "401" in msg or "Unauthorized" in msg or "AuthorizationError" in e.__class__.__name__:
            return CalError("CalDAV login failed (check user and app password)")
        return CalError(f"CalDAV: {msg[:300]}")

    def calendars(self) -> list[dict]:
        try:
            out = []
            for c in self.client.principal().calendars():
                try:
                    name = c.get_display_name() or str(c.url).rstrip("/").rsplit("/", 1)[-1]
                except Exception:
                    name = str(c.url)
                out.append({"id": str(c.url), "name": name})
            return out
        except Exception as e:
            raise self._err(e) from None

    def _cal(self):
        if not self.calendar_id:
            raise CalError("no calendar chosen")
        return self.client.calendar(url=self.calendar_id)

    def events(self, start: datetime, end: datetime) -> list[Ev]:
        try:
            found = self._cal().search(start=start, end=end, event=True, expand=True)
        except Exception as e:
            raise self._err(e) from None
        out = []
        for obj in found:
            cal = ICal.from_ical(obj.data)
            for comp in cal.walk("VEVENT"):
                s, all_day = _aware(comp.decoded("DTSTART"))
                if comp.get("DTEND") is not None:
                    e_, _ = _aware(comp.decoded("DTEND"))
                elif comp.get("DURATION") is not None:
                    e_ = s + comp.decoded("DURATION")
                else:
                    e_ = s + (timedelta(days=1) if all_day else timedelta(hours=1))
                rid = str(comp.get("UID", ""))
                if comp.get("RECURRENCE-ID") is not None:
                    rid += f"#{_aware(comp.decoded('RECURRENCE-ID'))[0].isoformat()}"
                out.append(Ev(rid, str(comp.get("SUMMARY", "")), s, e_, all_day, str(comp.get("LOCATION", ""))))
        return out

    @staticmethod
    def _ical(uid: str, item: Item) -> str:
        cal = ICal()
        cal.add("prodid", "-//Quanta//Calendar sync//EN")
        cal.add("version", "2.0")
        ev = IEvent()
        ev.add("uid", uid)
        ev.add("dtstamp", datetime.now(UTC))
        start, end = item.start.astimezone(UTC), item.end.astimezone(UTC)
        ev.add("dtstart", start.date() if item.all_day else start)
        ev.add("dtend", end.date() if item.all_day else end)
        ev.add("summary", item.title)
        if item.location:
            ev.add("location", item.location)
        desc = "\n".join(x for x in (item.description, item.url) if x)
        if desc:
            ev.add("description", desc)
        if item.url:
            ev.add("url", item.url)
        cal.add_component(ev)
        return cal.to_ical().decode()

    def put(self, remote_id: str | None, uid: str, item: Item) -> str:
        cal = self._cal()
        data = self._ical(uid, item)
        try:
            if remote_id:
                try:
                    ev = cal.event_by_uid(remote_id)
                    ev.data = data
                    ev.save()
                    return remote_id
                except Exception:
                    pass  # deleted on the other side: create again
            cal.add_event(data)
            return uid
        except Exception as e:
            raise self._err(e) from None

    def delete(self, remote_id: str) -> None:
        try:
            self._cal().event_by_uid(remote_id).delete()
        except Exception:
            pass  # already gone


# ================================================================ OAuth helpers (Google / Microsoft)

OAUTH = {
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "openid email https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly",
        "extra": {"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
    },
    "microsoft": {
        "authorize": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        "scope": "offline_access openid email User.Read Calendars.ReadWrite",
        "extra": {"response_mode": "query"},
    },
}


def authorize_url(provider: str, client_id: str, redirect_uri: str, state: str, tenant: str = "common") -> str:
    o = OAUTH[provider]
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": o["scope"],
              "state": state, **o["extra"]}
    return o["authorize"].format(tenant=tenant) + "?" + urlencode(params)


def exchange_code(http: httpx.Client, provider: str, client_id: str, client_secret: str, code: str,
                  redirect_uri: str, tenant: str = "common") -> dict:
    r = http.post(OAUTH[provider]["token"].format(tenant=tenant), data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": client_id, "client_secret": client_secret,
    })
    if r.status_code >= 400:
        raise CalError(f"{provider} refused the authorization: {r.text[:200]}")
    tok = r.json()
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    return tok


class _OAuthBase:
    provider = ""

    def __init__(self, http: httpx.Client, tokens: dict, client_id: str, client_secret: str, calendar_id: str = "",
                 tenant: str = "common", on_tokens=None):
        self.http, self.tokens, self.calendar_id = http, tokens, calendar_id
        self.client_id, self.client_secret, self.tenant = client_id, client_secret, tenant
        self.on_tokens = on_tokens  # called with refreshed tokens so they get saved

    def _token(self) -> str:
        if time.time() < self.tokens.get("expires_at", 0):
            return self.tokens["access_token"]
        if not self.tokens.get("refresh_token"):
            raise CalError("authorization expired: connect the account again")
        r = self.http.post(OAUTH[self.provider]["token"].format(tenant=self.tenant), data={
            "grant_type": "refresh_token", "refresh_token": self.tokens["refresh_token"],
            "client_id": self.client_id, "client_secret": self.client_secret,
        })
        if r.status_code >= 400:
            raise CalError("authorization expired or revoked: connect the account again")
        new = r.json()
        self.tokens.update(access_token=new["access_token"], expires_at=time.time() + int(new.get("expires_in", 3600)) - 60)
        if new.get("refresh_token"):
            self.tokens["refresh_token"] = new["refresh_token"]
        if self.on_tokens:
            self.on_tokens(self.tokens)
        return self.tokens["access_token"]

    def _req(self, method: str, url: str, **kw):
        r = self.http.request(method, url, headers={"Authorization": f"Bearer {self._token()}"}, **kw)
        if r.status_code == 404 and method == "DELETE":
            return None
        if r.status_code >= 400:
            raise CalError(f"{self.provider} calendar error {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else None


# ================================================================ Google Calendar


class Google(_OAuthBase):
    provider = "google"
    API = "https://www.googleapis.com/calendar/v3"

    def calendars(self) -> list[dict]:
        data = self._req("GET", f"{self.API}/users/me/calendarList", params={"minAccessRole": "writer"})
        return [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary", c["id"]), "primary": c.get("primary", False)}
                for c in data.get("items", [])]

    def _base(self) -> str:
        return f"{self.API}/calendars/{quote(self.calendar_id or 'primary', safe='')}/events"

    def events(self, start: datetime, end: datetime) -> list[Ev]:
        out, page = [], None
        while True:
            params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                      "maxResults": "2500", "orderBy": "startTime"}
            if page:
                params["pageToken"] = page
            data = self._req("GET", self._base(), params=params)
            for e in data.get("items", []):
                if e.get("status") == "cancelled":
                    continue
                s, e_ = e["start"], e["end"]
                all_day = "date" in s
                st = datetime.fromisoformat(s["date"]).replace(tzinfo=UTC) if all_day else datetime.fromisoformat(s["dateTime"])
                en = datetime.fromisoformat(e_["date"]).replace(tzinfo=UTC) if all_day else datetime.fromisoformat(e_["dateTime"])
                out.append(Ev(e["id"], e.get("summary", ""), st, en, all_day, e.get("location", "")))
            page = data.get("nextPageToken")
            if not page:
                return out

    def put(self, remote_id: str | None, uid: str, item: Item) -> str:
        def when(d: datetime) -> dict:
            # both keys, so that an event can turn from timed into all-day and back
            return {"date": d.date().isoformat(), "dateTime": None} if item.all_day else {"dateTime": d.isoformat()}

        body = {
            "summary": item.title, "location": item.location,
            "description": "\n".join(x for x in (item.description, item.url) if x),
            "start": when(item.start), "end": when(item.end),
            "extendedProperties": {"private": {"quanta_uid": uid}},
        }
        if remote_id:
            try:
                return self._req("PATCH", f"{self._base()}/{quote(remote_id)}", json=body)["id"]
            except CalError as e:
                if " 404" not in str(e) and " 410" not in str(e):
                    raise
        return self._req("POST", self._base(), json=body)["id"]

    def delete(self, remote_id: str) -> None:
        try:
            self._req("DELETE", f"{self._base()}/{quote(remote_id)}")
        except CalError as e:
            if " 410" not in str(e):
                raise


# ================================================================ Microsoft 365 / Outlook (Graph)


class Microsoft(_OAuthBase):
    provider = "microsoft"
    API = "https://graph.microsoft.com/v1.0"

    def calendars(self) -> list[dict]:
        data = self._req("GET", f"{self.API}/me/calendars")
        return [{"id": c["id"], "name": c.get("name", ""), "primary": c.get("isDefaultCalendar", False)}
                for c in data.get("value", []) if c.get("canEdit", True)]

    def _cal(self) -> str:
        return f"{self.API}/me/calendars/{self.calendar_id}" if self.calendar_id else f"{self.API}/me/calendar"

    def events(self, start: datetime, end: datetime) -> list[Ev]:
        out = []
        url = f"{self._cal()}/calendarView"
        params = {"startDateTime": start.astimezone(UTC).isoformat(), "endDateTime": end.astimezone(UTC).isoformat(),
                  "$top": "500", "$select": "id,subject,start,end,isAllDay,location,isCancelled"}
        while url:
            data = self._req("GET", url, params=params)
            params = None  # nextLink already carries them
            for e in data.get("value", []):
                if e.get("isCancelled"):
                    continue
                st = datetime.fromisoformat(e["start"]["dateTime"][:26]).replace(tzinfo=UTC)
                en = datetime.fromisoformat(e["end"]["dateTime"][:26]).replace(tzinfo=UTC)
                out.append(Ev(e["id"], e.get("subject", ""), st, en, e.get("isAllDay", False),
                              (e.get("location") or {}).get("displayName", "")))
            url = data.get("@odata.nextLink")
        return out

    def put(self, remote_id: str | None, uid: str, item: Item) -> str:
        body = {
            "subject": item.title,
            "body": {"contentType": "text", "content": "\n".join(x for x in (item.description, item.url) if x)},
            "start": {"dateTime": item.start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
            "end": {"dateTime": item.end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
            "location": {"displayName": item.location},
            "transactionId": uid if not remote_id else None,
            "isAllDay": item.all_day or None,
        }
        body = {k: v for k, v in body.items() if v is not None}
        if remote_id:
            try:
                return self._req("PATCH", f"{self.API}/me/events/{remote_id}", json=body)["id"]
            except CalError as e:
                if " 404" not in str(e):
                    raise
                body["transactionId"] = uid
        return self._req("POST", f"{self._cal()}/events", json=body)["id"]

    def delete(self, remote_id: str) -> None:
        self._req("DELETE", f"{self.API}/me/events/{remote_id}")

