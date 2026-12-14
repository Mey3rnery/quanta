"""Markdown → HTML. Math is left as `$…$` / `$$…$$` spans for KaTeX in the browser.

Accepted math delimiters: $…$, $$…$$, \\(…\\) and \\[…\\] (the LaTeX ones are rewritten to
dollars first, outside code). Money like "R$ 50" or "R$50 e R$30" stays text: an opening $
can't be followed by a space and a closing $ can't touch a digit.
"""

import re

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

_md = (
    MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False})
    .enable("table")
    .enable("strikethrough")
    .use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True)
    .use(tasklists_plugin)
)


def _display_inline(self, tokens, idx, options, env):
    # `$$…$$` written inside a paragraph (no blank line around it) is still display math.
    return f'<span class="math display">{escapeHtml(tokens[idx].content)}</span>'


_md.add_render_rule("math_inline_double", _display_inline)

# fenced blocks and inline code are left untouched by the delimiter rewrite
_CODE = re.compile(r"(```.*?```|~~~.*?~~~|`[^`\n]*`)", re.S)
_PAREN = re.compile(r"\\\((.+?)\\\)", re.S)
_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.S)


def latex_delimiters_to_dollars(source: str) -> str:
    parts = _CODE.split(source)
    for i in range(0, len(parts), 2):  # even indexes are outside code
        text = _BRACKET.sub(lambda m: "$$" + m.group(1).strip() + "$$", parts[i])
        parts[i] = _PAREN.sub(lambda m: "$" + m.group(1).strip() + "$", text)
    return "".join(parts)


def render_markdown(source: str) -> str:
    return _md.render(latex_delimiters_to_dollars(source))
