"""How balances and measuring instruments speak: what to send and how to read the answer. No ports here, only bytes.

Sources: the makers' manuals gathered in "Integração com equipamentos de laboratório" (08/12/2026). None of these was tried with
the real equipment yet: `tested` says so on the screen. The raw answer is always kept, so a mistake here can be corrected later.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Parsed:
    text: str = ""  # the digits exactly as shown: 12.3450 is not 12.345
    unit: str = ""
    stable: bool | None = None  # None: this instrument doesn't say
    error: str = ""

    @property
    def value(self) -> float:
        return float(self.text)


NUMBER = re.compile(r"([+-]?)\s*(\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?)\s*(\[?[a-zA-Zµμ°%][\w/%°µμ²³]*\]?)?")


def _number(line: str, stable: bool | None) -> Parsed | None:
    m = None
    for m in NUMBER.finditer(line):  # the last one: before it may come a code, a counter
        pass
    if m is None:
        return None
    return Parsed(("-" if m[1] == "-" else "") + _digits(m[2]), (m[3] or "").strip("[]"), stable)


def _digits(s: str) -> str:
    """+00123.450 → 123.450"""
    s = s.replace(",", ".")
    return re.sub(r"^0+(?=\d)", "", s)


def _lines(raw: bytes) -> list[str]:
    return [x for x in re.split(r"[\r\n]+", raw.decode("latin-1").replace("\x02", "").replace("\x03", "\n")) if x.strip()]


def _complete(raw: bytes) -> bool:
    return raw.rstrip(b" ")[-1:] in (b"\r", b"\n", b"\x03")


OVER, UNDER = "sobrecarga: peso acima do limite", "prato vazio ou peso abaixo do mínimo"


def sics(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        w = line.split()
        if w[0] in ("ES", "ET", "EL"):
            return Parsed(error="a balança não entendeu o pedido (" + w[0] + ")")
        if w[0] not in ("S", "SI", "SU", "SIU", "SUI") or len(w) < 2:
            continue
        if w[1] == "A":
            continue  # Radwag: "heard you", the weight comes next
        if w[1] in ("I", "E"):
            return Parsed(error="a balança está ocupada ou o peso não estabilizou")
        if w[1] in ("+", "-") and len(w) == 2:
            return Parsed(error=OVER if w[1] == "+" else UNDER)
        if w[1] in "^v" and len(w) == 2:
            return Parsed(error=OVER if w[1] == "^" else UNDER)
        return _number(" ".join(w[1:]), not (w[1] == "D" or "?" in w))
    return None


def sbi(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        if re.search(r"\b(High|H)\b\s*$", line):
            return Parsed(error=OVER)
        if re.search(r"\b(Low|L)\b\s*$", line):
            return Parsed(error=UNDER)
        if p := _number(line, None):
            p.stable = bool(p.unit)  # no unit: still moving (to be confirmed with a real one)
            return p
    return None


def ohaus(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        if line.strip() in ("ES", "Err"):
            return Parsed(error="a balança não entendeu o pedido")
        if re.search(r"Err\s?8\.3|OVER", line, re.I):
            return Parsed(error=OVER)
        if re.search(r"Err\s?8\.4|UNDER", line, re.I):
            return Parsed(error=UNDER)
        if p := _number(line, "?" not in line):
            return p
    return None


def aandd(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        head = line.strip()[:2]
        if head == "OL":
            return Parsed(error=OVER if "-" not in line else UNDER)
        if line.startswith("EC,"):
            return Parsed(error="a balança não entendeu o pedido (" + line.strip() + ")")
        if head in ("ST", "US", "QT", "WT"):
            return _number(line.strip()[2:].lstrip(","), head != "US")
        if p := _number(line, None):
            return p
    return None


def shimadzu(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        if "OL" in line:
            return Parsed(error=OVER)
        s = line.strip()
        if p := _number(s.lstrip("SDU"), {"S": True, "D": False, "U": False}.get(s[0])):
            return p
    return None


def listen(raw: bytes) -> Parsed | None:
    """Whatever the balance sends with its PRINT key. It may be a whole slip: the line with a unit is the weight."""
    found = [p for line in _lines(raw) if (p := _number(line, None))]
    return next((p for p in found if p.unit in WEIGHTS), found[-1] if found else None)


def scpi(raw: bytes) -> Parsed | None:
    for line in _lines(raw):
        if m := re.match(r"\s*([+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)", line):
            p = Parsed(m[1].lstrip("+"))
            if abs(p.value) >= 9.8e37:
                return Parsed(error="fora da escala (o instrumento respondeu sobrecarga)")
            return p
        return Parsed(error="resposta inesperada: " + line.strip()[:80])
    return None


WEIGHTS = ("g", "mg", "kg", "µg", "μg", "ug", "ct", "lb", "oz")


@dataclass
class Dialect:
    key: str
    label: str
    family: str  # balance | meter | modbus
    parse: Callable[[bytes], Parsed | None]
    serial: dict = field(default_factory=dict)  # as it leaves the factory
    read: bytes = b""  # wait for a stable value
    peek: bytes = b""  # the value now, stable or not
    tare: bytes = b""
    zero: bytes = b""
    who: bytes = b""  # model and serial number
    help: str = ""


def _port(baud=9600, bits=8, parity="N", stop=1, flow="none") -> dict:
    return {"baud": baud, "bits": bits, "parity": parity, "stop": stop, "flow": flow}


DIALECTS = {d.key: d for d in [
    Dialect("sics", "Mettler Toledo, KERN, Radwag (MT-SICS)", "balance", sics, _port(), b"S\r\n", b"SI\r\n", b"T\r\n", b"Z\r\n", b"I2\r\n",
            "Nas XPR e XSR, ligue antes o serviço MT-SICS no menu da balança."),
    Dialect("sbi", "Sartorius (SBI)", "balance", sbi, _port(9600, 8, "O", 1, "hw"), b"\x1bP\r\n", b"\x1bP\r\n", b"\x1bT\r\n", b"\x1bV\r\n", b"\x1bx1_\r\n",
            "A Entris antiga usa 1200, 7 bits, paridade ímpar. Cabos de outras marcas podem danificar a balança: use o da Sartorius."),
    Dialect("ohaus", "Ohaus", "balance", ohaus, _port(), b"SP\r\n", b"IP\r\n", b"T\r\n", b"Z\r\n", b"PV\r\n"),
    Dialect("aandd", "A&D", "balance", aandd, _port(2400, 7, "E"), b"S\r\n", b"Q\r\n", b"T\r\n", b"Z\r\n", b"?TN\r\n"),
    Dialect("shimadzu", "Shimadzu, Marte ATX/ATY", "balance", shimadzu, _port(1200), b"D07\r", b"D05\r", b"T\r", b"Z\r", b"",
            "Nas ATX e ATY, desligue o GLP no menu."),
    Dialect("gehaka", "Gehaka AG e BK", "balance", listen, _port(4800), b"P\r\n", b"P\r\n", b"T\r\n", b"Z\r\n", b"",
            "Ela não diz se o peso estabilizou: espere parar antes de ler. As BK antigas usam 7 bits."),
    Dialect("listen", "Outra balança: aperte PRINT nela", "balance", listen, _port(),
            help="Serve para quase todas (Bel, Marte, Tecnal…): o Quanta espera a balança mandar o peso. Ligue o envio (PRINT ou AUTOPRINT) no menu dela."),
    Dialect("scpi", "Multímetro, fonte, controlador de temperatura (SCPI e parecidos)", "meter", scpi, _port(), who=b"*IDN?\n",
            help="Escreva o comando de leitura do manual. Prefira os que só perguntam (FETC?, KRDG?) aos que mudam o aparelho."),
    Dialect("modbus", "Controlador de forno, fluxômetro, sensor (Modbus)", "modbus", scpi, _port(),
            help="Os endereços dos registradores estão no manual do aparelho."),
]}

# ready to pick when adding a quantity; the command of each comes from the maker's manual
PRESETS = [
    {"label": "Multímetro: a última leitura", "name": "Leitura", "command": "FETC?", "unit": ""},
    {"label": "Multímetro: tensão DC", "name": "Tensão", "command": "MEAS:VOLT:DC?", "unit": "V"},
    {"label": "Multímetro: corrente DC", "name": "Corrente", "command": "MEAS:CURR:DC?", "unit": "A"},
    {"label": "Multímetro: resistência", "name": "Resistência", "command": "MEAS:RES?", "unit": "Ω"},
    {"label": "Fonte: tensão na saída", "name": "Tensão", "command": "MEAS:VOLT?", "unit": "V"},
    {"label": "Fonte: corrente na saída", "name": "Corrente", "command": "MEAS:CURR?", "unit": "A"},
    {"label": "Lake Shore: temperatura da entrada A", "name": "Temperatura A", "command": "KRDG? A", "unit": "K"},
    {"label": "Lake Shore: temperatura da entrada B", "name": "Temperatura B", "command": "KRDG? B", "unit": "K"},
]

# Questions that change nothing in any of these instruments, from the most to the least common. One is enough to know who it is.
PROBES: list[tuple[str, dict, bytes, str]] = [
    ("sics", _port(), b"I2\r\n", r"^I2 [A-Z]"),
    ("scpi", _port(), b"*IDN?\n", r"^[^,\r\n]+,[^,\r\n]+,"),
    ("ohaus", _port(), b"PV\r\n", r"(?i)(sr|version|v?\d+\.\d+)"),
    ("aandd", _port(2400, 7, "E"), b"?TN\r\n", r"^TN,"),
    ("sbi", _port(9600, 8, "O"), b"\x1bP\r\n", r"[+\- ]\s*\d+\.\d+\s*(k?g|mg)?"),
    ("sbi", _port(1200, 7, "O"), b"\x1bP\r\n", r"[+\- ]\s*\d+\.\d+\s*(k?g|mg)?"),
    ("shimadzu", _port(1200), b"D05\r", r"^[SDU]?\s*[+-]?\s*\d+\.\d+"),
    ("gehaka", _port(4800), b"P\r\n", r"\d+[.,]\d+"),
]


def recognise(pattern: str, raw: bytes) -> str:
    """The answer as a name to show; empty when it isn't what was expected (or is noise from the wrong speed)."""
    text = raw.decode("latin-1").strip()
    clean = text and all(c.isprintable() or c in "\r\n\t" for c in text)
    return re.sub(r"\s+", " ", text)[:120] if clean and re.search(pattern, text, re.M) else ""


def identity(dialect: str, raw: bytes) -> str:
    """I2 A "XPR205 220.00900 g" → XPR205 220.00900 g"""
    text = raw.decode("latin-1", "replace").strip()
    if not text or text.startswith(("ES", "ET", "EL", "EC,")):
        return ""
    quoted = re.findall(r'"([^"]*)"', text)
    return re.sub(r"\s+", " ", " ".join(quoted) if quoted else text)[:120]
