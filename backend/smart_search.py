"""RecallTech smart question understanding (local, no external AI).

Makes the assistant tolerant of the way people actually type and speak:
  * spelling mistakes      "samsng s24", "iphon 15 pro", "proffit last mnth"
  * extra / missing spaces "i phone 15", "s 24", "iphone15pro", "256 gb"
  * plurals / apostrophes  "s24s", "iphones", "where's my ..."

Everything runs locally on the RecallTech server using only the Python
standard library, so Real Business data never leaves the machine.
"""

import re
from difflib import SequenceMatcher, get_close_matches


# Words the assistant itself understands (intent words). Typos of these are
# corrected so the existing question handlers recognise them.
DOMAIN_WORDS = {
    # question words
    "where", "what", "which", "when", "who", "how", "many", "much", "have",
    "any", "still", "available", "left", "today", "yesterday",
    # stock and storage
    "stock", "inventory", "stored", "location", "shelf", "storage", "box",
    "drawer", "cupboard", "warehouse", "invested", "worth", "value", "valued",
    # sales and customers
    "sell", "sold", "sale", "sales", "bought", "buyer", "customer",
    "customers", "shopkeeper", "shopkeepers", "facebook", "direct", "price",
    "paid", "revenue", "profit", "earnings", "money", "made", "month",
    "last", "previous", "this", "week", "year", "growth", "compare",
    "invoice", "invoices", "receipt", "deal", "check", "should", "buy",
    "condition", "most", "best", "top", "products", "devices", "phones",
    "tablets", "laptops", "device", "phone", "tablet", "laptop",
    "purchased", "purchase", "spent",
    # rankings and date ranges (V10)
    "least", "most", "lowest", "highest", "worst", "margin", "margins",
    "profitable", "since", "between", "before", "after", "until", "quarter",
    "days", "weeks", "months", "selling", "seller", "popular",
    "january", "february", "march", "april", "june", "july", "august",
    "september", "october", "november", "december",
    # conditions
    "new", "good", "fair", "poor", "like",
    # brands frequently spoken even before they are in stock
    "apple", "iphone", "ipad", "macbook", "samsung", "galaxy", "google",
    "pixel", "oneplus", "xiaomi", "huawei", "motorola", "nokia", "sony",
    "oppo", "honor", "lenovo", "dell", "airpods", "watch", "ultra", "pro",
    "max", "plus", "mini", "fold", "flip", "black", "white", "blue", "green",
    "silver", "gold", "purple", "pink", "red", "grey", "gray", "titanium",
}

# Ordinary English words that must never be "corrected" into something else.
COMMON_WORDS = set("""
a an the i me my we our you your he she it they them is are was were be been
do does did done can could would will shall may might must please tell show
give get got find look see know there here that these those then than and or
but if so not no yes yeah ok okay just only also very really about for from
with without into onto of on in at to by up down out over under again some
all one two three four five six seven eight nine ten hey hi hello thanks
thank him her his hers its their ask asked call calling someone person
need want wants wanted sure right now still number numbers
""".split())

# Frequent short-hand / texting spellings that fuzzy matching cannot fix.
SHORTHAND = {
    "hw": "how", "wat": "what", "wht": "what", "wot": "what", "whr": "where",
    "wer": "where", "were's": "where", "u": "you", "ur": "your", "r": "are",
    "pls": "please", "plz": "please", "mnth": "month", "mth": "month",
    "yr": "year", "stok": "stock", "stck": "stock", "invc": "invoice",
    "fb": "facebook", "cust": "customer", "qty": "how many", "tot": "total",
    "sel": "sell", "sld": "sold", "byr": "buyer", "phn": "phone",
    "iphne": "iphone", "ifone": "iphone", "samsun": "samsung",
    "hav": "have", "hve": "have", "mch": "much", "muc": "much",
    "hw many": "how many", "wen": "when", "sel": "sell", "prof": "profit",
    "rev": "revenue", "lst": "last", "thx": "thanks", "cn": "can",
}

CONTRACTIONS = {
    "where's": "where is", "wheres": "where is", "what's": "what is",
    "whats": "what is", "who's": "who is", "whos": "who is",
    "how's": "how is", "hows": "how is", "there's": "there is",
    "it's": "it is", "don't": "do not", "dont": "do not",
    "didn't": "did not", "didnt": "did not", "haven't": "have not",
    "havent": "have not", "i've": "i have", "ive": "i have",
    "we've": "we have", "isn't": "is not", "isnt": "is not",
}

# Words that name a product. When someone asks for an invoice, these must
# match the sale; other unknown words ("provide", "kindly") are just filler.
PRODUCT_WORDS = {
    "apple", "iphone", "ipad", "macbook", "samsung", "galaxy", "google",
    "pixel", "oneplus", "xiaomi", "redmi", "huawei", "motorola", "nokia",
    "sony", "oppo", "vivo", "honor", "realme", "lenovo", "dell", "hp", "asus",
    "acer", "airpods", "watch", "ultra", "pro", "max", "plus", "mini", "fold",
    "flip", "air", "black", "white", "blue", "green", "silver", "gold",
    "purple", "pink", "red", "grey", "gray", "titanium", "yellow", "orange",
}


