"""Notebook Markdown (+ $math$) → LaTeX, walking markdown-it tokens. Math is passed through untouched."""

import re

from ..notebook.compare import DRAWING
from ..notebook.render import _md, latex_delimiters_to_dollars

# the same physics shortcuts the editor (KaTeX) understands, so exported math compiles
MACROS = {
    "ket": (1, r"\left|#1\right\rangle"), "bra": (1, r"\left\langle#1\right|"), "braket": (1, r"\left\langle#1\right\rangle"),
    "ketbra": (2, r"\left|#1\right\rangle\!\left\langle#2\right|"), "expval": (1, r"\left\langle#1\right\rangle"),
    "mel": (3, r"\left\langle#1\middle|#2\middle|#3\right\rangle"), "abs": (1, r"\left|#1\right|"),
    "norm": (1, r"\left\lVert#1\right\rVert"), "qty": (1, r"\left(#1\right)"), "dd": (0, r"\mathrm{d}"),
    "dv": (2, r"\frac{\mathrm{d}#1}{\mathrm{d}#2}"), "pdv": (2, r"\frac{\partial #1}{\partial #2}"),
    "vb": (1, r"\mathbf{#1}"), "vu": (1, r"\hat{\mathbf{#1}}"), "grad": (0, r"\nabla"), "curl": (0, r"\nabla\times"),
    "divergence": (0, r"\nabla\cdot"), "laplacian": (0, r"\nabla^2"), "tr": (0, r"\operatorname{tr}"),
    "Tr": (0, r"\operatorname{Tr}"), "order": (1, r"\mathcal{O}\left(#1\right)"), "comm": (2, r"\left[#1,#2\right]"),
    "acomm": (2, r"\left\{#1,#2\right\}"), "R": (0, r"\mathbb{R}"), "C": (0, r"\mathbb{C}"), "N": (0, r"\mathbb{N}"),
    "Z": (0, r"\mathbb{Z}"), "Q": (0, r"\mathbb{Q}"), "unit": (1, r"\,\mathrm{#1}"),
}

_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
            "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


_GREEK = dict(zip("αβγδεζηθικλμνξπρσςτυφχψωΓΔΘΛΞΠΣΥΦΨΩ",
                  ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu", "nu",
                   "xi", "pi", "rho", "sigma", "varsigma", "tau", "upsilon", "phi", "chi", "psi", "omega", "Gamma", "Delta",
                   "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega"]))
_SYMBOLS = {"µ": r"\mu", "±": r"\pm", "×": r"\times", "÷": r"\div", "≤": r"\leq", "≥": r"\geq", "≠": r"\neq",
            "≈": r"\approx", "∞": r"\infty", "→": r"\rightarrow", "←": r"\leftarrow", "↔": r"\leftrightarrow",
            "⇒": r"\Rightarrow", "∝": r"\propto", "∂": r"\partial", "∇": r"\nabla", "∑": r"\sum", "∫": r"\int",
            "√": r"\surd", "ħ": r"\hbar", "⟨": r"\langle", "⟩": r"\rangle", "·": r"\cdot", "°": r"^\circ", "′": r"'",
            "⊗": r"\otimes", "∈": r"\in", "≡": r"\equiv", "∼": r"\sim", "Å": r"\mathring{\mathrm{A}}"}
_SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", "0123456789+-=()"))
_SUP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ", "0123456789+-=()n"))


def esc(text: str) -> str:
    """Escape LaTeX specials and turn Greek letters, physics symbols and ₂/³ into commands any engine/font can typeset."""
    out = []
    for c in text:
        if c in _SPECIAL:
            out.append(_SPECIAL[c])
        elif c in _GREEK:
            out.append("\\ensuremath{\\" + _GREEK[c] + "}")
        elif c in _SYMBOLS:
            out.append("\\ensuremath{" + _SYMBOLS[c] + "}")
        elif c in _SUB:
            out.append("\\textsubscript{" + _SUB[c] + "}")
        elif c in _SUP:
            out.append("\\textsuperscript{" + _SUP[c] + "}")
        else:
            out.append(c)
    return "".join(out)


def preamble(title: str, author: str, date: str, engine: str, doc_class: str = "article") -> str:
    if engine in ("xelatex", "lualatex"):  # amsmath first, then unicode-math (which replaces amssymb/amsfonts)
        fonts = "\\usepackage{amsmath}\n\\usepackage{fontspec}\n\\usepackage{unicode-math}"
    else:
        fonts = ("\\usepackage[utf8]{inputenc}\n\\usepackage[T1]{fontenc}\n\\usepackage{lmodern}\n"
                 "\\usepackage{amsmath,amssymb}")
    macros = "\n".join(
        rf"\providecommand{{\{k}}}[{n}]{{{v}}}" if n else rf"\providecommand{{\{k}}}{{{v}}}" for k, (n, v) in MACROS.items())
    return rf"""\documentclass[11pt,a4paper]{{{doc_class}}}
{fonts}
\usepackage[brazilian,english]{{babel}}
\usepackage[margin=2.2cm]{{geometry}}
\usepackage{{graphicx,booktabs,longtable,array}}
\usepackage{{fancyvrb,xcolor}}
\usepackage[hidelinks]{{hyperref}}
\usepackage[normalem]{{ulem}}
{macros}
\title{{{esc(title)}}}
\author{{{esc(author)}}}
\date{{{esc(date)}}}
"""


