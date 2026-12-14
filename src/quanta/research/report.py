"""The report of a project as a PDF, for the agency that pays or for the advisor: what was written for it, how the plan goes, the steps and the money."""

from datetime import date, timedelta

from fpdf.enums import TableBordersLayout
from fpdf.fonts import FontFace

from ..core.pdf import INK, LINE, SOFT, WIDE, Sheet

STATE = {"todo": "a fazer", "doing": "em andamento", "review": "em revisão", "done": "concluída"}
LINES = {"material": "Material de consumo", "equipment": "Equipamento", "service": "Serviços de terceiros", "travel": "Passagens", "daily": "Diárias", "scholarship": "Bolsas", "other": "Outros"}
BAR, DONE, PINK = (186, 200, 255), (66, 99, 235), (250, 82, 82)
MONTHS = "jan fev mar abr mai jun jul ago set out nov dez".split()


def _day(v) -> str:
    return f"{v:%d/%m/%Y}" if v else "—"


def _money(v: float, currency: str) -> str:
    s = f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {s}" if currency == "BRL" else f"{currency} {s}"


def _table(d: Sheet, widths, align, head, rows, strong=()):
    d.set_font("L", "", 8.5)
    d.set_text_color(*INK)
    with d.table(col_widths=widths, width=WIDE, line_height=4.2, padding=1.2, borders_layout=TableBordersLayout.HORIZONTAL_LINES, text_align=align,
                 headings_style=FontFace(emphasis="BOLD", color=INK, fill_color=(241, 243, 245))) as t:
        t.row(head)
        for n, r in enumerate(rows):
            t.row([d.plain(x) for x in r], style=FontFace(emphasis="BOLD") if n in strong else None)


