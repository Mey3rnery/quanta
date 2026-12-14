"""Polls, events and voice notes inside messages."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from ..db import utcnow
from .models import Message

AUDIO_TYPES = ("audio/webm", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav", "audio/aac")


class PollIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    options: list[str] = Field(min_length=2, max_length=20)
    multiple: bool = False
    anonymous: bool = False
    closes_at: datetime | None = None

    @field_validator("options")
    @classmethod
    def _opts(cls, v: list[str]) -> list[str]:
        clean = [o.strip()[:200] for o in v if o.strip()]
        if len(clean) < 2:
            raise ValueError("a poll needs at least two options")
        if len({o.lower() for o in clean}) != len(clean):
            raise ValueError("options must be different")
        return clean


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start: datetime
    end: datetime | None = None
    location: str = Field("", max_length=300)
    description: str = Field("", max_length=5000)
    url: str = Field("", max_length=500)  # video call / page

    @model_validator(mode="after")
    def _times(self):
        if self.start.tzinfo is None or (self.end and self.end.tzinfo is None):
            raise ValueError("start/end need a time zone")
        if self.end and self.end <= self.start:
            raise ValueError("end must be after start")
        if self.url and not self.url.startswith(("https://", "http://")):
            raise ValueError("url must start with http(s)://")
        return self


class VoiceIn(BaseModel):
    duration: float = Field(gt=0, le=60 * 30)


def validate_meta(kind: str, raw: str, files) -> dict | None:
    """Parse and check the structured part of poll / event / voice messages."""
    if kind in ("text", "code"):
        return None
    try:
        data = json.loads(raw or "{}")
        if kind == "poll":
            m = PollIn.model_validate(data)
            return {
                "question": m.question,
                "options": [{"id": i + 1, "text": t} for i, t in enumerate(m.options)],
                "multiple": m.multiple, "anonymous": m.anonymous,
                "closes_at": m.closes_at.isoformat() if m.closes_at else None, "closed": False,
            }
        if kind == "event":
            m = EventIn.model_validate(data)
            end = m.end or (m.start + timedelta(hours=1))
            return {"title": m.title, "start": m.start.isoformat(), "end": end.isoformat(),
                    "location": m.location, "description": m.description, "url": m.url}
        if kind == "voice":
            m = VoiceIn.model_validate(data)
            if len(files) != 1 or (files[0].content_type or "").split(";")[0] not in AUDIO_TYPES:
                raise HTTPException(422, "a voice message needs exactly one audio file")
            return {"duration": round(m.duration, 1)}
    except (ValueError, ValidationError) as e:
        raise HTTPException(422, f"invalid {kind}: {e}") from None
    raise HTTPException(422, "unknown message kind")


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def poll_closed(meta: dict) -> bool:
    return bool(meta.get("closed") or (meta.get("closes_at") and _dt(meta["closes_at"]) <= utcnow()))


def poll_view(m: Message, me_id: int | None) -> dict:
    meta = m.meta or {}
    anon = meta.get("anonymous", False)
    options = []
    for o in meta.get("options", []):
        voters = [v.user for v in m.votes if v.option_id == o["id"]]
        options.append({
            "id": o["id"], "text": o["text"], "votes": len(voters),
            "voters": [] if anon else [u.display_name for u in voters],
        })
    return {
        "question": meta.get("question", ""), "options": options,
        "multiple": meta.get("multiple", False), "anonymous": anon,
        "closes_at": meta.get("closes_at"), "closed": poll_closed(meta),
        "total_voters": len({v.user_id for v in m.votes}),
        "my_votes": sorted(v.option_id for v in m.votes if v.user_id == me_id),
    }


def _utc(s: str) -> str:
    """ISO time with offset → iCalendar/Google UTC form (20261210T130000Z)."""
    return _dt(s).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def calendar_links(ev: dict) -> dict:
    """One-click "add to calendar" links that need no account linking."""
    details = "\n".join(x for x in (ev.get("description", ""), ev.get("url", "")) if x)
    google = "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": ev["title"], "dates": f"{_utc(ev['start'])}/{_utc(ev['end'])}",
        "details": details, "location": ev.get("location", ""),
    })
    outlook = "https://outlook.office.com/calendar/0/deeplink/compose?" + urlencode({
        "path": "/calendar/action/compose", "rru": "addevent", "subject": ev["title"],
        "startdt": ev["start"], "enddt": ev["end"], "body": details, "location": ev.get("location", ""),
    })
    maps = ("https://www.openstreetmap.org/search?query=" + quote(ev["location"])) if ev.get("location") else ""
    return {"google": google, "outlook": outlook, "map": maps}


def event_view(m: Message, me_id: int | None) -> dict:
    ev = dict(m.meta or {})
    by = {"yes": [], "maybe": [], "no": []}
    mine = None
    for r in m.rsvps:
        by[r.status].append(r.user.display_name)
        if r.user_id == me_id:
            mine = r.status
    return {**ev, "rsvp": by, "my_rsvp": mine, "links": calendar_links(ev)}


def extras(m: Message, me_id: int | None) -> dict:
    if m.deleted_at or not m.meta:
        return {}
    if m.kind == "poll":
        return {"poll": poll_view(m, me_id)}
    if m.kind == "event":
        return {"event": event_view(m, me_id)}
    if m.kind == "voice":
        return {"voice": {"duration": m.meta.get("duration")}}
    if m.kind == "sticker":
        return {"sticker": {"kind": m.meta.get("kind"), "media_type": m.meta.get("media_type"),
                            "name": m.meta.get("name", ""), "url": f"/api/chat/messages/{m.id}/sticker"}}
    return {}


def event_ics(m: Message, host: str, public_url: str) -> str:
    from ..equipment.ical import _esc, _fold

    ev = m.meta
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    desc = "\n".join(x for x in (ev.get("description", ""), ev.get("url", ""), f"{public_url}/chat/{m.conversation_id}") if x)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Quanta//Chat event//EN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:chat-event-{m.id}@{host}", f"DTSTAMP:{stamp}",
        f"DTSTART:{_utc(ev['start'])}", f"DTEND:{_utc(ev['end'])}", f"SUMMARY:{_esc(ev['title'])}",
        f"LOCATION:{_esc(ev.get('location', ''))}", f"DESCRIPTION:{_esc(desc)}",
    ]
    if ev.get("url"):
        lines.append(f"URL:{ev['url']}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
