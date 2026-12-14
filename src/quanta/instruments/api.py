"""Instruments: the "Weigh" button, the last reading of a multimeter, and what goes into the meters by itself.

The instrument is wired either to the computer where this server runs (or is on its network), or to the computer of whoever
clicks; then the page only carries bytes (`talk` says what to send) and the answer is read here all the same. What the instrument
sent is kept exactly as it came, with who, when and which one."""

import base64
import binascii
import logging
import threading
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db
from ..core.models import User
from ..db import utcnow
from ..equipment.models import Equipment
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab
from ..maintenance import service as meters
from ..maintenance.api import SensorIn, new_channel
from ..maintenance.models import SensorChannel
from . import transport
from .dialects import DIALECTS, PRESETS, PROBES, Parsed, _complete, identity, recognise
from .models import Feed, Instrument, Measure
from .transport import Trouble

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
WAIT = {"read": 12.0, "peek": 2.5, "tare": 8.0, "zero": 8.0, "who": 2.5}


class Conn(BaseModel):
    kind: Literal["serial", "tcp", "usb", "demo"]
    port: str | int = ""
    host: str = Field("", max_length=200)
    baud: int = Field(9600, ge=50, le=4_000_000)
    bits: Literal[7, 8] = 8
    parity: Literal["N", "E", "O", "M", "S"] = "N"
    stop: Literal[1, 2] = 1
    flow: Literal["none", "hw", "sw"] = "none"
    unit: int = Field(1, ge=0, le=255)  # Modbus

    @model_validator(mode="after")
    def _enough(self):
        if self.kind == "tcp" and not (self.host and str(self.port).isdigit() and 0 < int(self.port) < 65536):
            raise ValueError("falta o endereço do instrumento na rede e a porta")
        if self.kind == "usb" and not str(self.port).startswith("/dev/usbtmc"):
            raise ValueError("escolha o instrumento USB da lista")
        return self


class Quantity(BaseModel):
    name: Name
    command: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    unit: str = Field("", max_length=20)


class InstrumentIn(BaseModel):
    lab_id: int
    equipment_id: int | None = None
    name: Name
    dialect: str
    where: Literal["server", "here"] = "server"
    conn: Conn
    quantities: list[Quantity] = Field([], max_length=40)
    active: bool = True

    @model_validator(mode="after")
    def _fits(self):
        d = DIALECTS.get(self.dialect)
        if d is None:
            raise ValueError("tipo de instrumento desconhecido")
        if d.family != "balance" and not self.quantities:
            raise ValueError("diga pelo menos uma grandeza e o comando que a lê")
        if len({q.name for q in self.quantities}) < len(self.quantities):
            raise ValueError("há duas grandezas com o mesmo nome")
        if self.where == "here" and (self.conn.kind != "serial" or d.family == "modbus"):
            raise ValueError("ligado ao computador de quem usa, só pela porta serial")
        if self.where == "server" and self.conn.kind == "serial" and not str(self.conn.port):
            raise ValueError("escolha a porta")
        return self


class FeedIn(BaseModel):
    channel_id: int | None = None  # none: a new meter of the equipment
    quantity: str = Field("", max_length=100)
    every: int = Field(60, ge=5, le=86400)


def _one(db: Session, iid: int, user: User, staff: bool = False) -> Instrument:
    i = db.get(Instrument, iid)
    if i is None or not (user.can("admin") or lab_role(i.lab, user)):
        raise HTTPException(404, "instrumento não encontrado")
    if staff and not is_lab_staff(i.lab, user):
        raise HTTPException(403, "só o chefe, o técnico ou o administrador muda os instrumentos")
    return i


def _check(db: Session, user: User, data: InstrumentIn) -> None:
    lab = db.get(Lab, data.lab_id)
    if lab is None or not is_lab_staff(lab, user):
        raise HTTPException(403, "só o chefe, o técnico ou o administrador do laboratório cadastra instrumentos")
    e = db.get(Equipment, data.equipment_id) if data.equipment_id else None
    if data.equipment_id and (e is None or e.lab_id != data.lab_id):
        raise HTTPException(422, "esse equipamento não é deste laboratório")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _ask(i: Instrument, what: str, quantity: str = "") -> bytes:
    d = DIALECTS[i.dialect]
    if d.family == "balance":
        return getattr(d, what)
    if what not in ("read", "peek"):
        return d.who if what == "who" else b""
    q = next((q for q in i.quantities if q["name"] == quantity), None) or (i.quantities[0] if i.quantities and not quantity else None)
    if q is None:
        raise HTTPException(404, "essa grandeza não está mais cadastrada neste instrumento")
    return q["command"].encode("latin-1", "replace") + b"\n"


