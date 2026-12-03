"""A small Markdown-to-HTML converter written from scratch (stdlib only).

Supported block constructs
--------------------------
- ATX headings ``#`` .. ``######``
- Paragraphs
- Fenced code blocks (``` with an optional language)
- Ordered and unordered lists, nested by indentation
- Blockquotes (``>``), parsed recursively
- Pipe tables with a header separator row and ``:`` alignment markers
- Horizontal rules (``---`` / ``***`` / ``___``)

Supported inline constructs
---------------------------
- ``**bold**`` / ``__bold__``, ``*italic*`` / ``_italic_``
- `` `inline code` `` (markup inside backticks stays literal)
- Links ``[text](url)`` and images ``![alt](url)``

All text and code content is HTML-escaped, and attribute values are
escaped for quotes as well.  This is intentionally *not* a full
CommonMark implementation; see the project README for limitations.
"""

from __future__ import annotations

import html
import re

__all__ = ["markdown_to_html", "parse_inline", "escape_html", "escape_attr"]


def escape_html(text: str) -> str:
    """Escape ``&``, ``<`` and ``>`` for use in HTML text content."""
    return html.escape(text, quote=False)


def escape_attr(text: str) -> str:
    """Escape a value for use inside a double-quoted HTML attribute."""
    return html.escape(text, quote=True)


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------

def _find_link_end(text: str, start: int) -> tuple[str, str, int] | None:
    """Parse ``[label](url)`` starting at ``text[start] == '['``.

    Returns ``(label, url, index_after_closing_paren)`` or ``None``.
    """
    close = text.find("](", start + 1)
    if close == -1:
        return None
    paren = text.find(")", close + 2)
    if paren == -1:
        return None
    label = text[start + 1:close]
    raw_url = text[close + 2:paren].strip()
    # Drop an optional "title" part: [x](url "title")
    url = raw_url.split()[0] if raw_url else ""
    return label, url, paren + 1


