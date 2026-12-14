"""The sheet every PDF made here shares: its fonts (the ones a PDF has by itself lack much of what people write), margins, footer and a few ways of writing."""

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from pypdf import PdfReader

INK, SOFT, LINE = (33, 37, 41), (104, 110, 118), (206, 212, 218)
WIDE = 174  # mm between the margins


def _clean(text: str) -> str:
    """Control characters and what no font here draws (emojis) stay out."""
    return "".join(c for c in text or "" if c in "\n\t" or (c >= " " and not 0x7F <= ord(c) < 0xA0 and ord(c) < 0x1F000 and ord(c) not in (0x200D, 0xFE0F)))


class Sheet(FPDF):
    def __init__(self, foot: str):
        super().__init__()
        self.foot = foot
        self.follow: list[tuple[int, PdfReader]] = []  # the suppliers' files, and after which page each one goes
        fonts = Path(__file__).parent / "fonts"
        self.add_font("L", "", fonts / "LiberationSans-Regular.ttf")
        self.add_font("L", "B", fonts / "LiberationSans-Bold.ttf")
        self.set_margins(18, 16)
        self.set_auto_page_break(True, 18)
        self.set_draw_color(*LINE)

    def footer(self):
        self.set_y(-12)
        self.write_in(self.foot, 7.5, color=SOFT, w=140, stay=True)
        self.cell(0, 4, f"Página {self.page_no() + sum(len(r.pages) for k, r in self.follow if k < self.page_no())}", align="R")

    def write_in(self, text: str, size: float = 10, bold: bool = False, color=INK, w: float = 0, align: str = "L", stay: bool = False, link: str = ""):
        self.set_font("L", "B" if bold else "", size)
        self.set_text_color(*color)
        if stay:
            return self.cell(w, 4, _clean(text)[:110])
        self.multi_cell(w, size * 0.48, _clean(text), align=align, link=link, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def pair(self, label: str, value: str, link: str = ""):
        if not value:
            return
        self.set_font("L", "", 9)
        self.set_text_color(*SOFT)
        self.cell(42, 5, label)
        self.set_text_color(*INK)
        self.multi_cell(0, 5, _clean(value), link=link, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def head(self, text: str, room: float = 30):
        if self.will_page_break(room):
            self.add_page()
        self.ln(4)
        self.write_in(text, 11.5, True)
        self.ln(1.5)

    def plain(self, text: str) -> str:
        return _clean(text)

    def sign(self, people: list[tuple[str, str]]) -> None:
        """Lines to sign, two side by side."""
        if self.will_page_break(40):
            self.add_page()
        self.ln(24)
        y = self.get_y()
        for x, (who, role) in zip((18, 108), people, strict=False):
            self.line(x, y, x + 84, y)
            self.set_xy(x, y + 1.5)
            self.set_font("L", "B", 9)
            self.set_text_color(*INK)
            self.cell(84, 4.5, _clean(who)[:55], align="C")
            self.set_xy(x, y + 6)
            self.set_font("L", "", 8)
            self.set_text_color(*SOFT)
            self.cell(84, 4, role, align="C")
