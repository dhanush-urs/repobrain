"""
text.py — Centralized Unicode-safe text utilities for RepoBrain.

Design principles:
  - Unicode is valid. Em-dashes, smart quotes, multilingual text are all fine.
  - Only STRUCTURAL corruption (lone surrogates, invalid byte sequences) is fixed.
  - No lossy replacements of valid Unicode characters.
  - json.dumps(ensure_ascii=False) is used end-to-end — UTF-8 JSON is the standard.
  - All normalization is done at serialization boundaries, not in business logic.
"""
from __future__ import annotations

import json
import logging
import unicodedata

logger = logging.getLogger(__name__)


def ensure_valid_utf8(text: str) -> str:
    """
    Repair a Python string that may contain lone surrogates (the only structural
    corruption that makes a str un-serializable to UTF-8 JSON).

    Valid Unicode — including em-dashes (U+2014), smart quotes, emoji,
    multilingual text, and markdown — passes through unchanged.

    Only lone surrogates (U+D800–U+DFFF without a matching pair) are replaced
    with U+FFFD (Unicode Replacement Character), the standard safe replacement.

    This is NOT lossy for any real-world text. Lone surrogates only appear in
    malformed data from broken decoders.
    """
    if not isinstance(text, str):
        return text
    try:
        # Round-trip through UTF-8 with surrogatepass to detect lone surrogates,
        # then decode with errors='replace' to substitute U+FFFD for each bad byte.
        return text.encode("utf-8", errors="surrogatepass").decode(
            "utf-8", errors="replace"
        )
    except Exception as exc:
        logger.warning(
            "[text] ensure_valid_utf8 unexpected error, returning original: %s", exc
        )
        return text


def sanitize_for_json(obj: object) -> object:
    """
    Recursively walk a JSON-serializable structure and repair any strings that
    contain lone surrogates.

    Valid Unicode characters (em-dashes, emoji, etc.) are preserved exactly.
    Only structurally invalid surrogate pairs are repaired.

    Call this only when json.dumps() raises a serialization error, not as a
    pre-processing step for all data.
    """
    if isinstance(obj, str):
        return ensure_valid_utf8(obj)
    if isinstance(obj, dict):
        return {sanitize_for_json(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        sanitized = [sanitize_for_json(item) for item in obj]
        return type(obj)(sanitized)
    return obj


def dumps_utf8(obj: object) -> str:
    """
    Serialize obj to a UTF-8 JSON string.

    Uses ensure_ascii=False so that valid Unicode (em-dashes, emoji, etc.)
    is preserved as actual Unicode characters rather than escaped \\uXXXX sequences.

    Falls back to sanitize_for_json() only if the first attempt raises, which
    only happens for structurally corrupt data (lone surrogates).

    Never silently truncates or replaces valid Unicode.
    """
    try:
        return json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        logger.warning(
            "[text] dumps_utf8 first pass failed (%s: %s) — repairing surrogates",
            type(exc).__name__,
            exc,
        )
        repaired = sanitize_for_json(obj)
        return json.dumps(repaired, ensure_ascii=False)


def validate_utf8_payload(payload: object, context: str = "") -> None:
    """
    Validate that a payload can be serialized to UTF-8 JSON without errors.

    Raises ValueError with diagnostic context if validation fails.
    Does NOT modify the payload.

    Use this before dispatching a task to provide early, precise error messages.
    """
    try:
        json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        size = len(str(payload))
        raise ValueError(
            f"[text] Payload serialization validation failed"
            f"{f' (context: {context})' if context else ''}: "
            f"{type(exc).__name__}: {exc} "
            f"[payload_size={size}]"
        ) from exc


# ---------------------------------------------------------------------------
# Legacy aliases — kept for backward compatibility with existing callers
# ---------------------------------------------------------------------------

def normalize_text(text: str) -> str:
    """Alias for ensure_valid_utf8(). Prefer ensure_valid_utf8() in new code."""
    return ensure_valid_utf8(text)


def sanitize_payload(payload: object) -> object:
    """Alias for sanitize_for_json(). Prefer sanitize_for_json() in new code."""
    return sanitize_for_json(payload)