def search_terms(words, known_words):
    """Split typed words into (search_terms, ignored_filler).

    A word is a real search term if it appears in the records (a device or a
    customer), names a product, or contains a number ("16", "s24", "128gb").
    Anything else ("provide", "kindly", "bro") is ignored instead of making
    the search fail.
    """
    kept, ignored = [], []
    for word in words:
        if (word in known_words or word in PRODUCT_WORDS
                or any(ch.isdigit() for ch in word)):
            kept.append(word)
        else:
            ignored.append(word)
    return kept, ignored


def _destretch(word: str, vocab: set[str]) -> str:
    """'youu' -> 'you', 'plss' -> 'pls', 'iphonee' -> 'iphone', 'sooo' -> 'so'."""
    known = vocab | COMMON_WORDS | set(SHORTHAND)
    if word in known or not re.search(r"(.)\1", word):
        return word
    two = re.sub(r"(.)\1{2,}", r"\1\1", word)
    if two in known:
        return two
    one = re.sub(r"(.)\1+", r"\1", word)
    if one in known:
        return one
    # One extra letter at the end: "iphonee", "invoicee".
    if word[-1] == word[-2] and word[:-1] in known:
        return word[:-1]
    return two


DEVICE_FIELDS = ("brand", "model", "colour", "storage_capacity", "category", "device_condition")

_WORD = re.compile(r"[a-z0-9]+")


def _plain(value) -> str:
    text = str(value or "").lower().replace("’", "'")
    text = re.sub(r"(\d+)\s*(gb|tb)\b", r"\1\2", text)
    return " ".join(_WORD.findall(text))


def device_tokens(device: dict) -> list[str]:
    """Searchable words for one device, e.g. ['samsung','galaxy','s24','256gb']."""
    return _plain(" ".join(str(device.get(f) or "") for f in DEVICE_FIELDS)).split()


def build_vocabulary(devices: list[dict], extra: list[str] | None = None) -> set[str]:
    vocab = set(DOMAIN_WORDS)
    for device in devices:
        vocab.update(device_tokens(device))
        if device.get("storage_name"):
            vocab.update(_plain(device["storage_name"]).split())
    for value in extra or []:
        vocab.update(_plain(value).split())
    return {w for w in vocab if w}


def _closest(word: str, vocab: set[str]) -> str | None:
    """Closest known word for a likely typo, or None if nothing is close enough."""
    if word in vocab or word in COMMON_WORDS or word.isdigit():
        return None
    if len(word) < 4:
        return None
    # Model codes like "s23" must not be bent into "s24". Only correct words
    # that are mostly letters.
    if sum(ch.isdigit() for ch in word) > 0 and not word.isalpha():
        letters = re.sub(r"\d", "", word)
        if len(letters) < 4:
            return None
    cutoff = 0.8 if len(word) <= 5 else 0.75
    candidates = [v for v in vocab if abs(len(v) - len(word)) <= 3 and not v.isdigit()]
    match = get_close_matches(word, candidates, n=1, cutoff=cutoff)
    if match:
        return match[0]
    # Swapped / doubled letters ("smasung", "sammsung"): compare sorted letters.
    for candidate in candidates:
        if len(candidate) >= 5 and sorted(candidate) == sorted(word):
            return candidate
    return None


