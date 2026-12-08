"""RecallTech V9: device follow-up questions (read-only, local).

Lets a conversation continue about the same device:

    "Do we have the Samsung S24?"   -> (answer)
    "Who bought it?"                -> "who bought samsung s24"
    "Where is it?"                  -> "where is samsung s24"
    "How much is it?"               -> "how much is samsung s24"
    "What about the S23?"           -> "do we have the s23"
    "And the iPhone 13?"            -> "do we have the iphone 13"

Only the previous *question* text is used - never database records. A
question that already names a device is always answered as written.
"""

import re

from smart_search import PRODUCT_WORDS

# Words that refer back to the device in the previous question.
_PRONOUN = re.compile(
    r"\b(?:that one|this one|the same one|same one|that phone|this phone|"
    r"the phone|that device|this device|the device|that tablet|that laptop|"
    r"its|it|them|those|they|"
    # bare "that"/"this", but not "this month", "that week", "that is great"
    r"(?:that|this)(?!\s+(?:week|month|year|morning|afternoon|evening|time|"
    r"is|was|was|are|will|would|sounds|works|helps|makes|one)\b))\b"
)

# Small talk is never a follow-up ("thanks, that's it").
_SMALL_TALK = re.compile(
    r"^(?:thanks|thank you|thx|ok|okay|great|cool|nice|perfect|good|fine|bye|"
    r"no worries|got it|alright)\b"
)

# "what about the s23", "how about iphone 13", "and the s23", "and s23"
_SWITCH = re.compile(
    r"^(?:and\s+)?(?:(?:what|how)\s+about\s+)?(?:the\s+|a\s+|an\s+)?(.+?)\s*[?.!]*$"
)
_SWITCH_START = re.compile(r"^(?:and\b|what about\b|how about\b)")

# Words that are never part of a device name.
_NOT_DEVICE = {
    "today", "yesterday", "week", "month", "year", "last", "this", "next",
    "time", "all",
}


def device_words_from(devices):
    """Words that make up device names in the selected mode's records."""
    words = set()
    for device in devices:
        for field in ("brand", "model", "colour", "storage_capacity"):
            text = str(device.get(field) or "").lower()
            text = re.sub(r"(\d+)\s*(gb|tb)\b", r"\1\2", text)
            words.update(re.findall(r"[a-z0-9]+", text))
    # A plain number ("15") is never a device word by itself - it only counts
    # straight after a device word ("iphone 15"), so dates like
    # "between 1 and 15 November" are not mistaken for an iPhone 15.
    return {w for w in words if not w.isdigit()} - _NOT_DEVICE


def _tokens(text):
    return re.findall(r"[a-z0-9]+", str(text or "").lower())


def _is_device_word(token, device_words):
    if token in _NOT_DEVICE:
        return False
    return (
        token in device_words
        or token in PRODUCT_WORDS
        or bool(re.fullmatch(r"\d+(?:gb|tb)", token))
        # model codes such as s24, a15, 13t
        or bool(re.fullmatch(r"[a-z]{1,3}\d{1,4}[a-z]{0,3}", token))
    )


def device_phrase(text, device_words):
    """Return (phrase, first_index, indexes) of the device named in text.

    "who bought the samsung s24 yesterday" -> ("samsung s24", 3, [3, 4]).
    Plain numbers only count right after a device word ("iphone 15") or
    after "device"/"id" ("device 9").
    """
    tokens = _tokens(text)
    picked = []
    for i, token in enumerate(tokens):
        previous = tokens[i - 1] if i else ""
        if _is_device_word(token, device_words):
            picked.append(i)
        elif token.isdigit() and (
            (picked and picked[-1] == i - 1) or previous in {"device", "id"}
        ):
            if previous in {"device", "id"} and (i - 1) not in picked:
                picked.append(i - 1)
            picked.append(i)
    if not picked:
        return "", -1, []
    return " ".join(tokens[i] for i in picked), picked[0], picked