# commands that read/write files, run code or redefine TeX — never allowed in math typed in the notebook
FORBIDDEN = re.compile(r"\\(input|include|openin|openout|read|write|immediate|catcode|csname|def|edef|gdef|xdef|let|"
                       r"usepackage|RequirePackage|special|directlua|luaexec|latelua|newread|newwrite|jobname|"
                       r"includegraphics|verbatiminput|lstinputlisting|loop|expandafter|everypar|output|begin|end)\b")


class UnsafeLatex(ValueError):
    pass


def safe_math(content: str) -> str:
    m = FORBIDDEN.search(content)
    if m and not (m.group(1) in ("begin", "end") and re.fullmatch(
            r"\\(begin|end)\{(aligned|cases|matrix|pmatrix|bmatrix|vmatrix|array|split|gathered)\*?\}", content[m.start():content.find("}", m.start()) + 1])):
        raise UnsafeLatex(m.group(1))
    return content


class Converter:
    """Collects image references so the caller can copy the files next to the .tex."""

    def __init__(self, image_for, drawings: list[str] | None = None):
        self.image_for = image_for  # url → local filename (or None)
        self.drawings = drawings or []  # LaTeX of each handwriting block of the page, in order
        self.images: set[str] = set()

    def convert(self, source: str, heading_offset: int = 0) -> str:
        tokens = _md.parse(latex_delimiters_to_dollars(source))
        out = self._blocks(tokens, heading_offset) + "".join(self.drawings)  # any left over goes at the end
        return out.strip() + "\n"

    def _blocks(self, toks, hoff: int) -> str:
        out: list[str] = []
        lists: list[str] = []
        i = 0
        while i < len(toks):
            t = toks[i]
            ty = t.type
            if ty == "heading_open":
                level = int(t.tag[1]) + hoff
                cmd = ["section", "subsection", "subsubsection", "paragraph", "subparagraph", "subparagraph"][min(level, 6) - 1]
                out.append(f"\n\\{cmd}*{{{self._inline(toks[i + 1].children)}}}\n")
                i += 3
                continue
            if ty == "paragraph_open" and self.drawings and toks[i + 1].content.strip() in DRAWING:
                out.append(self.drawings.pop(0))
                i += 3
                continue
            if ty == "paragraph_open":
                out.append(self._inline(toks[i + 1].children) + ("\n" if lists else "\n\n"))
                i += 3
                continue
            if ty in ("bullet_list_open", "ordered_list_open"):
                env = "itemize" if ty.startswith("bullet") else "enumerate"
                lists.append(env)
                out.append(f"\\begin{{{env}}}\n")
            elif ty in ("bullet_list_close", "ordered_list_close"):
                out.append(f"\\end{{{lists.pop()}}}\n")
            elif ty == "list_item_open":
                box = ""
                if t.attrs.get("class") == "task-list-item" or "task-list-item" in str(t.attrs.get("class", "")):
                    nxt = toks[i + 2].children if i + 2 < len(toks) and toks[i + 2].children else []
                    checked = any(c.type == "html_inline" and "checked" in c.content for c in nxt)
                    box = "[{[x]}] " if checked else "[{[\\phantom{x}]}] "  # plain text: works with any engine
                out.append(f"\\item{box} ")
            elif ty == "fence" or ty == "code_block":
                lang = (t.info or "").strip()
                out.append(("% " + lang + "\n" if lang else "") + "\\begin{Verbatim}[fontsize=\\small,frame=single]\n"
                           + t.content.rstrip("\n") + "\n\\end{Verbatim}\n\n")
            elif ty in ("math_block", "math_block_label"):
                out.append("\\[\n" + safe_math(t.content.strip()) + "\n\\]\n\n")
            elif ty == "blockquote_open":
                out.append("\\begin{quote}\n")
            elif ty == "blockquote_close":
                out.append("\\end{quote}\n\n")
            elif ty == "hr":
                out.append("\n\\noindent\\rule{\\linewidth}{0.4pt}\n\n")
            elif ty == "table_open":
                j = i
                while toks[j].type != "table_close":
                    j += 1
                out.append(self._table(toks[i:j + 1]))
                i = j + 1
                continue
            i += 1
        return "".join(out)

    def _table(self, toks) -> str:
        rows, row, header_rows = [], [], 0
        in_head = False
        for k, t in enumerate(toks):
            if t.type == "thead_open":
                in_head = True
            elif t.type == "thead_close":
                in_head = False
            elif t.type in ("th_open", "td_open"):
                row.append(self._inline(toks[k + 1].children or [], cell=True))
            elif t.type == "tr_close":
                rows.append(row)
                header_rows += in_head
                row = []
        if not rows:
            return ""
        n = max(len(r) for r in rows)
        # \relax after the rules: booktabs would read a cell starting with "(" as its optional trim argument
        # a line of the page holds about 90 letters: wider tables get columns that break the text
        plain = [[re.sub(r"\\includegraphics\[.*?\]\{.*?\}", "x" * 15, c) for c in r] for r in rows]
        plain = [[re.sub(r"\\[a-zA-Z]+(\{[^{}]*\}(?=\{))?|[{}$]", "", c) for c in r] for r in plain]
        wide = [max((len(r[k]) for r in plain if k < len(r)), default=0) for k in range(n)]
        cols = "l" * n
        if sum(wide) + 2 * n > 90:
            # every column fits its longest word; what is left goes to the ones with more text
            word = [max((len(w) for r in plain if k < len(r) for w in r[k].split()), default=0) for k in range(n)]
            word = [min(w, 30) + 2 for w in word]
            more = [max(0, min(w, 200) - x) for w, x in zip(wide, word)]
            room = max(0, 88 - 2.4 * n - sum(word))
            size = [x + room * m / (sum(more) or 1) for x, m in zip(word, more)]
            cols = "".join(f">{{\\raggedright\\arraybackslash}}p{{{w / sum(size) * (1 - 0.026 * n):.3f}\\linewidth}}" for w in size)
        lines = ["\\begin{longtable}{" + cols + "}", "\\toprule\\relax"]
        for idx, r in enumerate(rows):
            lines.append(" & ".join(r + [""] * (n - len(r))) + r" \\")
            if idx + 1 == header_rows:
                lines.append("\\midrule\\relax")
        lines += ["\\bottomrule", "\\end{longtable}", ""]
        return "\n".join(lines) + "\n"

    def _inline(self, children, cell: bool = False) -> str:
        out = []
        link_stack = []
        for c in children or []:
            ty = c.type
            if ty == "text":
                out.append(esc(c.content))
            elif ty == "math_inline":
                out.append(f"${safe_math(c.content)}$")
            elif ty == "math_inline_double":
                out.append(f"\\[{safe_math(c.content)}\\]")
            elif ty == "code_inline":
                out.append("\\texttt{" + esc(c.content) + "}")
            elif ty == "strong_open":
                out.append("\\textbf{")
            elif ty == "em_open":
                out.append("\\emph{")
            elif ty == "s_open":
                out.append("\\sout{")
            elif ty in ("strong_close", "em_close", "s_close"):
                out.append("}")
            elif ty in ("softbreak",):
                out.append("\n")
            elif ty == "hardbreak":
                out.append("\\\\\n")
            elif ty == "link_open":
                href = c.attrs.get("href", "")
                link_stack.append(href)
                out.append("\\href{" + href.replace("%", r"\%").replace("#", r"\#") + "}{")
            elif ty == "link_close":
                link_stack.pop() if link_stack else None
                out.append("}")
            elif ty == "image":
                src = c.attrs.get("src", "")
                local = self.image_for(src)
                alt = esc("".join(ch.content for ch in (c.children or [])))
                if local:
                    self.images.add(local)
                    if cell:
                        out.append(f"\\includegraphics[width=2.2cm,height=2.2cm,keepaspectratio]{{{local}}}")
                        continue
                    out.append("\n\\begin{center}\\includegraphics[width=0.8\\linewidth,height=0.45\\textheight,keepaspectratio]{"
                               + local + "}" + (f"\\\\\\small {alt}" if alt else "") + "\\end{center}\n")
                else:
                    out.append(f"[{alt or 'imagem'}: \\url{{{src}}}]")
            elif ty == "html_inline":
                continue
        return "".join(out)


def pictures(names: list[str], height: float = 0.93) -> str:
    """Drawings one right below the other, with no space between them."""
    size = f"[width=\\linewidth,height={height}\\textheight,keepaspectratio]"
    return "\n\n" + "\\par\\nointerlineskip\n".join(f"\\noindent\\includegraphics{size}{{{n}}}" for n in names) + "\n\n"


_ATT = re.compile(r"/api/attachments/(\d+)")


def attachment_id(url: str) -> int | None:
    m = _ATT.search(url)
    return int(m.group(1)) if m else None