def tidy_question(question: str, vocab: set[str]) -> str:
    """Return the question with spelling and spacing repaired.

    Prices (e.g. "£300"), numbers and punctuation needed by other handlers are
    kept. Only word tokens are joined, split or corrected.
    """
    text = str(question or "").replace("’", "'").strip()
    text = re.sub(r"(\d+)\s+(gb|tb)\b", r"\1\2", text, flags=re.I)

    chunks = text.split()
    words: list[str] = []
    for chunk in chunks:
        lower = chunk.lower()
        core = lower.strip("?!.,;:\"()")
        if core in CONTRACTIONS:
            words.extend(CONTRACTIONS[core].split())
            continue
        if core.endswith("'s"):
            core = core[:-2]
        # Keep prices, decimals and anything with symbols exactly as typed.
        if not re.fullmatch(r"[a-z0-9']+", core) or not core:
            words.append(chunk)
            continue
        core = core.replace("'", "")
        core = _destretch(core, vocab)
        words.append(SHORTHAND.get(core, core))

    # Expand shorthand that produced two words ("qty" -> "how many").
    words = " ".join(words).split()

    def is_word(token: str) -> bool:
        return bool(re.fullmatch(r"[a-z0-9]+", token))

    # 1) Join pieces that were split by a space: "i phone" -> "iphone",
    #    "s 24" -> "s24", "mac book" -> "macbook", "one plus" -> "oneplus".
    joined: list[str] = []
    i = 0
    while i < len(words):
        if i + 1 < len(words) and is_word(words[i]) and is_word(words[i + 1]):
            first, second = words[i], words[i + 1]
            pair = first + second
            if pair in vocab:
                joined.append(pair)
                i += 2
                continue
            # A misspelt split word ("i phon" -> "iphone"): only when one half
            # is a fragment, so normal word pairs are never glued together.
            fragment = len(first) <= 2 or len(second) <= 2 or second.isdigit()
            known_half = (first in vocab or second in vocab
                          or (first in COMMON_WORDS and first != "i")
                          or second in COMMON_WORDS)
            if fragment and not known_half and len(pair) >= 5:
                fixed = _closest(pair, vocab)
                # Only join when the pair is a better fit than either half,
                # and "s 23" stays a model code, never a plain word.
                if fixed and (not second.isdigit() or not fixed.isalpha()):
                    pair_fit = SequenceMatcher(None, pair, fixed).ratio()
                    half_fit = max(SequenceMatcher(None, first, fixed).ratio(),
                                   SequenceMatcher(None, second, fixed).ratio())
                    if pair_fit <= half_fit:
                        fixed = None
                if fixed and (not second.isdigit() or not fixed.isalpha()):
                    joined.append(fixed)
                    i += 2
                    continue
        joined.append(words[i])
        i += 1

    # 2) Split words that were run together: "iphone15" -> "iphone 15",
    #    "iphone15pro" -> "iphone 15 pro", "samsungs24" -> "samsung s24".
    split: list[str] = []
    for token in joined:
        if not is_word(token) or token in vocab or token.isdigit():
            split.append(token)
            continue
        pieces = _split_run_together(token, vocab)
        split.extend(pieces if pieces else [token])

    # 3) Fix spelling mistakes word by word, and plurals of model codes.
    result: list[str] = []
    for token in split:
        if not is_word(token):
            result.append(token)
            continue
        if token not in vocab and token.endswith("s") and token[:-1] in vocab \
                and token not in COMMON_WORDS:
            result.append(token[:-1] if not token[:-1].isalpha() else token)
            continue
        fixed = _closest(token, vocab)
        result.append(fixed or token)

    return " ".join(result)


def _split_run_together(token: str, vocab: set[str]) -> list[str] | None:
    """Split a token into known words, preferring the fewest pieces."""
    best: list[str] | None = None

    def known(piece: str) -> bool:
        return piece in vocab or piece.isdigit() or bool(re.fullmatch(r"\d+(gb|tb)", piece))

    def walk(rest: str, acc: list[str]):
        nonlocal best
        if best is not None and len(acc) >= len(best):
            return
        if not rest:
            best = list(acc)
            return
        for end in range(len(rest), 0, -1):
            piece = rest[:end]
            if known(piece) and (len(piece) > 1 or piece.isdigit()):
                walk(rest[end:], acc + [piece])

    walk(token, [])
    if best and len(best) > 1:
        return best
    # Fall back to a letter/number boundary: "iphon15" -> "iphon 15".
    parts = re.findall(r"[a-z]+|\d+[a-z]*", token)
    if len(parts) > 1 and any(p in vocab or _closest(p, vocab) for p in parts if p.isalpha()):
        return [(_closest(p, vocab) or p) if p.isalpha() else p for p in parts]
    return None


def _word_matches(word: str, tokens: list[str]) -> bool:
    if word in tokens:
        return True
    singular = word[:-1] if word.endswith("s") and len(word) > 2 else None
    if singular and singular in tokens:
        return True
    # "256" should match "256gb".
    if word.isdigit() and any(t == word + "gb" or t == word + "tb" for t in tokens):
        return True
    return False


def find_devices(search_words: list[str], devices: list[dict]) -> tuple[list[dict], bool]:
    """Return (matches, approximate).

    First tries an exact match on every searched word. If nothing matches,
    returns the closest devices (most words matched, then most similar) and
    approximate=True so the answer can say "closest match".
    """
    if not search_words:
        return list(devices), False

    exact = [d for d in devices if all(_word_matches(w, device_tokens(d)) for w in search_words)]
    if exact:
        return exact, False

    scored = []
    for device in devices:
        tokens = device_tokens(device)
        hits = sum(_word_matches(w, tokens) for w in search_words)
        if not hits:
            continue
        similarity = SequenceMatcher(
            None, " ".join(search_words), " ".join(tokens)
        ).ratio()
        scored.append((hits, similarity, device))

    if not scored:
        return [], True

    # Require most of the important words to match, e.g. brand AND model.
    needed = max(1, len(search_words) - 1) if len(search_words) > 1 else 1
    best_hits = max(s[0] for s in scored)
    if best_hits < needed:
        return [], True
    scored = [s for s in scored if s[0] == best_hits]
    scored.sort(key=lambda s: s[1], reverse=True)
    return [s[2] for s in scored], True