def _out(i: Instrument, user: User, db: Session) -> dict:
    d = DIALECTS[i.dialect]
    names = {c.id: c.name for c in db.scalars(select(SensorChannel).where(SensorChannel.id.in_([f.channel_id for f in i.feeds])))} if i.feeds else {}
    return {
        "id": i.id, "lab_id": i.lab_id, "lab_code": i.lab.code, "equipment_id": i.equipment_id, "equipment": i.equipment.name if i.equipment else "",
        "name": i.name, "dialect": i.dialect, "family": d.family, "label": d.label, "where": i.where, "conn": i.conn, "quantities": i.quantities,
        "identity": i.identity, "active": i.active, "can_edit": is_lab_staff(i.lab, user),
        # for the page that carries the bytes itself
        "talk": {k: _b64(getattr(d, k)) for k in ("read", "peek", "tare", "zero", "who")} if i.where == "here" and d.family == "balance" else {},
        "listens": i.dialect == "listen", "can_tare": bool(d.tare),
        "feeds": [{"id": f.id, "channel_id": f.channel_id, "channel": names.get(f.channel_id, ""), "quantity": f.quantity, "every": f.every,
                   "last_at": f.last_at, "error": f.error} for f in i.feeds],
    }


# ---------------------------------------------------------------- register


@router.get("/instruments")
def instruments(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Instrument).order_by(Instrument.name))
    return [_out(i, user, db) for i in rows if user.can("admin") or lab_role(i.lab, user)]


@router.get("/instruments/kinds")
def kinds():
    return {"dialects": [{"key": d.key, "label": d.label, "family": d.family, "serial": d.serial, "help": d.help} for d in DIALECTS.values()], "presets": PRESETS,
            # for the page to look for it on the computer of whoever clicks
            "probes": [{"dialect": k, "conn": {"kind": "serial", **c}, "send": _b64(s)} for k, c, s, _ in PROBES]}


def _staff(user: User, db: Session) -> None:
    if not user.can("admin") and not any(is_lab_staff(lab, user) for lab in db.scalars(select(Lab))):
        raise HTTPException(403, "só o chefe, o técnico ou o administrador cadastra instrumentos")


@router.get("/instruments/ports")
def ports(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, db)
    return transport.ports()


class LookIn(BaseModel):
    conn: Conn