def resolve_device_followup(question, previous_question, device_words):
    """Rewrite a device follow-up into a full question, or return it unchanged."""
    q = " ".join(str(question or "").strip().split())
    prev = " ".join(str(previous_question or "").strip().split())
    if not q or not prev:
        return q

    prev_phrase, prev_first, prev_indexes = device_phrase(prev, device_words)
    if not prev_phrase:
        # Answer to "Which device do you mean?": previous was "who bought it",
        # now just "Apple iPhone 16 Pro" -> "who bought apple iphone 16 pro".
        if needs_device(prev, device_words):
            phrase, _first, _indexes = device_phrase(q.lower(), device_words)
            bare = [t for t in _tokens(q) if t not in {"the", "a", "an", "my", "its", "it", "is"}]
            if phrase and all(_is_device_word(t, device_words) or t.isdigit() for t in bare):
                return _PRONOUN.sub(phrase, prev.lower(), count=1)
        return q

    q_lower = q.lower()
    q_phrase, _first, q_indexes = device_phrase(q_lower, device_words)

    # 1) "What about the S23?" / "And the iPhone 13?" -> same question, new device.
    if _SWITCH_START.search(q_lower) and q_phrase:
        match = _SWITCH.match(q_lower)
        rest = _tokens(match.group(1)) if match else []
        # Only a bare device name may follow; "and who bought the s23" is a
        # full question and is answered as written.
        if rest and all(
            _is_device_word(t, device_words) or t.isdigit() for t in rest
        ):
            prev_tokens = _tokens(prev)
            rebuilt = (
                prev_tokens[:prev_first]
                + q_phrase.split()
                + [t for i, t in enumerate(prev_tokens)
                   if i > prev_first and i not in prev_indexes]
            )
            return " ".join(rebuilt)
        return q

    # 2) "Who bought it?" / "Where is that one?" -> fill in the device.
    if q_phrase:
        return q  # already names a device
    if _SMALL_TALK.search(q_lower) or not _PRONOUN.search(q_lower):
        return q
    return _PRONOUN.sub(prev_phrase, q_lower, count=1)


_NEEDS_DEVICE = re.compile(
    r"\b(?:who|where|how much|price|sold|sell|bought|buyer|available|stock|"
    r"located|kept|paid|cost)\b"
)


def needs_device(question, device_words):
    """True for "who bought it?" when we don't know what "it" is."""
    q = str(question or "").lower()
    if _SMALL_TALK.search(q) or not _PRONOUN.search(q):
        return False
    phrase, _first, _indexes = device_phrase(q, device_words)
    return not phrase and bool(_NEEDS_DEVICE.search(q))


def is_small_talk(question, device_words):
    """"thanks, that's great" / "ok" - with no device or money question in it."""
    q = str(question or "").lower()
    if not _SMALL_TALK.search(q):
        return False
    phrase, _first, _indexes = device_phrase(q, device_words)
    return not phrase and not re.search(
        r"\b(?:revenue|profit|sales|sold|stock|invoice|how many|how much|who|where)\b", q)


_SOLD_FOR = re.compile(
    r"\bhow much (?:did|have|do) (?:i|we) (?:sell|sold|get for) (.+?)(?: for)?\s*[?.!]*$"
)


def route_device_sale_price(question, device_words):
    """"how much did I sell the s23 for" is about ONE device, not period totals.

    Rewrites it to "what price was s23 sold for" so the device handler answers.
    Questions without a device ("how much did I sell this month") are unchanged.
    """
    q = str(question or "").lower().strip()
    match = _SOLD_FOR.search(q)
    if not match:
        return question
    phrase, _first, _indexes = device_phrase(match.group(1), device_words)
    if not phrase:
        return question
    return f"what price was {phrase} sold for"


_STOCK_LIST = re.compile(
    r"\b(?:any ?other|anything else|what else|other (?:devices?|phones?|tablets?|laptops?|models?)|"
    r"what (?:do |else do )?(?:we|you|i) (?:have|got)|what(?: is|s)? (?:in stock|available|left)|"
    r"(?:list|show)(?: me)?(?: all| the| my)? (?:stock|devices|phones|tablets|laptops|inventory)|"
    r"what (?:devices|phones|tablets|laptops|models))\b"
)


def stock_list_request(question, previous_question, device_words):
    """"any other device in stock?" / "what else do we have?" / "what phones do you have?"

    Returns None, or {"category": ..., "exclude": phrase} describing what to list.
    """
    q = str(question or "").lower()
    if re.search(r"\bhow (?:many|much)\b", q) or not _STOCK_LIST.search(q):
        return None
    phrase, _first, _indexes = device_phrase(q, device_words)
    category = None
    for word, value in (("phone", "phone"), ("tablet", "tablet"), ("laptop", "laptop")):
        if re.search(rf"\b{word}s?\b", q):
            category = value
    exclude = ""
    if re.search(r"\b(?:other|else)\b", q):
        exclude, _f, _i = device_phrase(str(previous_question or "").lower(), device_words)
    return {"category": category, "brand_or_model": phrase, "exclude": exclude}
