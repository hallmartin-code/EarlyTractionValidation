"""Text normalization helpers shared by extraction, analysis, grounding and reporting."""

from __future__ import annotations

import re
import unicodedata

_BULLETS = "•●▪■◦‣∙·–—�"
_BULLET_PREFIX = re.compile(rf"^\s*(?:[{re.escape(_BULLETS)}]|[-*>]|o(?=\s)|\d{{1,2}}[.)](?=\s))\s*")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"', "–": "-", "—": "-",
                         "−": "-", " ": " ", " ": " ", " ": " ", "…": "..."})
_WS = re.compile(r"\s+")


def clean_text(text: str) -> str:
    """NFKC-normalize, unify quotes/dashes and collapse whitespace (keeps case and punctuation)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return _WS.sub(" ", text).strip()


def strip_bullet(text: str) -> str:
    previous = None
    while previous != text:
        previous = text
        text = _BULLET_PREFIX.sub("", text, count=1)
    return text.strip()


def is_bullet_only(text: str) -> bool:
    return bool(text) and all(ch in _BULLETS or ch.isspace() for ch in text)


def normalize_for_match(text: str) -> str:
    """Lowercase form used for quote matching (punctuation that carries meaning in figures is kept)."""
    text = clean_text(text).lower()
    text = re.sub(r"[^\w$%.,/+&:-]+", " ", text)
    return _WS.sub(" ", text).strip()


def shorten(text: str, limit: int, ellipsis: str = "…") -> str:
    """Trim to `limit` characters at a sentence or word boundary."""
    text = _WS.sub(" ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - len(ellipsis))]
    sentence_end = max(cut.rfind(". "), cut.rfind("; "))
    if sentence_end >= limit * 0.6:
        return cut[:sentence_end].rstrip() + ("." if cut[sentence_end] == "." else ellipsis)
    space = cut.rfind(" ")
    if space >= limit * 0.5:
        cut = cut[:space]
    return cut.rstrip(" ,;:-(") + ellipsis


def excerpt_of(text: str, limit: int = 240) -> str:
    """A verbatim prefix of `text` (no ellipsis) so it remains a substring of the source."""
    text = clean_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    return cut[:space] if space > limit * 0.6 else cut


def split_clauses(text: str) -> list[str]:
    """Split a slide statement into claim-sized clauses (sentences, pipes, semicolons)."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z$0-9\"'(])|\s+\|\s+|;\s+", clean_text(text))
    return [p.strip(" .") for p in parts if p and p.strip(" .")]


def slide_ref(slides) -> str:
    ordered = sorted(set(slides))
    if not ordered:
        return ""
    return "S" + ", S".join(str(s) for s in ordered[:4]) + ("…" if len(ordered) > 4 else "")


def join_names(names: list[str], limit: int = 3) -> str:
    names = [n for n in names if n]
    if not names:
        return ""
    if len(names) <= limit:
        return ", ".join(names)
    return ", ".join(names[:limit]) + f" +{len(names) - limit}"


def plural(count: int | float, singular: str, plural_form: str | None = None) -> str:
    n = int(count)
    return f"{n:,} {singular if n == 1 else (plural_form or singular + 's')}"
