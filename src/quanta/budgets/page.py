"""The page of a product, from a link somebody pasted: its name, price, brand, code, who sells it and the CNPJ. Stores write this in their pages
for search engines (schema.org); the CNPJ is there because the law wants it (Decreto 7.962/2013). One page at a time, only when a person asks; a
store that refuses is not insisted on."""

import json
import re
import threading
import time
from urllib.parse import urljoin, urlsplit

import httpx
from lxml import etree, html

from ..mail.client import MailError, check_host
from . import calc
from .gov import plain
from .proposal import CNPJ

MAX = 6 * 1024 * 1024
# where many sell: the CNPJ at the foot of the page is of the site, not of who sells
MARKETS = ("mercadolivre", "amazon", "magazineluiza", "magalu", "americanas", "submarino", "shoptime", "shopee", "aliexpress", "casasbahia", "pontofrio", "extra", "kabum", "carrefour", "leroymerlin", "madeiramadeira")
AGENT = "Mozilla/5.0 (compatible; LinkPreview/1.0)"
KEEP = 1800
_seen: dict[str, tuple[float, bytes]] = {}
_lock = threading.Lock()


class Unreadable(Exception):
    pass


def fetch(url: str, allow_private: bool = False) -> tuple[str, bytes]:
    """The final address and what is there."""
    with httpx.Client(timeout=20, headers={"User-Agent": AGENT, "Accept": "text/html", "Accept-Language": "pt-BR,pt;q=0.9"}) as c:
        for _ in range(6):
            u = urlsplit(url)
            if u.scheme not in ("http", "https") or not u.hostname or (u.port not in (None, 80, 443) and not allow_private):
                raise Unreadable("este link não é de uma página da internet")
            try:
                check_host(u.hostname, allow_private)  # every hop: a link must not reach the laboratory's own network
            except MailError:
                raise Unreadable("não achei este endereço na internet") from None
            try:
                with c.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code in (401, 403, 429, 503):
                        raise Unreadable("esta loja não deixa programas lerem a página. Preencha à mão e cole um print")
                    if r.status_code != 200:
                        raise Unreadable(f"a página não abriu (erro {r.status_code})")
                    data = b""
                    for part in r.iter_bytes():
                        data += part
                        if len(data) > MAX:
                            raise Unreadable("a página é grande demais para ler")
                    return url, data
            except httpx.HTTPError:
                raise Unreadable("a loja não respondeu. Tente de novo ou preencha à mão") from None
    raise Unreadable("este link não para de mudar de endereço")


def money(v) -> float | None:
    """1234.5, "1.234,50", "R$ 1.234,50" or "1234.50"."""
    s = re.sub(r"[^\d.,]", "", str(v if v is not None else ""))
    if not s:
        return None
    if "," in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s) and isinstance(v, str) and "R$" in v:
        s = s.replace(".", "")
    try:
        return round(float(s), 4) or None
    except ValueError:
        return None


def _walk(x):
    if isinstance(x, list):
        for i in x:
            yield from _walk(i)
    elif isinstance(x, dict):
        yield x
        for k in ("@graph", "mainEntity", "itemListElement", "hasVariant"):
            yield from _walk(x.get(k))


def _text(x) -> str:
    if isinstance(x, list):
        x = x[0] if x else ""
    if isinstance(x, dict):
        x = x.get("name") or x.get("@value") or ""
    return re.sub(r"\s+", " ", str(x or "")).strip()


def _is(x: dict, kind: str) -> bool:
    t = x.get("@type")
    return kind in (t if isinstance(t, list) else [t])


def _core(url: str) -> str:
    return re.sub(r"^(www|produto|lista|m)\.", "", (urlsplit(url).hostname or "").lower()).split(".")[0]


def host(url: str) -> str:
    return re.sub(r"^www\.", "", urlsplit(url).hostname or "")


def market(url: str) -> bool:
    return _core(url) in MARKETS


def _itself(seller: str, url: str) -> bool:
    """Whether the site is the one selling: "Amazon.com.br", "KaBuM!", "Magalu"."""
    s, core = re.sub(r"[^a-z0-9]", "", plain(seller)), _core(url)
    return bool(s) and (s.startswith(core) or s in ("magalu", "magazineluiza") and core in ("magalu", "magazineluiza"))


def _known(tree, out: dict) -> None:
    """Two big ones that don't say everything in the usual way (seen in real pages on 14/12/2026)."""
    def first(*paths: str) -> str:
        return next((t for p in paths for e in tree.xpath(p) if (t := _text(e.text_content()))), "")
    core = _core(out["url"])
    if core == "mercadolivre":
        s = first('//*[contains(@class,"ui-pdp-seller-summary__header__title")]', '//*[contains(@class,"ui-pdp-seller__header__title")]')
        out["seller"] = re.sub(r"^(loja oficial|vendido por)\s*", "", s, flags=re.I).strip() or out["seller"]
    elif core == "amazon":
        out["name"] = first('//*[@id="productTitle"]')[:300] or re.sub(r"\s*:\s*Amazon\.com\.br.*$", "", out["name"])
        out["seller"] = first('//a[@id="sellerProfileTriggerId"]') or ("Amazon.com.br" if "Amazon.com.br" in first('//*[@id="merchantInfoFeature_feature_div"]') else out["seller"])
        out["price"] = out["price"] or money(first(*(f'//*[@id="{i}"]//*[contains(@class,"a-price") and not(contains(@class,"a-text-price"))]//*[contains(@class,"a-offscreen")]' for i in ("corePrice_feature_div", "corePriceDisplay_desktop_feature_div"))))
        if re.search(r"\bpix\b|à vista", first('//*[@id="oneTimePaymentPrice_feature_div"]'), re.I) and (m := re.search(r"total parcelado\s*(R\$\s*[\d.]+,\d\d)", _text(tree.text_content()))):
            full = money(m.group(1))
            out["full"] = full if out["price"] and full and full > out["price"] else None  # what is asked is only for who pays at once