def parse_inline(text: str) -> str:
    """Render inline Markdown in *text* to HTML."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]

        # --- code span: content is literal, markup is NOT interpreted ---
        if ch == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            ticks = text[i:j]
            end = text.find(ticks, j)
            if end == -1:
                out.append(escape_html(ticks))
                i = j
                continue
            code = text[j:end]
            # CommonMark nicety: `` ` code ` `` -> "code"
            if len(code) >= 2 and code[0] == " " and code[-1] == " " and code.strip():
                code = code[1:-1]
            out.append(f"<code>{escape_html(code)}</code>")
            i = end + len(ticks)
            continue

        # --- image ---
        if ch == "!" and i + 1 < n and text[i + 1] == "[":
            parsed = _find_link_end(text, i + 1)
            if parsed is not None:
                alt, url, after = parsed
                out.append(
                    f'<img src="{escape_attr(url)}" alt="{escape_attr(alt)}">'
                )
                i = after
                continue
            out.append(escape_html(ch))
            i += 1
            continue

        # --- link ---
        if ch == "[":
            parsed = _find_link_end(text, i)
            if parsed is not None:
                label, url, after = parsed
                out.append(
                    f'<a href="{escape_attr(url)}">{parse_inline(label)}</a>'
                )
                i = after
                continue
            out.append(escape_html(ch))
            i += 1
            continue

        # --- bold: **text** or __text__ ---
        if text.startswith("**", i) or text.startswith("__", i):
            marker = text[i:i + 2]
            end = text.find(marker, i + 2)
            if end > i + 2:
                out.append(f"<strong>{parse_inline(text[i + 2:end])}</strong>")
                i = end + 2
                continue
            out.append(escape_html(marker))
            i += 2
            continue

        # --- italic: *text* or _text_ ---
        if ch in "*_":
            end = text.find(ch, i + 1)
            if end > i + 1:
                out.append(f"<em>{parse_inline(text[i + 1:end])}</em>")
                i = end + 1
                continue
            out.append(escape_html(ch))
            i += 1
            continue

        # --- plain character ---
        out.append(escape_html(ch))
        i += 1

    return "".join(out)


# ---------------------------------------------------------------------------
# Block parsing helpers
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)\d{1,9}[.)]\s+(.*)$")
_FENCE_RE = re.compile(r"^\s*```+\s*([A-Za-z0-9_+-]*)\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")


def _indent_of(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def _split_table_row(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def _is_table_separator(line: str) -> bool:
    if "-" not in line:
        return False
    return bool(_TABLE_SEP_RE.match(line)) and all(
        set(cell) <= set("-: ") and "-" in cell
        for cell in _split_table_row(line)
    )


def _alignment(sep_cell: str) -> str | None:
    cell = sep_cell.strip()
    left = cell.startswith(":")
    right = cell.endswith(":")
    if left and right:
        return "center"
    if right:
        return "right"
    if left:
        return "left"
    return None


def _render_table(header: list[str], aligns: list[str | None],
                  rows: list[list[str]]) -> str:
    def cell(tag: str, content: str, align: str | None) -> str:
        style = f' style="text-align:{align}"' if align else ""
        return f"<{tag}{style}>{parse_inline(content)}</{tag}>"

    parts = ["<table>", "<thead>", "<tr>"]
    for idx, head in enumerate(header):
        align = aligns[idx] if idx < len(aligns) else None
        parts.append(cell("th", head, align))
    parts += ["</tr>", "</thead>", "<tbody>"]
    for row in rows:
        parts.append("<tr>")
        for idx in range(len(header)):
            content = row[idx] if idx < len(row) else ""
            align = aligns[idx] if idx < len(aligns) else None
            parts.append(cell("td", content, align))
        parts.append("</tr>")
    parts += ["</tbody>", "</table>"]
    return "\n".join(parts)


# --- lists -----------------------------------------------------------------

class _ListItem:
    __slots__ = ("text", "sublists")

    def __init__(self, text: str) -> None:
        self.text = text
        self.sublists: list[_List] = []


class _List:
    __slots__ = ("ordered", "items")

    def __init__(self, ordered: bool) -> None:
        self.ordered = ordered
        self.items: list[_ListItem] = []


def _build_lists(items: list[tuple[int, bool, str]]) -> list[_List]:
    """Turn flat ``(indent, ordered, text)`` items into nested lists."""
    roots: list[_List] = []
    stack: list[tuple[int, _List]] = []
    for indent, ordered, text in items:
        item = _ListItem(text)
        while stack and stack[-1][0] > indent:
            stack.pop()
        if stack and stack[-1][0] == indent and stack[-1][1].ordered == ordered:
            stack[-1][1].items.append(item)
            continue
        if stack and stack[-1][0] == indent:
            stack.pop()  # marker type changed at same level: new list
        new_list = _List(ordered)
        new_list.items.append(item)
        if stack:
            stack[-1][1].items[-1].sublists.append(new_list)
        else:
            roots.append(new_list)
        stack.append((indent, new_list))
    return roots


def _render_list(lst: _List) -> str:
    tag = "ol" if lst.ordered else "ul"
    parts = [f"<{tag}>"]
    for item in lst.items:
        inner = parse_inline(item.text)
        for sub in item.sublists:
            inner += "\n" + _render_list(sub)
        parts.append(f"<li>{inner}</li>")
    parts.append(f"</{tag}>")
    return "\n".join(parts)


def _match_list_item(line: str) -> tuple[int, bool, str] | None:
    m = _UL_RE.match(line.expandtabs(4))
    if m:
        return len(m.group(1)), False, m.group(2).strip()
    m = _OL_RE.match(line.expandtabs(4))
    if m:
        return len(m.group(1)), True, m.group(2).strip()
    return None


def _starts_block(line: str, next_line: str | None) -> bool:
    """True when *line* begins a non-paragraph block."""
    if _HEADING_RE.match(line) or _FENCE_RE.match(line) or _HR_RE.match(line):
        return True
    if line.lstrip().startswith(">"):
        return True
    if _match_list_item(line) is not None:
        return True
    if "|" in line and next_line is not None and _is_table_separator(next_line):
        return True
    return False


# ---------------------------------------------------------------------------
# Block parser
# ---------------------------------------------------------------------------

def markdown_to_html(text: str) -> str:
    """Convert Markdown *text* to an HTML fragment."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        if not line.strip():
            i += 1
            continue

        # Fenced code block
        fence = _FENCE_RE.match(line)
        if fence:
            lang = fence.group(1)
            i += 1
            code_lines: list[str] = []
            while i < n and not _FENCE_RE.match(lines[i]):
                code_lines.append(lines[i])
                i += 1
            i += 1  # consume closing fence (or run past EOF harmlessly)
            code = escape_html("\n".join(code_lines))
            if lang:
                blocks.append(
                    f'<pre><code class="language-{escape_attr(lang)}">'
                    f"{code}</code></pre>"
                )
            else:
                blocks.append(f"<pre><code>{code}</code></pre>")
            continue

        # Heading
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            blocks.append(
                f"<h{level}>{parse_inline(heading.group(2))}</h{level}>"
            )
            i += 1
            continue

        # Horizontal rule
        if _HR_RE.match(line):
            blocks.append("<hr>")
            i += 1
            continue

        # Blockquote (parsed recursively so inner markup works)
        if line.lstrip().startswith(">"):
            inner_lines: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                stripped = lines[i].lstrip()[1:]
                if stripped.startswith(" "):
                    stripped = stripped[1:]
                inner_lines.append(stripped)
                i += 1
            inner_html = markdown_to_html("\n".join(inner_lines))
            blocks.append(f"<blockquote>\n{inner_html}\n</blockquote>")
            continue

        # Table: header row followed by a separator row
        if "|" in line and i + 1 < n and _is_table_separator(lines[i + 1]):
            header = _split_table_row(line)
            aligns = [_alignment(c) for c in _split_table_row(lines[i + 1])]
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_table_row(lines[i]))
                i += 1
            blocks.append(_render_table(header, aligns, rows))
            continue

        # List (possibly nested)
        if _match_list_item(line) is not None:
            items: list[tuple[int, bool, str]] = []
            while i < n:
                matched = _match_list_item(lines[i])
                if matched is None:
                    break
                items.append(matched)
                i += 1
            for lst in _build_lists(items):
                blocks.append(_render_list(lst))
            continue

        # Paragraph: gather until a blank line or another block starts
        para_lines = [line.strip()]
        i += 1
        while i < n and lines[i].strip():
            nxt = lines[i + 1] if i + 1 < n else None
            if _starts_block(lines[i], nxt):
                break
            para_lines.append(lines[i].strip())
            i += 1
        blocks.append(f"<p>{parse_inline(' '.join(para_lines))}</p>")

    return "\n".join(blocks)
