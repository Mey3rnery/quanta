"""The wires: serial port, instrument on the network, USB measuring instrument (Linux) and Modbus. One question at a time for each
instrument, and the port is let go after a while, so that the maker's own program can use it."""

import random
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .dialects import _complete

IDLE = 15  # s


class Trouble(Exception):
    """Something to tell the person, in their words."""


# ---------------------------------------------------------------- lines


class _Serial:
    def __init__(self, c: dict):
        import serial

        try:
            # rtscts off when not asked: many cables don't have those wires and nothing would ever be sent
            self.s = serial.Serial(c["port"], int(c["baud"]), int(c["bits"]), c["parity"], float(c["stop"]), timeout=0.05, write_timeout=2,
                                   rtscts=c.get("flow") == "hw", xonxoff=c.get("flow") == "sw", exclusive=True)
        except (serial.SerialException, OSError, ValueError) as e:
            said = str(e)
            if "ermission" in said:
                raise Trouble("sem permissão para usar a porta. No Linux, entre no grupo da porta serial (uucp ou dialout) e reinicie o computador") from e
            if "No such file" in said or "cannot find" in said.lower() or "FileNotFound" in said:
                raise Trouble(f"a porta {c['port']} não existe agora: o cabo está ligado?") from e
            if "busy" in said or "lock" in said or "denied" in said.lower():
                raise Trouble("a porta está em uso por outro programa") from e
            raise Trouble(f"não consegui abrir a porta {c['port']}: {said[:120]}") from e

    def send(self, b: bytes) -> None:
        self.s.reset_input_buffer()
        self.s.write(b)

    def some(self) -> bytes:
        return self.s.read(max(1, self.s.in_waiting))

    def close(self) -> None:
        self.s.close()


class _Net:
    def __init__(self, c: dict):
        try:
            self.s = socket.create_connection((c["host"], int(c["port"])), timeout=4)
        except OSError as e:
            raise Trouble(f"o instrumento não respondeu em {c['host']}:{c['port']}. Ele está ligado e na mesma rede?") from e
        self.s.settimeout(0.05)

    def send(self, b: bytes) -> None:
        while self.some():  # what was left from before is not the answer to this
            pass
        self.s.sendall(b)

    def some(self) -> bytes:
        try:
            got = self.s.recv(65536)
        except TimeoutError:
            return b""
        if not got:
            raise ConnectionError("fechada")
        return got

    def close(self) -> None:
        self.s.close()


class _UsbTmc:
    """/dev/usbtmc0: oscilloscopes and multimeters by USB, with the driver that comes with Linux."""

    def __init__(self, c: dict):
        try:
            self.f = open(c["port"], "r+b", buffering=0)
        except PermissionError as e:
            raise Trouble("sem permissão para usar o instrumento USB: falta uma regra do sistema (udev)") from e
        except OSError as e:
            raise Trouble("o instrumento USB não está ligado") from e
        self.asked = False

    def send(self, b: bytes) -> None:
        self.f.write(b)
        self.asked = b.rstrip().endswith(b"?") or b"? " in b

    def some(self) -> bytes:
        if not self.asked:
            return b""
        self.asked = False
        try:
            return self.f.read(65536)
        except OSError as e:  # the driver's own time limit
            raise Trouble("o instrumento não respondeu") from e

    def close(self) -> None:
        self.f.close()


class _Pretend:
    """A balance that doesn't exist, to try the app: somebody puts things on it and takes them off."""

    state = {"weight": 0.0, "tare": 0.0, "until": 0.0}

    def __init__(self, c: dict):
        self.out = b""

    def send(self, b: bytes) -> None:
        s, now = self.state, time.monotonic()
        if now > s["until"]:
            s["weight"], s["until"] = random.choice([0.5012, 1.2507, 2.4998, 5.0031, 12.3450]) + s["tare"], now + 25
        moving = now < s["until"] - 23
        shown = s["weight"] - s["tare"] + (random.uniform(-0.05, 0.05) if moving else random.uniform(-0.0001, 0.0001))
        what = b.strip()
        if what in (b"T", b"Z"):
            s["tare"], s["until"] = s["weight"], now + 4
            self.out = b"T S       0.0000 g\r\n" if what == b"T" else b"Z A\r\n"
        elif what == b"I2":
            self.out = b'I2 A "Balanca simulada 220.0000 g"\r\n'
        elif what == b"S" and moving:
            time.sleep(min(2, s["until"] - 23 - now) + 0.05)
            self.out = f"S S {s['weight'] - s['tare']:10.4f} g\r\n".encode()
        else:
            self.out = f"S {'D' if moving else 'S'} {shown:10.4f} g\r\n".encode()

    def some(self) -> bytes:
        out, self.out = self.out, b""
        if not out:
            time.sleep(0.05)
        return out

    def close(self) -> None: ...


KINDS = {"serial": _Serial, "tcp": _Net, "usb": _UsbTmc, "demo": _Pretend}

_open: dict[str, list] = {}  # name → [line, last used]
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def _name(c: dict) -> str:
    return f"{c['kind']}:{c.get('host', '')}:{c.get('port', '')}"


