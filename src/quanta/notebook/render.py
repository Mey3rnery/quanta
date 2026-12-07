"""Markdown → HTML. Math is left as `$…$` / `$$…$$` spans for KaTeX in the browser."""

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

_md = (
    MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False})
    .enable("table")
    .enable("strikethrough")
    .use(dollarmath_plugin, allow_space=True, double_inline=True)
    .use(tasklists_plugin)
)


def _display_inline(self, tokens, idx, options, env):
    # `$$…$$` written inside a paragraph (no blank line around it) is still display math.
    return f'<span class="math display">{escapeHtml(tokens[idx].content)}</span>'


_md.add_render_rule("math_inline_double", _display_inline)


def render_markdown(source: str) -> str:
    return _md.render(source)
