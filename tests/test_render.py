"""LaTeX in Markdown as people actually type it in a lab chat."""

import pytest

from quanta.notebook.render import render_markdown


def maths(src: str) -> list[str]:
    import re

    return re.findall(r'class="math (?:inline|display|block)">\s*(.*?)\s*</', render_markdown(src), re.S)


@pytest.mark.parametrize("src, expected", [
    (r"$\int_{-x}^{x} f(x)\,dx$", [r"\int_{-x}^{x} f(x)\,dx"]),
    (r"A energia é \(E = h\nu\) e pronto", [r"E = h\nu"]),
    (r"temos \( \alpha \) com espaço", [r"\alpha"]),
    ("Equação:\n\\[ \\nabla^2 \\psi = 0 \\]", [r"\nabla^2 \psi = 0"]),
    (r"$a_1 + a_2 = b_{12}$ e $x_i$", ["a_1 + a_2 = b_{12}", "x_i"]),
    (r"$a*b*c$ e $f^*(x)$", ["a*b*c", "f^*(x)"]),
    (r"temos $$E=mc^2$$ aqui", ["E=mc^2"]),
    (r"$E = 2$ eV", ["E = 2"]),
])
def test_math_is_recognized(src, expected):
    assert maths(src) == expected


@pytest.mark.parametrize("src", [
    "Custou R$ 50 e o outro R$ 30",
    "Custou R$50 e o outro R$30",
    "Orçamento: R$ 1.200,00 (bomba) + R$ 350,00 (óleo)",
    "US$ 20 ou US$ 30?",
])
def test_money_is_not_math(src):
    assert maths(src) == [], render_markdown(src)


def test_code_is_left_alone():
    src = "use `\\(x\\)` no código e\n```\nprint('\\[x\\]')\n```\nmas \\(y\\) é math"
    html = render_markdown(src)
    assert "<code>\\(x\\)</code>" in html and "\\[x\\]" in html
    assert maths(src) == ["y"]


def test_matrix_block():
    assert maths("$$\\begin{pmatrix} 1 & 0 \\\\ 0 & 1 \\end{pmatrix}$$") == [r"\begin{pmatrix} 1 &amp; 0 \\ 0 &amp; 1 \end{pmatrix}"]