@router.post("/instruments/look")
def look(data: LookIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Who is there? Tries the questions that change nothing, at the usual speeds."""
    _staff(user, db)
    c, why = data.conn.model_dump(), ""
    for key, serial, send, pattern in PROBES:
        if c["kind"] != "serial" and key not in ("sics", "scpi", "ohaus"):
            continue
        try:
            # an answer at the wrong speed is noise: don't wait for the end of its line
            raw = transport.exchange({**c, **serial} if c["kind"] == "serial" else c, send, wait=1.0)
        except Trouble as e:
            why = str(e)
            if "não respondeu" in why and c["kind"] == "usb":
                continue
            raise HTTPException(409, why) from e
        if who := recognise(pattern, raw):
            return {"dialect": key, "conn": {**c, **serial} if c["kind"] == "serial" else c, "identity": identity(key, raw) if key in ("sics", "scpi") else "", "said": who}
    raise HTTPException(404, "nenhum dos tipos conhecidos respondeu. Escolha o tipo à mão e confira no manual a velocidade da porta; "
                             "se for uma balança, tente “aperte PRINT nela”")


class HeardIn(BaseModel):
    probe: int = Field(ge=0, lt=len(PROBES))
    raw: str = Field(max_length=20_000)


@router.post("/instruments/heard")
def heard(data: HeardIn):
    """The same, when the page did the asking."""
    key, _, _, pattern = PROBES[data.probe]
    raw = _bytes(data.raw)
    who = recognise(pattern, raw)
    return {"ok": bool(who), "said": who, "identity": identity(key, raw) if who and key in ("sics", "scpi") else ""}


@router.post("/instruments", status_code=201)
def add(data: InstrumentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check(db, user, data)
    i = Instrument(**data.model_dump())
    db.add(i)
    db.flush()
    _identify(i)
    audit(db, user, "instrument.create", i, name=i.name)
    db.commit()
    return _out(i, user, db)


def _identify(i: Instrument) -> None:
    ask = _ask(i, "who")
    if i.where != "server" or not ask:
        return
    try:
        i.identity = identity(i.dialect, transport.exchange(i.conn, ask, wait=WAIT["who"]))
    except Trouble:
        pass  # it may be off now


@router.put("/instruments/{iid}")
def change(iid: int, data: InstrumentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user, staff=True)
    _check(db, user, data)
    for k, v in data.model_dump().items():
        setattr(i, k, v)
    _identify(i)
    audit(db, user, "instrument.update", i, name=i.name)
    db.commit()
    return _out(i, user, db)


@router.delete("/instruments/{iid}", status_code=204)
def remove(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user, staff=True)  # its readings stay
    audit(db, user, "instrument.delete", i, name=i.name)
    db.delete(i)
    db.commit()


# ---------------------------------------------------------------- reading


def _bytes(s: str) -> bytes:
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, "resposta ilegível") from e


def _read(i: Instrument, what: str, quantity: str = "") -> tuple[Parsed, str]:
    """Asks the instrument wired here. → what it said and the raw answer"""
    d = DIALECTS[i.dialect]
    if d.family == "modbus":
        q = next((q for q in i.quantities if q["name"] == quantity), None) or i.quantities[0]
        text, raw = transport.modbus(i.conn, q["command"])
        return Parsed(text), raw
    if i.dialect == "listen":
        raw = transport.exchange(i.conn, b"", wait=60, silence=0.4)
        if not raw:
            raise Trouble("a balança não mandou nada em 1 minuto. Aperte PRINT nela; se ela só mostra na tela, ligue o envio no menu dela")
    else:
        raw = transport.exchange(i.conn, _ask(i, what, quantity), wait=WAIT[what], until=lambda b: _complete(b) and d.parse(b) is not None)
    p = d.parse(raw)
    if p is None:
        raise Trouble("o instrumento não respondeu. Ele está ligado, com o cabo certo e a mesma velocidade de porta?" if not raw.strip()
                      else f"não entendi a resposta do instrumento: {raw.decode('latin-1').strip()[:80]!r}")
    return p, raw.decode("latin-1")


def _unit(i: Instrument, p: Parsed, quantity: str) -> str:
    q = next((q for q in i.quantities if q["name"] == quantity), None) or (i.quantities[0] if i.quantities else None)
    return p.unit or (q["unit"] if q else "")


def _said(i: Instrument, p: Parsed, quantity: str) -> dict:
    return {"error": p.error, "text": p.text, "unit": _unit(i, p, quantity), "stable": p.stable}


class AskIn(BaseModel):
    quantity: str = Field("", max_length=100)
    raw: str | None = Field(None, max_length=20_000)  # base64, when the page did the asking
    moving: bool = False  # keep it even if the instrument says it is not stable


def _got(i: Instrument, what: str, data: AskIn) -> tuple[Parsed, str]:
    if i.where == "server":
        if data.raw is not None:
            raise HTTPException(422, "este instrumento é lido pelo servidor")
        try:
            return _read(i, what, data.quantity)
        except Trouble as e:
            raise HTTPException(409, str(e)) from e
    if data.raw is None:
        raise HTTPException(422, "este instrumento está ligado ao computador de quem usa")
    raw = _bytes(data.raw)
    p = DIALECTS[i.dialect].parse(raw)
    if p is None:
        raise HTTPException(409, "o instrumento não respondeu" if not raw.strip() else f"não entendi a resposta do instrumento: {raw.decode('latin-1').strip()[:80]!r}")
    return p, raw.decode("latin-1")


@router.post("/instruments/{iid}/peek")
def peek(iid: int, data: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What it shows now. Nothing is kept."""
    i = _one(db, iid, user)
    db.commit()  # the instrument may take its time: don't hold the database
    p, _ = _got(i, "peek", data)
    return _said(i, p, data.quantity)


@router.post("/instruments/{iid}/do/{what}", status_code=204)
def do(iid: int, what: Literal["tare", "zero"], user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user)
    ask = _ask(i, what)
    if i.where != "server" or not ask:
        raise HTTPException(409, "este instrumento não aceita esse comando por aqui")
    db.commit()
    try:
        transport.exchange(i.conn, ask, wait=1.5)
    except Trouble as e:
        raise HTTPException(409, str(e)) from e


def _measure_out(m: Measure) -> dict:
    return {"id": m.id, "instrument_id": m.instrument_id, "instrument": m.instrument, "identity": m.identity, "quantity": m.quantity, "text": m.text,
            "value": m.value, "unit": m.unit, "stable": m.stable, "raw": m.raw, "via": m.via, "user": m.user.display_name if m.user else "", "at": m.at}


@router.post("/instruments/{iid}/measures", status_code=201)
def take(iid: int, data: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Takes the reading and keeps it for good, as the instrument sent it."""
    i = _one(db, iid, user)
    if user.role == "guest":
        raise HTTPException(403, "visitantes não registram leituras")
    db.commit()
    p, raw = _got(i, "read", data)
    if p.error:
        raise HTTPException(409, p.error)
    if p.stable is False and not data.moving:
        raise HTTPException(409, "o valor ainda não estabilizou")
    m = Measure(instrument_id=i.id, lab_id=i.lab_id, instrument=i.name, identity=i.identity, quantity=data.quantity, text=p.text, value=p.value,
                unit=_unit(i, p, data.quantity), stable=p.stable, raw=raw[:4000], via="demo" if i.conn["kind"] == "demo" else i.where, user_id=user.id)
    db.add(m)
    db.commit()
    return _measure_out(m)


@router.get("/instruments/{iid}/measures")
def history(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user)
    return [_measure_out(m) for m in db.scalars(select(Measure).where(Measure.instrument_id == i.id).order_by(Measure.id.desc()).limit(200))]


@router.get("/measures/{mid}")
def measure(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.get(Measure, mid)
    lab = db.get(Lab, m.lab_id) if m and m.lab_id else None
    if m is None or not (m.user_id == user.id or user.can("admin") or (lab and lab_role(lab, user))):
        raise HTTPException(404, "leitura não encontrada")
    return _measure_out(m)


# ---------------------------------------------------------------- into the meters, by itself


@router.get("/instruments/{iid}/channels")
def channels(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The lab's meters, to choose where the readings go."""
    i = _one(db, iid, user)
    return [{"id": c.id, "name": c.name, "unit": c.unit, "of": c.equipment.name if c.equipment else c.container.name if c.container else ""}
            for c in db.scalars(select(SensorChannel).where(SensorChannel.lab_id == i.lab_id).order_by(SensorChannel.name))]


@router.post("/instruments/{iid}/feeds", status_code=201)
def add_feed(iid: int, data: FeedIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user, staff=True)
    if i.where != "server" or i.dialect == "listen":
        raise HTTPException(422, "só dá para ler sozinho um instrumento ligado ao computador do Quanta ou à rede, e que responde a pedidos")
    ch = db.get(SensorChannel, data.channel_id) if data.channel_id else None
    if data.channel_id is None:
        if i.equipment is None:
            raise HTTPException(422, "para criar um medidor, diga antes de qual equipamento é este instrumento")
        q = next((q for q in i.quantities if q["name"] == data.quantity), None)
        ch = new_channel(db, SensorIn(name=data.quantity or i.name, unit=q["unit"] if q else "g"), lab_id=i.lab_id, equipment=i.equipment)
    if ch is None or ch.lab_id != i.lab_id:
        raise HTTPException(422, "esse medidor não é deste laboratório")
    i.feeds.append(Feed(channel_id=ch.id, quantity=data.quantity, every=data.every))
    audit(db, user, "instrument.feed", i, channel=ch.name, every=data.every)
    db.commit()
    return _out(i, user, db)


@router.delete("/instruments/{iid}/feeds/{fid}", status_code=204)
def remove_feed(iid: int, fid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = _one(db, iid, user, staff=True)
    i.feeds[:] = [f for f in i.feeds if f.id != fid]
    db.commit()


def run_feeds(db: Session) -> int:
    """Reads what is due. A failure is written down and doesn't stop the others; → how many went in."""
    n, now = 0, utcnow()
    for f, i in db.execute(select(Feed, Instrument).join(Instrument, Instrument.id == Feed.instrument_id).where(Instrument.active)).all():
        if f.last_at and now - f.last_at < timedelta(seconds=f.every):
            continue
        f.last_at = now
        db.commit()
        try:
            p, _ = _read(i, "peek", f.quantity)
            if p.error:
                raise Trouble(p.error)
            ch = db.get(SensorChannel, f.channel_id)
            meters.ingest(db, ch, p.value, utcnow())
            f.error = ""
            n += 1
        except (Trouble, HTTPException, ValueError) as e:
            f.error = str(getattr(e, "detail", "") or e)[:300]
        db.commit()
    return n


def start_instrument_worker(app) -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.wait(2):
            try:
                transport.let_go()
                with app.state.sessionmaker() as db:
                    run_feeds(db)
            except Exception as e:
                log.warning("instruments: %s", e)

    threading.Thread(target=loop, name="quanta-instruments", daemon=True).start()
    return stop