def _settings(c: dict) -> tuple:
    return tuple(sorted((k, str(v)) for k, v in c.items()))


def _lock(c: dict) -> threading.Lock:
    with _guard:
        return _locks.setdefault(_name(c), threading.Lock())


def _drop(name: str) -> None:
    if had := _open.pop(name, None):
        try:
            had[0].close()
        except OSError:
            pass


def exchange(c: dict, send: bytes, *, wait: float = 4, until: Callable[[bytes], bool] = _complete, silence: float = 0) -> bytes:
    """Sends and returns the answer. `silence`: also wait for the other side to be quiet for this long (a printed slip)."""
    name = _name(c)
    with _lock(c):
        for again in (True, False):
            had = _open.get(name)
            if had and had[2] != _settings(c):
                _drop(name)
                had = None
            fresh = had is None
            if fresh:
                had = _open[name] = [KINDS[c["kind"]](c), 0.0, _settings(c)]
            had[1] = time.monotonic()
            try:
                return _talk(had[0], send, wait, until, silence)
            except Trouble:
                _drop(name)
                raise
            except Exception as e:  # unplugged, or the instrument closed an old connection: once more from the start
                _drop(name)
                if fresh or not again:
                    raise Trouble("a conversa com o instrumento caiu; confira o cabo") from e
            finally:
                if name in _open:
                    _open[name][1] = time.monotonic()
    raise Trouble("a conversa com o instrumento caiu")


def _talk(line, send: bytes, wait: float, until: Callable[[bytes], bool], silence: float) -> bytes:
    if send:
        line.send(send)
    got, end, last = b"", time.monotonic() + wait, time.monotonic()
    while time.monotonic() < end:
        if more := line.some():
            got, last = got + more, time.monotonic()
        if got and until(got) and time.monotonic() - last >= silence:
            break
    return got


def let_go(after: float = IDLE) -> None:
    """Closes what hasn't been used; called from time to time."""
    for name in list(_open):
        lock = _locks.get(name)
        if lock and lock.acquire(blocking=False):
            try:
                if name in _open and time.monotonic() - _open[name][1] > after:
                    _drop(name)
            finally:
                lock.release()


# ---------------------------------------------------------------- what is plugged here


def ports() -> list[dict]:
    from serial.tools import list_ports

    # ports the motherboard says it has and nobody sees come without any description
    out = [{"kind": "serial", "port": p.device, "label": " ".join(x for x in (p.manufacturer, p.product or p.description) if x and x != "n/a") or p.device}
           for p in sorted(list_ports.comports()) if p.vid is not None or (p.hwid and p.hwid != "n/a")]
    for p in sorted(Path("/dev").glob("usbtmc*")) if Path("/dev").exists() else []:
        about = Path("/sys/class/usbmisc", p.name, "device/../product")
        out.append({"kind": "usb", "port": str(p), "label": about.read_text().strip() if about.exists() else p.name})
    return out


# ---------------------------------------------------------------- Modbus

TYPES = {"int16": "INT16", "uint16": "UINT16", "int32": "INT32", "uint32": "UINT32", "float32": "FLOAT32", "float64": "FLOAT64"}


def modbus(c: dict, command: str) -> tuple[str, str]:
    """`holding 100 float32` (or `input ...`; `swap` at the end when the words come in the other order) → (number, raw registers)."""
    from pymodbus.client import ModbusSerialClient, ModbusTcpClient
    from pymodbus.exceptions import ModbusException

    w = command.lower().split()
    if len(w) < 2 or w[0] not in ("holding", "input") or not w[1].isdigit() or (len(w) > 2 and w[2] not in TYPES):
        raise Trouble("escreva a leitura assim: holding 100 float32")
    with _lock(c):
        _drop(_name(c))
        if c["kind"] == "tcp":
            client = ModbusTcpClient(c["host"], port=int(c["port"]), timeout=3, retries=1)
        elif c["kind"] == "serial":
            client = ModbusSerialClient(c["port"], baudrate=int(c["baud"]), bytesize=int(c["bits"]), parity=c["parity"], stopbits=int(c["stop"]), timeout=2, retries=1)
        else:
            raise Trouble("o Modbus precisa de uma porta serial ou de um endereço na rede")
        try:
            if not client.connect():
                raise Trouble("o instrumento não respondeu. Ele está ligado?")
            kind = client.DATATYPE[TYPES[w[2] if len(w) > 2 else "uint16"]]
            ask = client.read_holding_registers if w[0] == "holding" else client.read_input_registers
            r = ask(int(w[1]), count=kind.value[1], device_id=int(c.get("unit") or 1))
            if r.isError():
                raise Trouble(f"o instrumento recusou o registrador {w[1]}")
            v = client.convert_from_registers(r.registers, kind, word_order="little" if w[-1] == "swap" else "big")
            return (f"{v:.7g}" if isinstance(v, float) else str(v)), " ".join(f"{x:04X}" for x in r.registers)
        except ModbusException as e:
            raise Trouble("o instrumento não respondeu ao pedido Modbus: confira o número dele e a velocidade") from e
        finally:
            client.close()


__all__ = ["Trouble", "exchange", "let_go", "modbus", "ports"]
