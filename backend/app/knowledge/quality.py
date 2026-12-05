"""Detect garbled PDF text (broken font encodings) so it never becomes a concept or a definition.

Typical damage in the wild: capitals replaced by digits or Latin-Extended glyphs ("8nterdependence",
"5orest", "ā.Ă"), ligatures left as single code points. Ligatures are repaired by NFKC; digit/glyph
substitutions cannot be repaired reliably, so such tokens are treated as unusable.
"""
import re
import unicodedata

_CLEAN = re.compile(r"[A-Za-z](?:[A-Za-z'\-]*[A-Za-z])?")
_EDGE = re.compile(r"^[^\w]+|[^\w]+$")
_ORDINAL_OR_UNIT = re.compile(r"^\d+(?:st|nd|rd|th|s|x|d|D|m|mm|cm|km|kg|g|mg|l|ml|hz|Hz|kHz|MHz|W|Wh|kWh|V|A|K|C|F|°C|%)$")
_BAD_GLYPH = re.compile(r"[Ā-ɏ-�]")


def normalize(text: str) -> str:
    """NFKC folds ligatures (ﬁ -> fi) and fullwidth forms; whitespace is left to the caller."""
    return unicodedata.normalize("NFKC", text)


def is_clean_word(token: str) -> bool:
    return bool(_CLEAN.fullmatch(token))


def _is_bad(token: str) -> bool:
    token = _EDGE.sub("", token)
    if not token or not any(c.isalpha() for c in token) and not _BAD_GLYPH.search(token):
        return False
    if _BAD_GLYPH.search(token):
        return True
    if any(c.isdigit() for c in token) and any(c.isalpha() for c in token):
        return not _ORDINAL_OR_UNIT.match(token) and not re.fullmatch(r"[A-Z][A-Za-z]{0,3}\d+[A-Za-z0-9]*", token)  # allow H2O, CO2
    return False


def garble_ratio(text: str) -> float:
    """Share of whitespace-separated tokens that look corrupted (0 = clean)."""
    tokens = [t for t in text.split() if any(c.isalnum() or _BAD_GLYPH.search(c) for c in t)]
    if not tokens:
        return 0.0
    return sum(_is_bad(t) for t in tokens) / len(tokens)


def usable_text(text: str, max_ratio: float = 0.35) -> bool:
    return garble_ratio(text) <= max_ratio
