"""Conservative device name matching for RecallTech's existing read-only lookup.

No AI calls, database writes or changes to record_type / API routing.
Device model numbers must match exactly; fuzzy matching applies only to letters.
"""
import re
from difflib import SequenceMatcher


def _tokens(value):
    text = str(value or "").casefold()
    text = re.sub(r"(\d+)\s+(gb|tb)\b", r"\1\2", text)
    return re.findall(r"[a-z0-9]+", text)


def _alphanum(value):
    return "".join(_tokens(value))


def _model_codes(tokens):
    return [t for t in tokens if any(c.isdigit() for c in t)]


def _letter_match(q, candidate):
    if q == candidate:
        return True
    if len(q) >= 5 and len(candidate) >= 5 and q.isalpha() and candidate.isalpha():
        return SequenceMatcher(None, q, candidate).ratio() >= 0.84
    return False


def device_matches_search(device, search_words):
    """Return True for a device matching user words; reject wrong numeric models.

    First compare full joined product names so 'SamsungS24' and 'iphone16pro'
    work; next compare individual tokens, allowing modest alphabetic typos.
    For Samsung S-series models, optional marketing name 'Galaxy' is ignored.
    """
    words = _tokens(" ".join(search_words))
    if not words:
        return True

    brand = _tokens(device.get("brand"))
    model = _tokens(device.get("model"))
    extras = _tokens(" ".join(str(device.get(k) or "") for k in
                              ("device_id", "colour", "storage_capacity")))
    # Galaxy is optional ONLY for Samsung S-series models.
    samsung_s = (brand and brand[0] == "samsung" and
                 any(re.fullmatch(r"s\d+(?:[a-z]+)?", m) for m in model))
    if samsung_s:
        words = [w for w in words if w != "galaxy"]
        model = [m for m in model if m != "galaxy"]
    if not words:
        return False

    canonical = brand + model
    joined = "".join(words)
    # Whole joined sequence of product terms: missing brand is fine.
    # Avoid loose substring matches for numeric model names.
    if joined and len(joined) >= 4:
        candidates = ["".join(canonical), "".join(model)]
        if joined in candidates:
            return True

    # Permit joined brand+model on either side, but never silently
    # substitute one numeric model identifier for another.
    query_codes = _model_codes(words)
    stored_codes = _model_codes(canonical + extras)
    for code in query_codes:
        if code in stored_codes:
            continue
        # Some users write '16pro' for model tokens '16' 'pro'.
        if code in ("".join(canonical), "".join(model)):
            continue
        return False

    available = canonical + extras
    for word in words:
        if word in available:
            continue
        if any(c.isdigit() for c in word):
            # Numeric or mixed-alphanumeric word must match exactly or
            # be a contiguous complete joined model/brand expression.
            if word in ("".join(canonical), "".join(model)):
                continue
            return False
        if not any(_letter_match(word, v) for v in available):
            return False
    return True
