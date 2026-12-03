"""A tiny template engine written from scratch.

Syntax
------
- ``{{ var }}`` — variable substitution, HTML-escaped by default.
- ``{{ var | raw }}`` — unescaped substitution (for trusted HTML).
- ``{% for item in items %}...{% endfor %}`` — loop over a list.
  Inside the loop ``loop.index`` (1-based), ``loop.index0``,
  ``loop.first`` and ``loop.last`` are available.
- ``{% if cond %}...{% else %}...{% endif %}`` — conditional.
  ``cond`` is a variable (truthiness), ``not var``, or a comparison
  ``var == literal`` / ``var != literal`` where the literal may be a
  quoted string, a number, ``true``/``false`` or another variable.

Variables support dotted lookup (``post.title``, ``items.0``) over
dicts, objects and sequences.  An undefined variable renders as an
empty string and is falsy in conditions — templates never crash on
missing data.  Loops and conditionals nest freely.
"""

from __future__ import annotations

import html
import re

__all__ = ["render_template", "Template", "TemplateError"]


class TemplateError(Exception):
    """Raised when a template is malformed (unbalanced tags, etc.)."""


_TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\})", re.DOTALL)
_FOR_RE = re.compile(r"^for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+(.+)$", re.DOTALL)
_VAR_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\s*(?:\|\s*([A-Za-z]+))?$")
_UNDEFINED = object()


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------

class _Text:
    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text

    def render(self, scopes: list[dict]) -> str:
        return self.text


class _Var:
    __slots__ = ("expr", "raw")

    def __init__(self, expr: str, raw: bool) -> None:
        self.expr = expr
        self.raw = raw

    def render(self, scopes: list[dict]) -> str:
        value = _lookup(self.expr, scopes)
        if value is _UNDEFINED or value is None:
            return ""
        text = str(value)
        return text if self.raw else html.escape(text, quote=True)


class _For:
    __slots__ = ("name", "expr", "body")

    def __init__(self, name: str, expr: str, body: list) -> None:
        self.name = name
        self.expr = expr
        self.body = body

    def render(self, scopes: list[dict]) -> str:
        iterable = _lookup(self.expr, scopes)
        if iterable is _UNDEFINED or iterable is None:
            return ""
        try:
            items = list(iterable)
        except TypeError:
            return ""
        parts: list[str] = []
        total = len(items)
        for idx, item in enumerate(items):
            scope = {
                self.name: item,
                "loop": {
                    "index": idx + 1,
                    "index0": idx,
                    "first": idx == 0,
                    "last": idx == total - 1,
                    "length": total,
                },
            }
            scopes.append(scope)
            parts.append(_render_nodes(self.body, scopes))
            scopes.pop()
        return "".join(parts)


class _If:
    __slots__ = ("cond", "body", "else_body")

    def __init__(self, cond: str, body: list, else_body: list) -> None:
        self.cond = cond
        self.body = body
        self.else_body = else_body

    def render(self, scopes: list[dict]) -> str:
        branch = self.body if _eval_condition(self.cond, scopes) else self.else_body
        return _render_nodes(branch, scopes)


def _render_nodes(nodes: list, scopes: list[dict]) -> str:
    return "".join(node.render(scopes) for node in nodes)


# ---------------------------------------------------------------------------
# Variable lookup and conditions
# ---------------------------------------------------------------------------

def _lookup(expr: str, scopes: list[dict]):
    expr = expr.strip()
    if not expr:
        return _UNDEFINED
    parts = expr.split(".")
    value = _UNDEFINED
    for scope in reversed(scopes):
        if parts[0] in scope:
            value = scope[parts[0]]
            break
    if value is _UNDEFINED:
        return _UNDEFINED
    for part in parts[1:]:
        if value is None:
            return _UNDEFINED
        if isinstance(value, dict):
            if part not in value:
                return _UNDEFINED
            value = value[part]
        elif isinstance(value, (list, tuple)) and part.isdigit():
            idx = int(part)
            if idx >= len(value):
                return _UNDEFINED
            value = value[idx]
        elif hasattr(value, part):
            value = getattr(value, part)
        else:
            return _UNDEFINED
    return value