def _gantt(d: Sheet, steps: list[dict], today: date) -> None:
    """The plan as bars: each step from its start to its end, filled up to how much is done, and a line for today."""
    first, last = min(t["calc"]["start"] for t in steps), max(t["calc"]["end"] for t in steps) + timedelta(days=1)
    span, left, wide, high = max((last - first).days, 1), 18 + 58, WIDE - 58, 5.2
    at = lambda day: left + wide * (day - first).days / span  # noqa: E731

    def months(y: float) -> None:
        m, step = date(first.year, first.month, 1), max(1, round(span / 30 / 12))
        d.set_font("L", "", 7)
        d.set_text_color(*SOFT)
        while m < last:
            if m >= first:
                d.set_draw_color(*LINE)
                d.line(at(m), y + 4, at(m), y + 5.5)
                if at(m) < left + wide - 10:
                    d.text(at(m) + 0.6, y + 3.6, f"{MONTHS[m.month - 1]}/{m.year % 100:02}")
            k = m.month - 1 + step
            m = date(m.year + k // 12, k % 12 + 1, 1)

    def now(top: float, bottom: float) -> None:
        if first <= today < last:
            d.set_draw_color(*PINK)
            d.set_line_width(0.4)
            d.line(at(today), top, at(today), bottom)
            d.set_line_width(0.2)
            d.set_draw_color(*LINE)

    y = top = d.get_y() + 6
    months(y - 6)
    for t in steps:
        if y + high > d.h - 20:
            now(top, y)
            d.add_page()
            y = top = d.get_y() + 6
            months(y - 6)
        c, phase = t["calc"], t["kind"] == "phase"
        d.set_font("L", "B" if phase else "", 7.5)
        d.set_text_color(*INK)
        name = d.plain(t["title"])
        while d.get_string_width(name) > 55 and len(name) > 4:
            name = name.rstrip("…")[:-2] + "…"
        d.text(18 + (0 if phase or not t["parent_id"] else 2), y + 3.4, name)
        a, b = at(c["start"]), at(c["end"] + timedelta(days=1))
        if t["kind"] == "milestone":
            d.set_fill_color(*DONE)
            d.polygon([(a, y + 0.8), (a + 1.7, y + 2.5), (a, y + 4.2), (a - 1.7, y + 2.5)], style="F")
        else:
            tall = 1.6 if phase else 3.2
            d.set_fill_color(*(SOFT if phase else BAR))
            d.rect(a, y + 2.5 - tall / 2, max(b - a, 0.8), tall, style="F")
            if not phase and c["progress"]:
                d.set_fill_color(*DONE)
                d.rect(a, y + 2.5 - tall / 2, max(b - a, 0.8) * min(c["progress"], 100) / 100, tall, style="F")
        y += high
    now(top, y)
    d.set_fill_color(255)
    d.set_y(y + 2)
    d.write_in("Azul escuro: já feito. Losango: marco. Linha vermelha: hoje.", 7.5, color=SOFT)


def make(plan: dict, text: dict, pages: list[dict], grants: list[dict], since: date | None, until: date, by: str) -> bytes:
    p, tasks = plan["project"], [t for t in plan["tasks"] if t["calc"] and t["calc"]["start"]]
    d = Sheet(f"Relatório · {p['name']}")
    d.set_title(f"Relatório: {p['name']}")
    d.set_author(by)
    d.add_page()
    d.write_in("RELATÓRIO DO PROJETO", 10.5, color=SOFT)
    d.ln(1)
    d.write_in(p["name"], 16, True)
    d.ln(2.5)
    d.line(18, d.get_y(), 18 + WIDE, d.get_y())
    d.ln(3)
    lead = [m["name"] for m in p["team"] if m["role"] == "lead"] or [p["owner"]["name"] if p["owner"] else ""]
    d.pair("Para", text["to"])
    d.pair("Processo ou termo nº", text["process"])
    d.pair("Coordenação", ", ".join(lead))
    d.pair("Equipe", ", ".join(m["name"] for m in p["team"] if m["role"] == "member"))
    d.pair("Período do relatório", f"{_day(since)} a {_day(until)}" if since else f"até {_day(until)}")
    d.pair("Vigência do projeto", f"{_day(p['start'])} a {_day(p['due'])}" if p["due"] else f"desde {_day(p['start'])}")
    if p["total"]:
        d.pair("Andamento", f"{p['progress']:.0f} % · {p['done']} de {p['total']} etapas concluídas" + (f" · {p['late']} atrasada(s)" if p["late"] else ""))
        d.pair("Término previsto", _day(plan["end"]))

    for title, body in (("Objetivo", p["goal"]), ("Atividades do período", text["done"]), ("Resultados", text["results"]), ("Dificuldades e mudanças no plano", text["problems"]), ("Próximos passos", text["next"])):
        if (body or "").strip():
            d.head(title)
            d.write_in(body.strip(), 10)

    if tasks:
        d.head("Cronograma", 45)
        _gantt(d, tasks, until)
        d.head("Etapas", 40)
        rows = [("    " * (t["parent_id"] is not None) + t["title"], ", ".join(x["name"] for x in t["people"]), _day(t["calc"]["start"]), _day(t["finished"] or t["calc"]["end"]),
                 "" if t["kind"] == "phase" else STATE[t["status"]], f"{t['calc']['progress']:.0f} %") for t in tasks]
        _table(d, (62, 38, 20, 20, 21, 13), ("LEFT", "LEFT", "CENTER", "CENTER", "LEFT", "RIGHT"), ("Etapa", "Quem", "Início", "Fim", "Situação", "Feito"), rows, {n for n, t in enumerate(tasks) if t["kind"] == "phase"})
    if pages:
        d.head("Registros no caderno de laboratório")
        _table(d, (104, 45, 25), ("LEFT", "LEFT", "CENTER"), ("Página", "Autor", "Última mudança"), [(x["title"], x["author"], _day(x["updated_at"])) for x in pages])
    for g in grants:
        d.head(f"Recursos: {g['name']}", 45)
        d.write_in(" · ".join(x for x in (g["agency"], g["number"] and f"nº {g['number']}", f"posição em {_day(until)}") if x), 8.5, color=SOFT)
        d.ln(1.5)
        m = lambda v: _money(v, g["currency"])  # noqa: E731, B023
        rows = [(LINES[x["category"]], m(x["budget"]), m(x["spent"]), m(x["promised"]), m(x["left"])) for x in g["lines"]]
        _table(d, (54, 30, 30, 30, 30), ("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"), ("Rubrica", "Concedido", "Gasto", "Comprometido", "Saldo"), [*rows, ("Total", m(g["total"]), m(g["spent"]), m(g["promised"]), m(g["left"]))], {len(rows)})
    d.sign([(by, "Responsável pelo relatório")] + [(x, "Coordenador(a) do projeto") for x in lead[:1] if x != by])
    return bytes(d.output())