def short(url: str) -> str:
    """Without the trail of advertising that stores hang on their links."""
    u = urlsplit(url.strip())
    if len(u.query) > 300 or re.search(r"(^|&)(utm_|gclid|fbclid|srsltid)", u.query):
        keep = [x for x in u.query.split("&") if not re.match(r"utm_|gclid|fbclid|gad_|gbraid|wbraid|srsltid", x)]
        u = u._replace(query="&".join(keep) if len("&".join(keep)) <= 300 else "")
    return u._replace(fragment="").geturl()[:1000]


def read(data: bytes, url: str, charset: str = "") -> dict:
    """No network here. What isn't found stays empty. `charset`: when it is known, whatever the page says."""
    out = {"url": url, "host": host(url), "name": "", "price": None, "brand": "", "ean": "", "seller": "", "cnpj": "", "available": None, "from": None, "full": None, "market": market(url)}
    try:
        head = data[:4000].lower()
        m = re.search(rb"charset=[\"']?([\w-]+)", head)
        tree = html.fromstring(data, parser=html.HTMLParser(encoding=charset or (m.group(1).decode() if m else "utf-8")))
    except (etree.ParserError, etree.XMLSyntaxError, LookupError, ValueError):
        return out

    for s in tree.xpath('//script[contains(@type,"ld+json")]/text()'):
        try:
            found = list(_walk(json.loads(s, strict=False)))
        except (ValueError, RecursionError):
            continue
        for x in found:
            if not _is(x, "Product") and not _is(x, "ProductGroup") or out["price"]:
                continue
            out["name"] = out["name"] or _text(x.get("name"))
            out["brand"] = out["brand"] or _text(x.get("brand"))
            out["ean"] = out["ean"] or next((re.sub(r"\D", "", str(x[k])) for k in ("gtin13", "gtin", "gtin14", "gtin12", "gtin8", "ean") if x.get(k)), "")
            offers = x.get("offers")
            for o in offers if isinstance(offers, list) else [offers]:
                if not isinstance(o, dict) or (o.get("priceCurrency") or "BRL") != "BRL":
                    continue
                spec = o.get("priceSpecification")
                spec = spec[0] if isinstance(spec, list) and spec else spec if isinstance(spec, dict) else {}
                p = money(o.get("price") or o.get("lowPrice") or (spec or {}).get("price"))
                if p and (out["price"] is None or p < out["price"]):
                    out["price"], out["from"] = p, "AggregateOffer" in str(o.get("@type")) and o.get("lowPrice") != o.get("highPrice")
                    out["seller"] = _text(o.get("seller"))
                    out["available"] = None if not o.get("availability") else bool(re.search(r"InStock|LimitedAvailability|PreOrder|OnlineOnly", str(o["availability"])))

    def meta(*names: str) -> str:
        for n in names:
            if v := tree.xpath("//meta[@property=$n or @name=$n or @itemprop=$n]/@content", n=n):
                return str(v[0]).strip()
        return ""
    out["name"] = (out["name"] or _text(next(iter(tree.xpath('//*[@itemprop="name"]/text()')), "")) or meta("og:title") or _text(next(iter(tree.xpath("//title/text()")), "")))[:300]
    if not out["price"] and (meta("product:price:currency", "og:price:currency", "priceCurrency") or "BRL") == "BRL":
        out["price"] = money(meta("product:price:amount", "og:price:amount", "price", "twitter:data1"))
        if not out["price"] and (v := tree.xpath('//*[@itemprop="price"]')):
            out["price"] = money(v[0].get("content") or v[0].text_content())
    out["brand"] = (out["brand"] or meta("product:brand", "og:brand", "brand"))[:100]
    etree.strip_elements(tree, "script", "style", "noscript", with_tail=False)
    _known(tree, out)
    ids = [c for c in (re.sub(r"\D", "", x) for x in CNPJ.findall(tree.text_content())) if len(c) == 14 and calc.cnpj_valid(c)]
    out["cnpj"] = ids[-1] if ids else ""  # at the foot of the page
    if out["market"] and not _itself(out["seller"], url):
        out["cnpj"] = ""
    out["seller"] = (out["seller"] or ("" if out["market"] else meta("og:site_name")) or out["host"])[:200]
    if not 7 < len(out["ean"]) < 15:
        out["ean"] = ""
    return out


def look(url: str, allow_private: bool = False) -> dict:
    """Reads it and keeps the page for half an hour: if the price is used, the page goes along as proof."""
    final, data = fetch(url.strip(), allow_private)
    found = read(data, final)
    with _lock:
        now = time.time()
        for k in [k for k, (t, _) in _seen.items() if now - t > KEEP] + list(_seen)[:max(0, len(_seen) - 30)]:
            _seen.pop(k, None)
        _seen[final] = _seen[url.strip()] = (now, data)
    return found


def kept(url: str) -> bytes | None:
    with _lock:
        hit = _seen.get(url.strip())
    return hit[1] if hit and time.time() - hit[0] < KEEP else None
