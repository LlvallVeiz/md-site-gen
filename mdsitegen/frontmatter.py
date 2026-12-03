"""YAML-like front-matter parsing for Markdown posts.

A front-matter block is a run of ``key: value`` lines between two
``---`` lines at the very top of a file::

    ---
    title: Hello World
    date: 2024-01-15
    tags: python, web
    draft: false
    slug: hello-world
    ---

Recognised keys: ``title``, ``date`` (``YYYY-MM-DD``), ``tags``
(comma-separated or ``[a, b]``), ``draft`` (true/false) and ``slug``.
Unknown keys are kept as plain strings so templates can use them.
Files without front matter are returned unchanged with default
metadata; the builder then derives a title from the first heading
or the filename.
"""

from __future__ import annotations

import re

__all__ = ["parse_front_matter", "default_metadata", "extract_title"]

_TRUE = {"true", "yes", "1", "on"}
_FALSE = {"false", "no", "0", "off", ""}
_HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$", re.MULTILINE)


def default_metadata() -> dict:
    return {"title": "", "date": "", "tags": [], "draft": False, "slug": ""}


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _parse_tags(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    if not value.strip():
        return []
    return [_strip_quotes(part) for part in value.split(",") if part.strip()]


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    return bool(lowered)


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Split *text* into ``(metadata, body)``.

    The metadata dict always contains ``title``, ``date``, ``tags``,
    ``draft`` and ``slug`` (with sensible defaults), plus any extra
    keys found in the block.
    """
    metadata = default_metadata()
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalised.split("\n")

    if not lines or lines[0].strip() != "---":
        return metadata, text

    closing = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            closing = idx
            break
    if closing is None:
        # No closing fence: treat the whole file as body.
        return metadata, text

    for raw in lines[1:closing]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if ":" not in raw:
            continue
        key, _, value = raw.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "tags":
            metadata["tags"] = _parse_tags(value)
        elif key == "draft":
            metadata["draft"] = _parse_bool(value)
        elif key in ("title", "date", "slug"):
            metadata[key] = _strip_quotes(value)
        elif key:
            metadata[key] = _strip_quotes(value)

    body = "\n".join(lines[closing + 1:])
    return metadata, body.lstrip("\n")


def extract_title(metadata: dict, body: str, filename: str = "") -> str:
    """Best title for a post: front matter, else first heading, else filename."""
    if metadata.get("title"):
        return str(metadata["title"])
    match = _HEADING_RE.search(body)
    if match:
        # Strip simple inline markers from the heading text.
        title = re.sub(r"[*_`]", "", match.group(1)).strip()
        if title:
            return title
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = stem.replace("-", " ").replace("_", " ").strip()
    return stem.title() if stem else "Untitled"