def _operand(token: str, scopes: list[dict]):
    token = token.strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
        return token[1:-1]
    lowered = token.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    if lowered in ("none", "null"):
        return None
    try:
        return int(token)
    except ValueError:
        pass
    try:
        return float(token)
    except ValueError:
        pass
    value = _lookup(token, scopes)
    return None if value is _UNDEFINED else value


def _eval_condition(cond: str, scopes: list[dict]) -> bool:
    cond = cond.strip()
    if cond.startswith("not "):
        return not _eval_condition(cond[4:], scopes)
    for op in ("==", "!="):
        if op in cond:
            left, _, right = cond.partition(op)
            equal = _operand(left, scopes) == _operand(right, scopes)
            return equal if op == "==" else not equal
    value = _lookup(cond, scopes)
    if value is _UNDEFINED:
        return False
    return bool(value)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _parse(tokens: list[str], pos: int, end_tags: tuple[str, ...]):
    """Parse nodes until a tag in *end_tags*; return (nodes, pos, end_tag)."""
    nodes: list = []
    while pos < len(tokens):
        token = tokens[pos]
        if token.startswith("{%") and token.endswith("%}"):
            inner = token[2:-2].strip()
            keyword = inner.split(None, 1)[0] if inner else ""
            if keyword in end_tags:
                return nodes, pos, inner
            if keyword == "for":
                match = _FOR_RE.match(inner)
                if not match:
                    raise TemplateError(f"malformed for tag: {inner!r}")
                body, pos, end = _parse(tokens, pos + 1, ("endfor",))
                if end is None:
                    raise TemplateError("for tag without endfor")
                nodes.append(_For(match.group(1), match.group(2).strip(), body))
                pos += 1
                continue
            if keyword == "if":
                cond = inner[2:].strip()
                if not cond:
                    raise TemplateError("if tag without a condition")
                body, pos, end = _parse(tokens, pos + 1, ("else", "endif"))
                if end is None:
                    raise TemplateError("if tag without endif")
                else_body: list = []
                if end.split(None, 1)[0] == "else":
                    else_body, pos, end = _parse(tokens, pos + 1, ("endif",))
                    if end is None:
                        raise TemplateError("else without endif")
                nodes.append(_If(cond, body, else_body))
                pos += 1
                continue
            raise TemplateError(f"unknown template tag: {inner!r}")
        if token.startswith("{{") and token.endswith("}}"):
            inner = token[2:-2].strip()
            match = _VAR_RE.match(inner)
            if not match:
                raise TemplateError(f"malformed variable tag: {inner!r}")
            filt = (match.group(2) or "").lower()
            if filt not in ("", "raw", "escape"):
                raise TemplateError(f"unknown filter: {filt!r}")
            nodes.append(_Var(match.group(1), raw=(filt == "raw")))
            pos += 1
            continue
        if token:
            nodes.append(_Text(token))
        pos += 1
    return nodes, pos, None


class Template:
    """A parsed template that can be rendered many times."""

    def __init__(self, source: str) -> None:
        tokens = [t for t in _TOKEN_RE.split(source) if t != ""]
        self._nodes, _, end = _parse(tokens, 0, ())
        if end is not None:  # pragma: no cover - guarded by _parse
            raise TemplateError(f"unexpected tag: {end!r}")

    def render(self, context: dict | None = None, **kwargs) -> str:
        ctx: dict = {}
        if context:
            ctx.update(context)
        ctx.update(kwargs)
        return _render_nodes(self._nodes, [ctx])


def render_template(source: str, context: dict | None = None, **kwargs) -> str:
    """Render *source* with *context* in one call."""
    return Template(source).render(context, **kwargs)
