"""RecallTech Assistant Brain - one module that understands a question.

How it works
------------
1. Clean the words: lower case, fix spelling against RecallTech words and
   the selected mode's own devices and customers ("samsng gallaxy s 24" ->
   samsung galaxy s24, "invocie" -> invoice, "loaction" -> location).
2. Find WHAT the question is about: a device (model, colour, storage,
   device number, IMEI or serial), a customer or shop, or a sale number.
   "it", "its", "that one", "him", "his" mean the device or customer from
   the previous question.
3. Find WHAT is being asked: buyer, sold date, sold price, price paid,
   asking price, profit, location, in stock?, details, invoice, a
   customer's purchases, a list of sales, oldest stock, help, ...
4. Answer from the records of the selected mode (Demo or Real) only.

Anything it is not sure about returns None, so the older handlers
(money totals, rankings, stock value, deal check, ...) still answer it.

Safety
------
* Read-only, except one action: issuing a Real invoice. That always asks
  first ("Reply yes and I'll issue it") and only runs after the next
  message is "yes". It uses the existing Issue Invoice code, so all its
  checks (completed sale, seller details, billing address, totals) apply.
* Never issues anything from Siri/voice.
* Real and Demo records are never mixed.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")

# ----------------------------------------------------------------------------
# Records
# ----------------------------------------------------------------------------

def _load_records(mode):
    """Devices (with IMEI, serial, location) and sales (with invoice status)."""
    try:
        from psycopg.rows import dict_row
        from db import get_connection
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT d.device_id, d.category, d.brand, d.model, d.colour,
                           d.storage_capacity, d.imei, d.serial_number,
                           d.device_condition, d.status, d.purchase_price,
                           d.asking_price, d.created_at, sl.storage_name
                    FROM devices d
                    LEFT JOIN storage_locations sl ON sl.storage_id = d.storage_id
                    WHERE d.record_type = %s
                    ORDER BY d.device_id
                    """,
                    (mode,),
                )
                devices = cur.fetchall()
                cur.execute(
                    """
                    SELECT s.sale_id, si.device_id, si.sale_price, s.total_amount,
                           s.sale_channel, s.sale_status, s.sold_at,
                           c.customer_name, c.customer_type, c.shop_name,
                           (COALESCE(TRIM(c.billing_address), '') <> '') AS has_address,
                           i.invoice_number, i.invoice_status
                    FROM sale_items si
                    JOIN sales s ON s.sale_id = si.sale_id
                    JOIN devices d ON d.device_id = si.device_id
                    LEFT JOIN customers c ON c.customer_id = s.customer_id
                    LEFT JOIN real_invoices i ON i.sale_id = s.sale_id
                    WHERE s.record_type = %s AND d.record_type = %s
                    ORDER BY s.sold_at DESC NULLS LAST, s.sale_id DESC
                    """,
                    (mode, mode),
                )
                sales = cur.fetchall()
        return {"devices": list(devices), "sales": list(sales)}
    except Exception:
        # Older database layout: fall back to the assistant's normal reader.
        from assistant_api import get_assistant_records
        records = get_assistant_records(record_type=mode)
        return {"devices": list(records.get("devices", [])),
                "sales": list(records.get("sales", []))}


# ----------------------------------------------------------------------------
# Words
# ----------------------------------------------------------------------------

CONTRACTIONS = {
    "whats": "what is", "wheres": "where is", "whos": "who is", "hows": "how is",
    "whens": "when is", "thats": "that is", "isnt": "is not", "dont": "do not",
    "didnt": "did not", "doesnt": "does not", "havent": "have not", "hasnt": "has not",
    "wasnt": "was not", "im": "i am", "ive": "i have", "u": "you", "ur": "your",
    "pls": "please", "plz": "please", "plzz": "please", "wat": "what", "wht": "what",
    "hw": "how", "wer": "where", "whr": "where", "hv": "have", "hav": "have",
    "gimme": "give me", "lemme": "let me", "wanna": "want to", "gonna": "going to",
    "abt": "about", "mob": "mobile", "fone": "phone", "fon": "phone", "dat": "that",
    "dis": "this", "da": "the", "teh": "the", "ya": "yes", "yh": "yes", "yea": "yes",
    "yeh": "yes", "yup": "yes", "yep": "yes", "yess": "yes", "yesss": "yes",
    "invoic": "invoice", "inv": "invoice", "reciept": "receipt", "recipt": "receipt",
    "custmer": "customer", "costumer": "customer", "cust": "customer",
    "loc": "location", "qty": "quantity", "amt": "amount", "prc": "price",
    "iphones": "iphone", "ipads": "ipad", "samsungs": "samsung", "pixels": "pixel",
    "galaxys": "galaxy", "macbooks": "macbook",
}

MODEL_WORDS = {"pro", "max", "plus", "ultra", "mini", "fold", "flip", "lite", "fe", "se", "edge", "neo", "note"}

NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "forty": "40", "fifty": "50",
}

# Words the brain itself understands (used for spelling repair).
KEYWORDS = set("""
invoice invoices receipt receipts bill issue issued create generate raise prepare
download send print give show get need want find tell list display
who whom whose what which where when why how many much
bought buy buyer buyers buying sold sell seller selling sale sales purchase purchased
purchases customer customers client clients shop shopkeeper shopkeepers
location located stored kept keep shelf drawer box storage place
profit profits margin earn earned earning made make loss
price prices priced cost costs paid pay paying asking value worth amount
stock stocks inventory available availability left remaining still have got
details detail info information specs spec condition colour color imei serial
number device devices phone phones tablet tablets laptop laptops item items model
today yesterday week month year last latest recent recently newest oldest
added longest sitting slow unsold history everything summary total
spent spend spending paid owes yes yeah confirm sure please cancel
help about status where
""".split())

FILLER = set("""
hey hi hello siri recalltech please pls can could would will you your i me my mine
we our us the a an any some to of for on in at by with from and or is are was were
be been am do does did done have has had it its that this these those there here
one ones just also so then than now still already ever again tell let know
about thanks thank ok okay kindly mate bro bruv sir uncle quickly fast right
which what who whom how when where whose many much want need give show get find
""".split())

PRONOUN_DEVICE = re.compile(
    r"\b(it|its|it's|that|this|same|that one|this one|the one|the device|the phone|"
    r"the tablet|the item|that device|that phone|this device|this phone|sold device|"
    r"sold phone|the sold one|same one|same device|same phone)\b"
)
PRONOUN_CUSTOMER = re.compile(r"\b(him|his|her|hers|them|their|they|he|she|that customer|this customer|that buyer|the buyer|the customer|same customer|that shop|the shop)\b")
YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|go ahead|do it|please do|yes please|yes do it|issue it|go on|ya|yh)(?: please| now| it)*$")
NO = re.compile(r"^(?:no|nope|cancel|stop|dont|do not|never mind|nevermind|leave it)$")

MONTHS = ("january february march april may june july august september october "
          "november december jan feb mar apr jun jul aug sep sept oct nov dec").split()

# Questions that clearly belong to other handlers.
DEAL = re.compile(r"\bdeal[ -]?check\b|\bshould i buy\b|\bworth buying\b|\bgood deal\b|"
                  r"\bwhat should i pay\b|\bhow much should i (?:pay|offer|buy)\b|\bmaximum (?:buy|purchase) price\b|"
                  r"\bis (?:it|this) (?:a )?(?:good|fair) (?:price|deal)\b|\bfake\b|\bauthentic\b|\bgenuine\b")
RANKING = re.compile(r"\b(top|best|worst|most|least|highest|lowest|biggest|popular|rank|ranking)\b")
MONEY_TOTAL = re.compile(r"\b(revenue|turnover|income|earnings|takings|profit|profits|margin|"
                         r"how much (?:did|have|has) (?:i|we) (?:make|made|earn|earned|sell|sold|take|taken)|"
                         r"money|worth|value|total|made|earn|earned)\b")


def _lev(a, b, limit=2):
    """Edit distance with adjacent swaps, stops early past `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


try:
    from smart_search import COMMON_WORDS as _SS_COMMON, DOMAIN_WORDS as _SS_DOMAIN
except Exception:
    _SS_COMMON, _SS_DOMAIN = set(), set()

PROTECTED = set(_SS_COMMON) | set(_SS_DOMAIN) | set("""
should would could shall might must shop shops show shown told sell soldier
good great best worst fine nice new old used broken cheap dear deal deals worth
buy buys pay pays day days time times then them they there their these those
other another every each both either none nothing something anything everything
person people name names phone number numbers money cash card bank week month year
morning evening night tomorrow ago long longer longest short first second third
next back again also only even very really just maybe please thanks hello bye
mine yours ours theirs whose whom were wear ware here hear near note notes
""".split())


def _closest(word, vocab):
    """Closest vocabulary word for a likely typo, or None."""
    if len(word) < 4 or word.isdigit() or word in vocab or word in PROTECTED:
        return None
    limit = 1 if len(word) <= 6 else 2
    best, best_d = None, limit + 1
    digits = re.sub(r"\D", "", word)
    for v in sorted(vocab):
        if v[0] != word[0] and not (len(word) > 5 and v[1:2] == word[1:2]):
            continue
        if re.sub(r"\D", "", v) != digits:
            continue   # never change a model number: iphone14 is not iphone15
        d = _lev(word, v, limit)
        if d < best_d or (d == best_d and best is not None and len(v) > len(best)):
            best, best_d = v, d
    return best if best_d <= limit else None


def _plain(value):
    text = str(value or "").lower().replace("’", "'")
    text = re.sub(r"(\d+)\s*(gb|tb)\b", r"\1\2", text)
    return re.sub(r"[^a-z0-9£.]+", " ", text).replace(".", " ").strip()


def _words(text):
    return re.findall(r"[a-z0-9]+", _plain(text))


def _money(value):
    try:
        return Decimal(str(value)) if value is not None and str(value) != "" else None
    except Exception:
        return None


def _gbp(value):
    value = _money(value) or Decimal("0")
    return f"£{value:,.2f}"


def _day(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(LONDON)
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _date_text(value):
    day = _day(value)
    return f"{day.day} {day.strftime('%B %Y')}" if day else "an unrecorded date"


def _today():
    return datetime.now(LONDON).date()


# ----------------------------------------------------------------------------
# Device and customer vocabulary
# ----------------------------------------------------------------------------

def _device_name(d, full=False):
    name = " ".join(str(v) for v in (d.get("brand"), d.get("model")) if v) or f"Device {d.get('device_id')}"
    if full:
        extra = ", ".join(str(v) for v in (d.get("storage_capacity"), d.get("colour")) if v)
        if extra:
            name += f", {extra}"
    return name


def _device_tokens(d):
    """All words a device can be called by: brand, model, storage, colour,
    category, plus joined forms (iphone14, s24, galaxys24, 256)."""
    brand = _words(d.get("brand"))
    model = _words(d.get("model"))
    tokens = set(brand) | set(model) | set(_words(d.get("colour"))) | set(_words(d.get("category")))
    storage = _words(d.get("storage_capacity"))
    tokens |= set(storage)
    for s in storage:
        m = re.match(r"(\d+)(gb|tb)$", s)
        if m:
            tokens.add(m.group(1))
    for i in range(len(model) - 1):
        tokens.add(model[i] + model[i + 1])
        if i + 2 < len(model):
            tokens.add(model[i] + model[i + 1] + model[i + 2])
    if model:
        tokens.add("".join(model))
    if brand and model:
        tokens.add(brand[0] + model[0])
    # Everyday names: iPhone -> apple, Galaxy -> samsung, Pixel -> google
    return tokens


def _model_words(d):
    return set(_words(d.get("model"))) | {"".join(_words(d.get("model")))}


def _customer_label(sale):
    shop = str(sale.get("shop_name") or "").strip()
    name = str(sale.get("customer_name") or "").strip()
    return shop or name or "an unrecorded buyer"


def _customer_tokens(sale):
    return set(_words(sale.get("customer_name"))) | set(_words(sale.get("shop_name")))


# ----------------------------------------------------------------------------
# Understanding
# ----------------------------------------------------------------------------

class Understanding:
    def __init__(self):
        self.text = ""
        self.devices = None          # list of matching devices or None
        self.device_terms = []       # the words that named the device
        self.device_missing = []     # device-ish words that matched nothing
        self.customer = None         # display label
        self.customer_sales = None
        self.sale_id = None
        self.intent = None
        self.pronoun_device = False
        self.pronoun_customer = False
        self.category = None
        self.mentions_device_number = False


class Brain:
    def __init__(self, mode, records):
        self.mode = mode
        self.devices = records["devices"]
        self.sales = [s for s in records["sales"] if (s.get("sale_status") or "completed") == "completed"]
        self.by_id = {d["device_id"]: d for d in self.devices}
        self.device_vocab = set()
        self.dev_tokens = {}
        for d in self.devices:
            t = _device_tokens(d)
            self.dev_tokens[d["device_id"]] = t
            self.device_vocab |= t
        self.customer_vocab = set()
        for s in self.sales:
            self.customer_vocab |= _customer_tokens(s)
        self.brands = {w for d in self.devices for w in _words(d.get("brand"))}
        self.colours = {w for d in self.devices for w in _words(d.get("colour"))}

    # ---- cleaning -----------------------------------------------------
    def clean(self, question):
        q = _plain(question)
        q = re.sub(r"£\s*\d[\d,]*(?:\s\d\d)?", " ", q)  # money amounts are not models
        q = re.sub(r"\b(today|yesterday|week|month|year)s\b", r"\1", q)  # "todays profit"
        words = []
        raw_words = q.split()
        for i, w in enumerate(raw_words):
            w = CONTRACTIONS.get(w, w)
            # "iphone fourteen" -> "iphone 14" (only right after a device word)
            if w in NUMBER_WORDS and i > 0 and raw_words[i - 1] in self.device_vocab and w != "one":
                w = NUMBER_WORDS[w]
            words.extend(w.split())
        out = []
        alpha_vocab = {v for v in self.device_vocab if not v.isdigit()}
        for w in words:
            if w in KEYWORDS or w in FILLER or w in self.device_vocab or w in self.customer_vocab or w.isdigit():
                out.append(w)
                continue
            # stretched words: "pleaseee", "yesss"
            squeezed = re.sub(r"(.)\1{2,}", r"\1", w)
            if squeezed != w and (squeezed in KEYWORDS or squeezed in FILLER):
                out.append(squeezed)
                continue
            fix = (_closest(w, alpha_vocab) or _closest(w, KEYWORDS)
                   or _closest(w, self.customer_vocab))
            out.append(fix or w)
        text = " ".join(out)
        # join split model names: "s 24" -> "s24", "a 54" -> "a54", "iphone 14" stays
        def join(m):
            joined = m.group(1) + m.group(2)
            return joined if joined in self.device_vocab else m.group(0)
        text = re.sub(r"\b([a-z]{1,2}) (\d{1,3})\b", join, text)
        # "iphone14" written together -> handled by joined tokens; "256 gb" done in _plain
        return text

    # ---- entities -----------------------------------------------------
    def _strip_dates(self, q):
        q = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:%s)\b" % "|".join(MONTHS), " ", q)
        q = re.sub(r"\b(?:%s)\s+\d{1,2}(?:st|nd|rd|th)?\b" % "|".join(MONTHS), " ", q)
        q = re.sub(r"\b(?:last|past|previous|next)\s+\d+\s+\w+", " ", q)
        q = re.sub(r"\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b", " ", q)
        q = re.sub(r"\b\d+\s*(?:pounds?|quid|gbp|percent|%|days?|weeks?|months?|years?)\b", " ", q)
        q = re.sub(r"\b(?:last|latest|recent)\s+\d{1,2}\b", " ", q)
        return q

    def find_devices(self, q, u):
        # device number / id
        m = re.search(r"\b(?:device|id|item|stock)\s*(?:no|number|id)?\s*#?\s*(\d{1,7})\b|#\s*(\d{1,7})\b", q)
        if m and not re.search(r"\b(?:sale|transaction|order)\s*(?:no|number|id)?\s*#?\s*" + (m.group(1) or m.group(2)) + r"\b", q):
            num = int(m.group(1) or m.group(2))
            u.mentions_device_number = True
            if num in self.by_id:
                u.devices = [self.by_id[num]]
                u.device_terms = [f"device {num}"]
            else:
                u.device_missing = [f"device {num}"]
            return
        # IMEI / serial
        for token in re.findall(r"\b[a-z0-9]{6,20}\b", q):
            if token.isdigit() and len(token) >= 6:
                hits = [d for d in self.devices if token in re.sub(r"\D", "", str(d.get("imei") or ""))]
                if hits:
                    u.devices, u.device_terms = hits, [token]
                    return
            if re.search(r"\d", token) and re.search(r"[a-z]", token) and len(token) >= 6:
                hits = [d for d in self.devices if token == _plain(d.get("serial_number")).replace(" ", "")]
                if hits:
                    u.devices, u.device_terms = hits, [token]
                    return

        if re.search(r"\bphones?\b|\bmobiles?\b", q):
            u.category = "phone"
        elif re.search(r"\btablets?\b|\bipads?\b", q):
            u.category = "tablet"
        elif re.search(r"\blaptops?\b|\bmacbooks?\b", q):
            u.category = "laptop"

        body = self._strip_dates(q)
        generic = {"phone", "phones", "tablet", "tablets", "laptop", "laptops", "device", "devices", "mobile"}
        terms = []
        for w in body.split():
            if w in generic or w in self.customer_only_words():
                continue
            if w in FILLER and w not in self.device_vocab:
                continue
            if w in self.device_vocab:
                # numbers only count when they look like a model or storage
                if w.isdigit() and int(w) > 2048:
                    continue
                if w in KEYWORDS and w not in self.brands and not any(w in _words(d.get("model")) for d in self.devices):
                    continue
                terms.append(w)
        # model-looking words that are not in the records: "iphone 17", "s25"
        missing = [w for w in body.split()
                   if w not in self.device_vocab and w not in KEYWORDS and w not in FILLER
                   and w not in self.customer_vocab and w not in generic and w not in MONTHS
                   and re.fullmatch(r"(?:iphone|galaxy|pixel|ipad|[a-z]{1,2}\d{1,3}|\d{1,2}(?:pro|max|plus))", w)]
        toks = body.split()
        for i, w in enumerate(toks):
            # "iphone 17": a number right after a device word that no device has
            if w.isdigit() and len(w) <= 2 and i > 0 and toks[i - 1] in self.device_vocab \
                    and not toks[i - 1].isdigit() and toks[i - 1] + w not in self.device_vocab \
                    and w not in self.device_vocab:
                missing.append(toks[i - 1] + " " + w)
        for w in toks:
            if w in MODEL_WORDS and w not in self.device_vocab:
                missing.append(" ".join(t for t in toks if t in self.device_vocab or t in MODEL_WORDS or t == w))
                break
        if missing and terms:
            u.device_missing = list(dict.fromkeys(missing))
            return
        if not terms:
            u.device_missing = missing
            return
        candidates = [d for d in self.devices if not u.category or str(d.get("category") or "").lower() == u.category
                      or (u.category == "tablet" and "ipad" in _words(d.get("model")))]
        def matches(d, need):
            toks = self.dev_tokens[d["device_id"]]
            return all(t in toks for t in need)
        hits = [d for d in candidates if matches(d, terms)]
        if not hits:
            # relax colour/storage words that may be wrong
            core = [t for t in terms if t not in self.colours and not re.fullmatch(r"\d+(gb|tb)?", t)]
            if core and core != terms:
                hits = [d for d in candidates if matches(d, core)]
        if not hits:
            u.device_missing = terms + missing
            return
        # prefer an exact model ("iphone 15" over "iphone 15 pro")
        named = {t for t in terms if t not in self.brands and t not in self.colours
                 and not re.fullmatch(r"\d+(gb|tb)?", t) or t.isdigit() and int(t) < 64}
        named = {t for t in named if not re.fullmatch(r"\d+(gb|tb)", t)}
        exact = [d for d in hits if named and (named == set(_words(d.get("model")))
                 or "".join(_words(d.get("model"))) in named
                 or named - self.brands == set(_words(d.get("model"))))]
        if exact:
            hits = exact
        u.devices, u.device_terms = hits, terms

    def customer_only_words(self):
        if not hasattr(self, "_cust_only"):
            self._cust_only = self.customer_vocab - self.device_vocab - KEYWORDS
        return self._cust_only

    def find_customer(self, q, u):
        words = [w for w in self._strip_dates(q).split()
                 if w in self.customer_vocab and w not in FILLER and w not in KEYWORDS
                 and w not in self.device_vocab and not w.isdigit()]
        if not words:
            # names that are also ordinary words ("test buyer") need two words
            words2 = [w for w in q.split() if w in self.customer_vocab and not w.isdigit() and w not in FILLER]
            if len(words2) < 2:
                return
            words = words2
        groups = {}
        for s in self.sales:
            toks = _customer_tokens(s)
            if all(w in toks for w in words):
                groups.setdefault(_customer_label(s).lower(), []).append(s)
        if not groups:
            # any single strong word
            for s in self.sales:
                if set(words) & _customer_tokens(s):
                    groups.setdefault(_customer_label(s).lower(), []).append(s)
        if len(groups) == 1:
            label = next(iter(groups.values()))[0]
            u.customer = _customer_label(label)
            u.customer_sales = next(iter(groups.values()))
        elif groups:
            u.customer = "?"
            u.customer_sales = [s for v in groups.values() for s in v]

    # ---- intent -------------------------------------------------------
    def intent(self, q):
        # "what about the S24?" only switches the device, it is not "details"
        q = re.sub(r"^(?:ok |okay |and |also )?(?:what|how) about\b", "", q).strip()
        if re.fullmatch(r"(?:and )?when(?: was (?:it|that))?(?: sold)?", q):
            return "sold_when"
        if YES.match(q):
            return "yes"
        if NO.match(q):
            return "no"
        if re.fullmatch(r"(?:(?:yo|hey|hi|hello|oi) )?(?:yo|sup|wassup|whats up|what is up|whats good|what is good|how are you|how are u|how r u|you alright|you ok|alright)(?: (?:mate|bro|recalltech|siri))?", q):
            return "greeting"
        if re.fullmatch(r"(?:hi|hello|hey|hiya|salam|salaam|assalam(?:u)? ?(?:o )?alaikum|asalamualaikum|good (?:morning|afternoon|evening))(?: (?:there|recalltech|siri|mate|bro))?", q):
            return "greeting"
        if re.search(r"\b(owe|owes|owing|unpaid|outstanding|debt|debts|credit|pending payment)\b", q):
            return "owed"
        if re.search(r"\b(what|which)\b.*\b(should|to)\b.*\bsell (?:first|next|quickly|soon)\b|\bclear (?:my |the )?stock\b|\bpush\b.*\bstock\b", q):
            return "sell_first"
        if re.search(r"^(?:help|menu|what can you do|what can i ask|how do i use (?:you|this)|what do you do|examples?)\b", q):
            return "help"
        if re.search(r"\b(invoices?|receipts?|bill)\b", q):
            if re.search(r"\b(issue|issued|create|generate|raise|make|prepare|new)\b", q) and not re.search(r"\b(already|existing)\b", q):
                return "invoice_issue"
            return "invoice"
        if re.search(r"\b(who|whom|whose)\b.*\b(buy|bought|sold|sell|purchased|customer|buyer|took|taken|got|has it|have it|go|went|gone)\b|\bwhich (?:shop|customer|buyer|person|client)\b|\bto whom\b|\bsold (?:it |this |that )?to\b|\bbuyer\b|\bwho is the customer\b", q) and not RANKING.search(q):
            return "buyer"
        if re.search(r"\bwhat (?:did|has|have)\b.*\b(buy|bought|purchase|purchased|take|taken)\b|\b(purchases|purchase history|buying history|bought from me)\b", q):
            return "customer_bought"
        if re.search(r"\bhow much\b.*\b(spent|spend|paid me|pay me|give me|owe|bought|buy|purchased)\b", q) and not re.search(r"\b(i|we) (?:pay|paid|buy|bought)\b", q):
            return "customer_spent"
        if re.search(r"\b(where|location|located|stored|kept|keep|shelf|drawer|box|whereabouts|find it|place)\b", q) and not re.search(r"\bwhere did (?:i|we) (?:buy|get)\b", q):
            return "location"
        if re.search(r"\b(profit|margin|loss|earn|earned|make|made)\b", q) and (re.search(r"\b(on|from|with) (?:it|this|that|the)\b", q) or re.search(r"\bprofit\b", q)):
            return "profit"
        if re.search(r"\bwhen\b.*\b(sold|sell|sale|go|went)\b|\bsold when\b|\bsale date\b|\bdate (?:of|it was) sold\b", q):
            return "sold_when"
        if re.search(r"\bwhen\b.*\b(buy|bought|add|added|get|got|purchase|purchased|receive|came|come in|stock)\b|\bhow long\b|\bhow old\b|\bdays? in stock\b", q):
            return "added_when"
        if re.search(r"\b(for how much|how much)\b.*\b(sold|sell|sale|go for|went for)\b|\b(sold|sale|selling) (?:price|for)\b|\bsold it for\b|\bprice (?:it )?sold\b", q) and not re.search(r"\bshould\b", q):
            return "sold_price"
        if re.search(r"\bhow much (?:did |have |had )?(?:i|we) (?:buy|bought|get|got|pay|paid)\b", q):
            return "paid"
        if re.search(r"\b(paid|pay|cost|costed|purchase price|buy price|buying price|bought (?:it )?for|bought price|cost price|got it for|invested)\b", q):
            return "paid"
        if re.search(r"\b(price|prices|asking|how much (?:is|for|does|do)|selling for|sell it for|rate)\b", q):
            return "asking"
        if re.search(r"\b(phone number|mobile number|contact|number|address|email)\b", q) and not re.search(r"\b(device|invoice|sale|imei|serial|model) number\b|\bnumber of\b", q):
            return "contact"
        if re.search(r"\b(details?|info|information|specs?|condition|colou?r|storage|gb|imei|serial|describe|about|everything)\b", q) and not re.search(r"\b(storage location)\b", q):
            return "details"
        if re.search(r"\bhow many\b|\bcount\b|\bquantity\b|\bnumber of\b", q):
            return "count"
        if re.search(r"\b(is|are|was)\b.*\bsold\b|\bsold (?:yet|already|or not)\b|\bstill (?:have|got|there|available|in stock)\b|\b(in stock|available|availability|have any|got any|do (?:i|we) have|is there|are there|any left|left)\b", q):
            return "status"
        if re.search(r"\b(sales?|sold|sell|selling)\b", q):
            return "sales"
        return None

    # ---- parse with conversation context -----------------------------
    def understand(self, question, previous=None):
        u = Understanding()
        q = self.clean(question)
        u.text = q
        u.intent = self.intent(q)
        u.pronoun_device = bool(PRONOUN_DEVICE.search(q))
        u.pronoun_customer = bool(PRONOUN_CUSTOMER.search(q))
        m = re.search(r"\b(?:sale|transaction|order)\s*(?:no|number|id)?\s*#?\s*(\d{1,7})\b", q)
        if m:
            u.sale_id = int(m.group(1))
        self.find_devices(q, u)
        self.find_customer(q, u)
        if u.customer and u.customer != "?":
            # "how much has TEST BUYER spent": the name's words are not the question
            name_words = set()
            for srow in u.customer_sales:
                name_words |= _customer_tokens(srow)
            stripped = " ".join(w for w in q.split() if w not in name_words)
            u.intent = self.intent(stripped) or u.intent
        u.previous = None
        if previous:
            p = Understanding()
            pq = self.clean(previous)
            p.text = pq
            p.intent = self.intent(pq)
            pm = re.search(r"\b(?:sale|transaction|order)\s*(?:no|number|id)?\s*#?\s*(\d{1,7})\b", pq)
            if pm:
                p.sale_id = int(pm.group(1))
            self.find_devices(pq, p)
            self.find_customer(pq, p)
            u.previous = p
        return u


# ----------------------------------------------------------------------------
# Answers
# ----------------------------------------------------------------------------

def _sales_for_device(brain, device_id):
    return [s for s in brain.sales if s.get("device_id") == device_id]


def _channel(s):
    ch = str(s.get("sale_channel") or "").strip()
    return {"facebook": "Facebook", "shopkeeper": "shopkeeper", "direct": "direct sale", "other": "other"}.get(ch, ch)


def _location_text(d):
    loc = str(d.get("storage_name") or "").strip()
    return loc


def _ref_device(d, devices):
    """Words that name this exact device again in a follow-up question."""
    name = _device_name(d, full=True).replace(",", "")
    twins = [x for x in devices if x is not d and _device_name(x, True) == _device_name(d, True)]
    return f"{name} device {d['device_id']}" if twins else name


def _list(items, limit=6):
    items = list(items)
    text = "; ".join(items[:limit])
    if len(items) > limit:
        text += f"; plus {len(items) - limit} more"
    return text


class Answerer:
    def __init__(self, brain, voice=False):
        self.b = brain
        self.voice = voice
        self.resolved = None

    def say(self, text, **extra):
        out = {"answer": text}
        out.update(extra)
        return out

    # --- per device ---------------------------------------------------
    def device_line(self, d):
        sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
        name = _device_name(d, True)
        if d.get("status") == "sold" or sale:
            if sale:
                return f"{name} (device {d['device_id']}) was sold to {_customer_label(sale)} on {_date_text(sale.get('sold_at'))} for {_gbp(sale.get('sale_price'))}"
            return f"{name} (device {d['device_id']}) is marked as sold"
        loc = _location_text(d)
        price = f", asking {_gbp(d['asking_price'])}" if d.get("asking_price") is not None else ""
        where = f" (kept in {loc})" if loc else ""
        status = str(d.get("status") or "in_stock").replace("_", " ")
        return f"{name} (device {d['device_id']}) is {status}{where}{price}"

    def buyer(self, devices):
        sold = [(d, s) for d in devices for s in _sales_for_device(self.b, d["device_id"])[:1]]
        unsold = [d for d in devices if not _sales_for_device(self.b, d["device_id"])]
        if not sold:
            names = _list(self.device_line(d) for d in unsold)
            return f"Not sold yet. {names}." if len(unsold) == 1 else f"None of these have been sold yet: {names}."
        parts = []
        for d, s in sold[:6]:
            parts.append(f"{_device_name(d, True)} was sold to {_customer_label(s)}"
                         + (f" ({s['customer_name']})" if s.get("shop_name") and s.get("customer_name") else "")
                         + f" on {_date_text(s.get('sold_at'))} for {_gbp(s.get('sale_price'))}"
                         + (f" via {_channel(s)}" if _channel(s) else ""))
        text = ". ".join(parts) + "."
        if len(sold) > 6:
            text += f" Plus {len(sold) - 6} more sales."
        if unsold:
            text += f" {len(unsold)} more {'is' if len(unsold) == 1 else 'are'} still in stock."
        return text

    def sold_when(self, devices):
        sold = [(d, s) for d in devices for s in _sales_for_device(self.b, d["device_id"])[:1]]
        if not sold:
            return self.buyer(devices)
        return " ".join(f"You sold {_device_name(d, True)} on {_date_text(s.get('sold_at'))} to {_customer_label(s)}." for d, s in sold[:6])

    def sold_price(self, devices):
        sold = [(d, s) for d in devices for s in _sales_for_device(self.b, d["device_id"])[:1]]
        if not sold:
            return self.asking(devices)
        out = []
        for d, s in sold[:6]:
            line = f"You sold {_device_name(d, True)} for {_gbp(s.get('sale_price'))} on {_date_text(s.get('sold_at'))}"
            cost = _money(d.get("purchase_price"))
            if cost is not None:
                profit = _money(s.get("sale_price")) - cost
                line += f" (you paid {_gbp(cost)}, so {'profit' if profit >= 0 else 'loss'} {_gbp(abs(profit))})"
            out.append(line + ".")
        return " ".join(out)

    def paid(self, devices):
        out = []
        for d in devices[:6]:
            cost = _money(d.get("purchase_price"))
            name = _device_name(d, True)
            if cost is None:
                out.append(f"No purchase price is recorded for {name} (device {d['device_id']}).")
            else:
                out.append(f"You paid {_gbp(cost)} for {name} (device {d['device_id']}).")
        if len(devices) > 1:
            costs = [_money(d.get("purchase_price")) for d in devices if _money(d.get("purchase_price")) is not None]
            if costs:
                out.append(f"Total {_gbp(sum(costs))} for {len(costs)} devices.")
        return " ".join(out)

    def asking(self, devices):
        out = []
        for d in devices[:6]:
            name = _device_name(d, True)
            sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
            if sale:
                out.append(f"{name} was sold for {_gbp(sale.get('sale_price'))} on {_date_text(sale.get('sold_at'))}.")
            elif d.get("asking_price") is not None:
                out.append(f"{name} (device {d['device_id']}) is in stock, asking {_gbp(d['asking_price'])}"
                           + (f" (you paid {_gbp(d['purchase_price'])})" if d.get("purchase_price") is not None else "") + ".")
            else:
                out.append(f"{name} (device {d['device_id']}) has no asking price set"
                           + (f"; you paid {_gbp(d['purchase_price'])}" if d.get("purchase_price") is not None else "")
                           + ". You can add an asking price in Inventory.")
        return " ".join(out)

    def profit(self, devices):
        out, total, counted = [], Decimal("0"), 0
        for d in devices:
            sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
            cost = _money(d.get("purchase_price"))
            name = _device_name(d, True)
            if sale and cost is not None:
                p = _money(sale.get("sale_price")) - cost
                total += p
                counted += 1
                out.append(f"{name}: sold {_gbp(sale.get('sale_price'))}, paid {_gbp(cost)}, "
                           f"{'profit' if p >= 0 else 'loss'} {_gbp(abs(p))}")
            elif sale:
                out.append(f"{name}: sold {_gbp(sale.get('sale_price'))}, but no purchase price is recorded, so profit is unknown")
            else:
                asking = _money(d.get("asking_price"))
                if asking is not None and cost is not None:
                    out.append(f"{name}: not sold yet; at the asking price of {_gbp(asking)} the profit would be {_gbp(asking - cost)}")
                else:
                    out.append(f"{name}: not sold yet, so no profit has been made on it")
        text = _list(out) + "."
        if counted > 1:
            text += f" Total profit: {_gbp(total)}."
        return text + " This is gross profit, before other expenses."

    def location(self, devices):
        devices = sorted(devices, key=lambda d: d.get("status") != "in_stock")
        out = []
        for d in devices[:6]:
            name = _device_name(d, True)
            loc = _location_text(d)
            if d.get("status") == "sold":
                sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
                who = f" to {_customer_label(sale)} on {_date_text(sale.get('sold_at'))}" if sale else ""
                out.append(f"{name} (device {d['device_id']}) has been sold{who}, so it's no longer in stock"
                           + (f" (it was kept in {loc})" if loc else ""))
            elif loc:
                out.append(f"{name} (device {d['device_id']}) is in {loc}")
            else:
                out.append(f"{name} (device {d['device_id']}) is in stock, but no storage location is recorded for it yet. You can set one in Inventory")
        return _list(out) + "."

    def is_sold(self, devices):
        out = []
        for d in devices[:6]:
            sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
            name = _device_name(d, True)
            if sale:
                out.append(f"Yes, {name} (device {d['device_id']}) was sold to {_customer_label(sale)} on {_date_text(sale.get('sold_at'))} for {_gbp(sale.get('sale_price'))}")
            elif d.get("status") == "sold":
                out.append(f"Yes, {name} (device {d['device_id']}) is marked as sold")
            else:
                out.append(f"No, {self.device_line(d)}")
        return _list(out) + "."

    def status(self, devices):
        in_stock = [d for d in devices if d.get("status") == "in_stock"]
        other = [d for d in devices if d.get("status") not in ("in_stock", "sold") and not _sales_for_device(self.b, d["device_id"])]
        sold = [d for d in devices if d not in in_stock and d not in other]
        parts = []
        if in_stock:
            parts.append(f"Yes, {len(in_stock)} in stock: "
                         + _list(_stock_line(d) for d in in_stock))
        else:
            parts.append("No, none in stock")
        if other:
            parts.append(_list(self.device_line(d) for d in other))
        if sold:
            if len(sold) <= 3:
                parts.append(_list(self.device_line(d) for d in sold))
            else:
                parts.append(f"{len(sold)} have been sold")
        return ". ".join(parts) + "."

    def details(self, devices):
        out = []
        for d in devices[:3]:
            bits = [f"{_device_name(d)} (device {d['device_id']})"]
            for label, key in (("Storage", "storage_capacity"), ("Colour", "colour"), ("Condition", "device_condition"),
                               ("IMEI", "imei"), ("Serial", "serial_number")):
                if d.get(key):
                    bits.append(f"{label}: {d[key]}")
            bits.append("Status: " + str(d.get("status") or "unknown").replace("_", " "))
            if _location_text(d):
                bits.append(f"Location: {_location_text(d)}")
            if d.get("purchase_price") is not None:
                bits.append(f"Paid: {_gbp(d['purchase_price'])}")
            if d.get("asking_price") is not None:
                bits.append(f"Asking: {_gbp(d['asking_price'])}")
            if d.get("created_at"):
                bits.append(f"Added: {_date_text(d['created_at'])}")
            sale = next(iter(_sales_for_device(self.b, d["device_id"])), None)
            if sale:
                bits.append(f"Sold to {_customer_label(sale)} on {_date_text(sale.get('sold_at'))} for {_gbp(sale.get('sale_price'))}")
            out.append(". ".join(bits))
        text = ". ".join(out) + "."
        if len(devices) > 3:
            text += f" {len(devices) - 3} more match; ask with a device number for one of them."
        return text

    def added_when(self, devices):
        out = []
        today = _today()
        for d in devices[:6]:
            day = _day(d.get("created_at"))
            name = _device_name(d, True)
            if not day:
                out.append(f"{name} (device {d['device_id']}) has no added date recorded")
                continue
            age = (today - day).days
            line = f"{name} (device {d['device_id']}) was added on {_date_text(day)}"
            if d.get("status") == "in_stock":
                line += f" and has been in stock for {age} day{'s' if age != 1 else ''}"
            out.append(line)
        return _list(out) + "."

    def count(self, devices):
        in_stock = sum(1 for d in devices if d.get("status") == "in_stock")
        sold = sum(1 for d in devices if d.get("status") == "sold" or _sales_for_device(self.b, d["device_id"]))
        names = [_device_name(d).split() for d in devices]
        common = []
        for i, w in enumerate(names[0]):
            if all(len(n) > i and n[i] == w for n in names):
                common.append(w)
            else:
                break
        label = " ".join(common) or "matching devices"
        if len(devices) > 1 and len({_device_name(d) for d in devices}) > 1:
            label += " devices" if len(common) < 2 else ""
        reserved = sum(1 for d in devices if d.get("status") == "reserved")
        text = f"{label}: {in_stock} available to sell"
        if reserved:
            text += f", {reserved} reserved"
        return text + f" and {sold} sold."

    # --- invoices -----------------------------------------------------
    def _invoice_payload(self, sale_id):
        from real_invoice_assistant_v5 import resolve_real_invoice
        rows = _issued_invoice_rows(sale_id)
        if not rows:
            return None
        return resolve_real_invoice(f"invoice for sale {sale_id}", rows)

    def invoice_for_sale(self, sale_rows, issue=False):
        s = sale_rows[0]
        sale_id = s["sale_id"]
        items = [x for x in self.b.sales if x["sale_id"] == sale_id]
        names = ", ".join(_device_name(self.b.by_id.get(x["device_id"], {"brand": "Device", "model": str(x["device_id"]), "device_id": x["device_id"]})) for x in items)
        what = f"the sale of {names} to {_customer_label(s)} on {_date_text(s.get('sold_at'))} (sale #{sale_id}, total {_gbp(s.get('total_amount') or s.get('sale_price'))})"
        if self.b.mode == "test":
            from invoice_voice import handle_invoice_question
            result = handle_invoice_question(f"create invoice for sale {sale_id}")
            if result:
                self.resolved = f"invoice for sale {sale_id}"
                return result
            return self.say(f"I couldn't prepare a demo invoice for {what}.")
        if self.voice:
            status = "has an invoice" if s.get("invoice_status") == "issued" else "has no invoice yet"
            return self.say(f"{what[0].upper() + what[1:]} {status}. Open RecallTech on your phone to download or issue invoices.")
        if s.get("invoice_status") == "issued" or s.get("invoice_number"):
            payload = self._invoice_payload(sale_id)
            if payload and payload.get("invoice"):
                inv = payload["invoice"]
                self.resolved = f"invoice for sale {sale_id}"
                return {
                    "answer": f"Here is invoice {inv['invoice_number']} for {what}. Tap below to download the PDF.",
                    "download_invoice": inv,
                }
            if s.get("invoice_status") and s.get("invoice_status") != "issued":
                return self.say(f"The invoice for {what} has been voided, so it can't be downloaded.")
        # Not issued yet: say what blocks it before offering.
        import os
        if not os.getenv("INVOICE_SELLER_NAME", "").strip() or not os.getenv("INVOICE_SELLER_ADDRESS", "").strip():
            return self.say(f"{what[0].upper() + what[1:]} has no invoice yet, and invoices can't be issued until your business "
                            "name and address are set up. Add INVOICE_SELLER_NAME and INVOICE_SELLER_ADDRESS in Render "
                            "(Environment), then ask me again.")
        if not s.get("has_address", True):
            return self.say(f"{what[0].upper() + what[1:]} has no invoice yet, and it can't be issued because "
                            f"{_customer_label(s)} has no billing address saved. Add the buyer's address in Real Sales History, then ask me again.")
        self.resolved = f"issue invoice for sale {sale_id}"
        return self.say(f"{what[0].upper() + what[1:]} has no invoice yet. Shall I issue it now? Reply \"yes\" to issue it, or \"no\" to leave it.")

    def issue_now(self, sale_id):
        if self.b.mode != "real" or self.voice:
            return None
        rows = [s for s in self.b.sales if s["sale_id"] == sale_id]
        if not rows:
            return self.say(f"I couldn't find Real sale #{sale_id}.")
        try:
            result = issue_real_invoice(sale_id)
        except Exception as exc:
            detail = getattr(exc, "detail", None) or "something went wrong while saving it."
            hints = {
                "Seller name and address must be configured.": "Your business name and address are not set up for invoices yet (INVOICE_SELLER_NAME and INVOICE_SELLER_ADDRESS on the server).",
                "Customer name and billing address are required.": "The buyer's name or billing address is missing. Add it in Real Sales History.",
            }
            self.resolved = f"issue invoice for sale {sale_id}"
            return self.say(f"I couldn't issue the invoice for sale #{sale_id}: {hints.get(detail, detail)} Nothing was changed. "
                            "Once it's fixed, say \"yes\" and I'll try again.")
        payload = self._invoice_payload(sale_id)
        number = result.get("invoice_number") if isinstance(result, dict) else None
        self.resolved = f"invoice for sale {sale_id}"
        if payload and payload.get("invoice"):
            already = isinstance(result, dict) and result.get("already_issued")
            return {
                "answer": (f"Invoice {number} {'already existed' if already else 'has been issued'} for sale #{sale_id} "
                           f"({_customer_label(rows[0])}, {_gbp(rows[0].get('total_amount'))}). Tap below to download the PDF."),
                "download_invoice": payload["invoice"],
            }
        return self.say(f"Invoice {number or ''} has been issued for sale #{sale_id}. You can download it from Real Sales History.")

    def invoice_choices(self, sales_rows, intro):
        seen, chosen = set(), []
        for s in sales_rows:
            if s["sale_id"] not in seen:
                seen.add(s["sale_id"])
                chosen.append(s)
        if len(chosen) == 1:
            return self.invoice_for_sale(chosen)
        if self.b.mode == "test":
            previews = []
            for s in chosen[:10]:
                items = [x for x in self.b.sales if x["sale_id"] == s["sale_id"]]
                previews.append({
                    "sale_id": s["sale_id"], "record_type": "test", "buyer": _customer_label(s),
                    "devices": [{"brand": self.b.by_id.get(x["device_id"], {}).get("brand") or "",
                                 "model": self.b.by_id.get(x["device_id"], {}).get("model") or ""} for x in items],
                    "total_amount": f"{(_money(s.get('total_amount')) or _money(s.get('sale_price')) or Decimal('0')):.2f}",
                    "sold_at": s["sold_at"].isoformat() if isinstance(s.get("sold_at"), datetime) else str(s.get("sold_at") or ""),
                })
            return {"answer": f"{intro} Choose the sale below for its demo invoice.", "invoice_action": "choices", "invoices": previews}
        issued = [s for s in chosen if s.get("invoice_status") == "issued"]
        missing = [s for s in chosen if s.get("invoice_status") != "issued"]
        from real_invoice_assistant_v5 import _preview
        rows = []
        for s in issued[:10]:
            rows.extend(_issued_invoice_rows(s["sale_id"]))
        text = intro
        if rows:
            text += " Choose an issued invoice below."
        if missing:
            text += (" Not invoiced yet: " if rows else " None of these has an invoice yet: ") + _list(
                f"sale #{s['sale_id']} ({_device_name(self.b.by_id.get(s['device_id'], {}))} to {_customer_label(s)}, {_date_text(s.get('sold_at'))})" for s in missing) + \
                ". To create one, say for example \"invoice for sale " + str(missing[0]["sale_id"]) + "\"."
        if rows:
            return {"answer": text.strip(), "invoice_action": "choices",
                    "invoices": [_preview(r) for r in rows]}
        return self.say(text.strip())

    # --- customers ----------------------------------------------------
    def customer_summary(self, label, rows, kind):
        by_sale = {}
        for s in rows:
            by_sale.setdefault(s["sale_id"], []).append(s)
        total = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
        items = [f"{_device_name(self.b.by_id.get(s['device_id'], {'brand': 'Device', 'model': str(s['device_id']), 'device_id': s['device_id']}), True)} "
                 f"on {_date_text(s.get('sold_at'))} for {_gbp(s.get('sale_price'))}" for s in rows]
        last = rows[0]
        if kind == "spent":
            return (f"{label} has spent {_gbp(total)} with you across {len(by_sale)} purchase{'s' if len(by_sale) != 1 else ''} "
                    f"({len(rows)} item{'s' if len(rows) != 1 else ''}); last on {_date_text(last.get('sold_at'))}.")
        if kind == "profit":
            known = [(s, self.b.by_id.get(s["device_id"])) for s in rows]
            p = sum((_money(s.get("sale_price")) - _money(d.get("purchase_price"))) for s, d in known if d and _money(d.get("purchase_price")) is not None)
            missing = sum(1 for s, d in known if not d or _money(d.get("purchase_price")) is None)
            text = f"Your gross profit from {label} is {_gbp(p)} on {_gbp(total)} of sales."
            if missing:
                text += f" {missing} item(s) have no purchase price recorded, so they're not counted."
            return text
        if kind == "last":
            return f"{label} last bought {_device_name(self.b.by_id.get(last['device_id'], {}), True)} on {_date_text(last.get('sold_at'))} for {_gbp(last.get('sale_price'))}."
        return (f"{label} bought {len(rows)} item{'s' if len(rows) != 1 else ''} for {_gbp(total)} in total: "
                + _list(items) + ".")

    # --- sales lists --------------------------------------------------
    def sales_list(self, q):
        from money_insights_v10 import date_window
        window = None
        try:
            window = date_window(q)
        except Exception:
            window = None
        rows = self.b.sales
        label = "recently"
        if window:
            start, end, label, _custom = window
            rows = [s for s in rows if _day(s.get("sold_at")) and start <= _day(s.get("sold_at")) < end]
        n = None
        m = re.search(r"\b(?:last|latest|recent)\s+(\d{1,2})\b", q)
        if m:
            n = int(m.group(1))
        elif (re.search(r"\b(?:last|latest|most recent|newest) (?:sale|sold|customer|buyer|transaction|thing|item|one|phone|device)\b|\bwho (?:was|is) my last\b|^(?:my )?last one$"
                        r"|\b(?:sell|sold) last\b|\blast (?:thing|item|one|phone|device)? ?(?:i|we) (?:sold|sell)\b|\b(?:sold|sell) most recently\b|\bmost recent(?:ly)? (?:sold|sale)\b", q)
              and not window):
            n = 1
        if n:
            rows = rows[:max(n, 1)]
            if not window:
                label = ""
        if not rows:
            return f"No sales {label}." if label else "No sales are recorded yet."
        if n == 1:
            s = rows[0]
            items = [x for x in self.b.sales if x["sale_id"] == s["sale_id"]]
            self.resolved = f"sale {s['sale_id']}"
            total = _money(s.get("total_amount")) or sum((_money(x.get("sale_price")) or Decimal("0")) for x in items)
            via = f" via {_channel(s)}" if _channel(s) else ""
            if len(items) == 1:
                d = self.b.by_id.get(s["device_id"], {})
                return (f"Your last sale: {_device_name(d, True)} to {_customer_label(s)} on {_date_text(s.get('sold_at'))} "
                        f"for {_gbp(s.get('sale_price'))}{via} (sale #{s['sale_id']}).")
            lines = [f"{_device_name(self.b.by_id.get(x['device_id'], {}), True)} (device {x['device_id']}) for {_gbp(x.get('sale_price'))}" for x in items]
            return (f"Your last sale (sale #{s['sale_id']}) was {len(items)} devices to {_customer_label(s)} on "
                    f"{_date_text(s.get('sold_at'))} for {_gbp(total)} in total{via}: " + _list(lines, 10) + ".")
        total = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
        profit, unknown = Decimal("0"), 0
        for s in rows:
            cost = _money(self.b.by_id.get(s["device_id"], {}).get("purchase_price"))
            if cost is None:
                unknown += 1
            else:
                profit += (_money(s.get("sale_price")) or Decimal("0")) - cost
        profit_text = f", gross profit {_gbp(profit)}" + (f" ({unknown} item{'s' if unknown != 1 else ''} without a purchase price not counted)" if unknown else "")
        lines = [f"{_device_name(self.b.by_id.get(s['device_id'], {}))} to {_customer_label(s)} for {_gbp(s.get('sale_price'))} ({_date_text(s.get('sold_at'))})" for s in rows]
        head = f"Sales {label}".strip() if label else f"Your last {len(rows)} sales"
        return f"{head}: {len(rows)} item{'s' if len(rows) != 1 else ''}, {_gbp(total)} in total{profit_text}. " + _list(lines, 8) + "."

    def oldest_stock(self):
        today = _today()
        stock = [d for d in self.b.devices if d.get("status") == "in_stock"]
        if not stock:
            return "You have nothing in stock right now."
        stock.sort(key=lambda d: _day(d.get("created_at")) or today)
        lines = []
        for d in stock[:6]:
            day = _day(d.get("created_at"))
            age = f"{(today - day).days} days" if day else "unknown age"
            lines.append(f"{_device_name(d, True)} ({age}" + (f", in {_location_text(d)}" if _location_text(d) else "") + ")")
        return "Longest in stock: " + _list(lines) + "."

    def customers_list(self):
        groups = {}
        for s in self.b.sales:
            g = groups.setdefault(_customer_label(s), [Decimal("0"), 0, None])
            g[0] += _money(s.get("sale_price")) or Decimal("0")
            g[1] += 1
            g[2] = g[2] or s.get("sold_at")
        if not groups:
            return "No customers are recorded yet."
        ranked = sorted(groups.items(), key=lambda kv: kv[1][0], reverse=True)
        return f"You have {len(groups)} customer{'s' if len(groups) != 1 else ''}: " + _list(
            (f"{name} ({n} item{'s' if n != 1 else ''}, {_gbp(total)})" for name, (total, n, _) in ranked), 10) + "."


HELP_TEXT = ("You can ask me about phones (\"Do I have a Samsung S24?\", \"Where is the iPhone 14?\", \"Who bought the Pixel?\"), "
             "customers (\"What did Ali buy?\"), money (\"How much did I make today?\", \"Best month?\", \"Average profit?\"), "
             "stock (\"What's in Shelf A?\", \"Phones under £500\", \"What should I sell first?\") or invoices "
             "(\"Give me its invoice\"). Or just say \"summary\". Spelling mistakes are fine.")


# Replaced in tests; real implementations below.
def _issued_invoice_rows(sale_id):
    from psycopg.rows import dict_row
    from db import get_connection
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT i.sale_id, i.invoice_number, i.customer_snapshot,
                       i.items_snapshot, i.total_amount, i.sale_date
                FROM real_invoices i
                JOIN sales s ON s.sale_id = i.sale_id
                WHERE s.record_type = 'real' AND i.invoice_status = 'issued'
                  AND i.sale_id = %s
                """,
                (sale_id,),
            )
            return cur.fetchall()


def issue_real_invoice(sale_id):
    from invoice_api import issue_real_invoice as issue
    return issue(sale_id)


# ----------------------------------------------------------------------------
# Main entry
# ----------------------------------------------------------------------------

DEVICE_INTENTS = {"buyer", "sold_when", "sold_price", "paid", "asking", "profit", "location",
                  "status", "details", "added_when", "count", "invoice", "invoice_issue"}
# Intents that may silently reuse the previous device without "it".
IMPLICIT_OK = {"buyer", "sold_when", "sold_price", "paid", "asking", "location", "details",
               "added_when", "invoice", "invoice_issue"}
MOVEMENT = re.compile(r"\b(movements?|moved|moves|transfer(?:red)?)\b")


def answer(question, record_type, previous_question=None, voice=False, records=None):
    """Return {"answer": ..., "resolved_question": ...} or None."""
    q_raw = str(question or "").strip()
    if not q_raw:
        return None
    records = records or _load_records(record_type)
    if not records["devices"] and not records["sales"]:
        return None
    brain = Brain(record_type, records)
    u = brain.understand(q_raw, previous_question)
    q = u.text
    a = Answerer(brain, voice=voice)
    p = u.previous

    def done(result, resolved=None):
        if result is None:
            return None
        if isinstance(result, str):
            result = {"answer": result}
        result["resolved_question"] = a.resolved or resolved or q_raw
        return result

    # Belongs to other handlers.
    if DEAL.search(q) or DEAL.search(_plain(q_raw)) or MOVEMENT.search(q):
        return None

    # --- confirmation of an invoice we offered to issue --------------
    if u.intent in ("yes", "no"):
        if p is not None and p.intent == "invoice_issue" and p.sale_id:
            if u.intent == "no":
                return done({"answer": "OK, I won't issue it. Nothing was changed."}, resolved=f"sale {p.sale_id}")
            return done(a.issue_now(p.sale_id))
        return None

    if u.intent == "help":
        return done(HELP_TEXT)
    if u.intent == "greeting":
        part = re.search(r"good (morning|afternoon|evening)", q)
        hello = (f"Good {part.group(1)}!" if part else "Wa alaikum assalam!" if re.search(r"sala|assalam", q)
                 else "All good here, thanks!" if re.search(r"how are|alright|you ok|whats? (?:is )?(?:good|up)|sup|wassup|yo", q) else "Hello!")
        return done(f"{hello} What would you like to know? For example: \"What's in stock?\" or \"What did I sell today?\"",
                    resolved=previous_question or q_raw)
    if u.intent == "owed":
        return done("RecallTech doesn't track unpaid or owed money yet. Every sale is recorded as completed and paid. "
                    "If you'd like, this could be added as a future feature.")
    if u.intent == "sell_first":
        return done(a.oldest_stock().replace("Longest in stock:", "Sell these first - they've been in stock the longest:"))

    # --- whole-business questions (summary, best day, averages, ...) --
    if not (u.intent in ("invoice", "invoice_issue") or u.sale_id):
        try:
            business = business_answer(brain, u, q, q_raw, record_type)
        except Exception:
            business = None
        if business:
            return done(business)

    # --- explicit sale number ----------------------------------------
    if u.sale_id and not u.devices:
        rows = [s for s in brain.sales if s["sale_id"] == u.sale_id]
        if u.intent in ("invoice", "invoice_issue"):
            if not rows:
                return done(f"I couldn't find {'Real' if record_type == 'real' else 'Demo'} sale #{u.sale_id}.")
            if u.intent == "invoice_issue" and p is not None and p.intent == "invoice_issue" and p.sale_id == u.sale_id:
                return done(a.issue_now(u.sale_id))
            return done(a.invoice_for_sale(rows, issue=u.intent == "invoice_issue"))
        if rows:
            devs = [brain.by_id[s["device_id"]] for s in rows if s["device_id"] in brain.by_id]
            a.resolved = f"sale {u.sale_id}"
            s = rows[0]
            return done(f"Sale #{u.sale_id}: " + ", ".join(_device_name(d, True) for d in devs)
                        + f" to {_customer_label(s)} on {_date_text(s.get('sold_at'))} for {_gbp(s.get('total_amount') or s.get('sale_price'))}"
                        + (f" via {_channel(s)}" if _channel(s) else "")
                        + (f". Invoice {s['invoice_number']}" if s.get("invoice_number") else
                           (". No invoice issued yet" if record_type == "real" else "")) + ".")
        return None

    # --- which device? -----------------------------------------------
    devices = u.devices
    customer = u.customer if u.customer and u.customer != "?" else None
    customer_rows = u.customer_sales if customer else None
    intent = u.intent

    follow_form = bool(re.match(r"^(?:and|what about|how about|also|same for|and the|ok and)\b", q)) or (
        intent is None and (devices or customer) and len([w for w in q.split() if w not in FILLER]) <= 5
        and not re.match(r"^(?:what|which|who|is|are|do|does|have|has|any|show|list|tell|give)\b", q))

    # Intent carried over: "and the s24?" after "where is the iphone 14"
    if intent is None and follow_form and p is not None and p.intent in DEVICE_INTENTS | {"customer_bought", "customer_spent"}:
        if devices and p.intent in DEVICE_INTENTS:
            intent = p.intent
        elif customer and p.intent in ("customer_bought", "customer_spent", "invoice", "profit"):
            intent = p.intent

    # Device carried over: "who bought it", "its invoice", "how much did I pay"
    if not devices and not customer and p is not None and intent in DEVICE_INTENTS:
        if u.pronoun_device or (intent in IMPLICIT_OK and not u.device_missing and len(q.split()) <= 8) \
                or (intent == "count" and len(q.split()) <= 4 and re.search(r"\b(sold|stock|have|left)\b", q)) or (intent == "profit" and re.search(r"\b(on|from) (?:it|this|that)\b", q)):
            if p.devices:
                devices = p.devices
            elif p.sale_id:
                rows = [s for s in brain.sales if s["sale_id"] == p.sale_id]
                devices = [brain.by_id[s["device_id"]] for s in rows if s["device_id"] in brain.by_id] or None
                if intent in ("invoice", "invoice_issue") and rows:
                    if intent == "invoice_issue" and p.intent == "invoice_issue":
                        return done(a.issue_now(p.sale_id))
                    return done(a.invoice_for_sale(rows))
    if not devices and not customer and p is not None and (u.pronoun_customer or intent in ("customer_bought", "customer_spent")) \
            and p.customer and p.customer != "?":
        customer, customer_rows = p.customer, p.customer_sales
        if intent is None and u.pronoun_customer:
            intent = "customer_bought"

    # --- customers -------------------------------------------------------
    if intent == "contact" and (customer or not devices):
        who = customer or "your customers"
        return done(f"RecallTech doesn't store phone numbers or contact details for {who}. "
                    "It keeps the buyer's name, shop and billing address on each sale.")
    if intent == "contact":
        intent = "details"
    if customer and not devices:
        rows = sorted(customer_rows, key=lambda s: (_day(s.get("sold_at")) or date.min, s["sale_id"]), reverse=True)
        a.resolved = f"what did {customer} buy"
        if intent in ("invoice", "invoice_issue"):
            want_latest = re.search(r"\b(last|latest|recent|newest)\b", q)
            pick = rows[:1] if want_latest else rows
            return done(a.invoice_choices(pick, f"{customer} has {len({s['sale_id'] for s in rows})} sale(s)."))
        if intent == "customer_spent" or (intent == "paid" and re.search(r"\bpaid\b", q)):
            return done(a.customer_summary(customer, rows, "spent"))
        if intent == "profit":
            return done(a.customer_summary(customer, rows, "profit"))
        if intent in ("sold_when", "added_when") or (re.search(r"\b(last|latest|recent)\b", q) and intent in (None, "customer_bought", "sales", "buyer")):
            return done(a.customer_summary(customer, rows, "last"))
        if intent in (None, "customer_bought", "sales", "buyer", "details", "count", "status", "sold_when"):
            return done(a.customer_summary(customer, rows, "bought"))
        return None

    if u.customer == "?" and not devices and intent in ("customer_bought", "customer_spent"):
        names = sorted({_customer_label(s) for s in u.customer_sales})
        return done("Which customer do you mean: " + ", ".join(names[:6]) + "?")

    # --- devices ---------------------------------------------------------
    if devices:
        if customer and customer_rows:
            # "did Ali buy the iPhone 14?" -> keep the devices this customer bought
            ids = {s["device_id"] for s in customer_rows}
            narrowed = [d for d in devices if d["device_id"] in ids]
            if narrowed:
                devices = narrowed
                if intent in ("paid", "customer_spent"):
                    intent = "sold_price"
                if intent in ("buyer", "customer_bought", "status", None, "sales"):
                    a.resolved = "who bought " + _ref_device(devices[0], brain.devices)
                    return done("Yes. " + a.buyer(devices))
            elif intent in ("buyer", "customer_bought", "status", None):
                return done(f"No, {customer} hasn't bought {_device_name(devices[0])}. " + a.buyer(devices))
        if intent is None:
            # The question only names a device: give its summary.
            if len(devices) == 1 and not (RANKING.search(q) or MONEY_TOTAL.search(q)):
                intent = "details" if re.search(r"\bdevice \d+\b|#\d", q) else "status"
            elif not (RANKING.search(q) or MONEY_TOTAL.search(q)):
                intent = "status"
            else:
                return None
        # Totals for a model over a period stay with the money handlers.
        if intent in ("profit", "sales", "count") and (re.search(r"\b(today|yesterday|week|month|year|quarter|since|between|from|before|after)\b|"
                                                             + "|".join(MONTHS), q) or RANKING.search(q)):
            return None
        if intent == "sales":
            intent = "buyer" if any(_sales_for_device(brain, d["device_id"]) for d in devices) else "status"
        if intent == "customer_bought":
            intent = "buyer"
        if intent == "customer_spent":
            intent = "sold_price"
        if len(devices) == 1:
            a.resolved = {
                "buyer": "who bought", "sold_when": "when did i sell", "sold_price": "how much did i sell",
                "paid": "how much did i pay for", "asking": "what is the price of", "profit": "profit on",
                "location": "where is", "status": "do i have", "details": "details of",
                "added_when": "when did i add", "count": "how many", "invoice": "invoice for", "invoice_issue": "invoice for",
            }.get(intent, "details of") + " " + _ref_device(devices[0], brain.devices)
        else:
            terms = u.device_terms if u.devices else (p.device_terms if p is not None else [])
            a.resolved = {
                "buyer": "who bought", "sold_when": "when did i sell", "sold_price": "how much did i sell",
                "paid": "how much did i pay for", "asking": "what is the price of", "profit": "profit on",
                "location": "where is", "status": "do i have", "details": "details of",
                "added_when": "when did i add", "count": "how many", "invoice": "invoice for", "invoice_issue": "invoice for",
            }.get(intent, "do i have") + " " + " ".join(terms)

        if intent in ("invoice", "invoice_issue"):
            sold = [s for d in devices for s in _sales_for_device(brain, d["device_id"])[:1]]
            if not sold:
                names = _list(_device_name(d, True) for d in devices)
                return done(f"{names} {'has' if len(devices) == 1 else 'have'}n't been sold, so there's no invoice. Record the sale first in Sales, then ask for the invoice.")
            if len({s['sale_id'] for s in sold}) == 1:
                if intent == "invoice_issue" and p is not None and p.intent == "invoice_issue" and p.sale_id == sold[0]["sale_id"]:
                    return done(a.issue_now(sold[0]["sale_id"]))
                return done(a.invoice_for_sale([sold[0]]))
            return done(a.invoice_choices(sold, f"{len(sold)} sales match."))
        if intent == "status" and re.search(r"\b(sold|gone)\b", q) and not re.search(r"\b(have|got|stock|available|left)\b", q):
            return done(a.is_sold(devices))
        handler = {
            "buyer": a.buyer, "sold_when": a.sold_when, "sold_price": a.sold_price, "paid": a.paid,
            "asking": a.asking, "profit": a.profit, "location": a.location, "status": a.status,
            "details": a.details, "added_when": a.added_when, "count": a.count,
        }.get(intent)
        if handler:
            return done(handler(devices))
        return None

    # A device was named but is not in the records.
    if u.device_missing and intent in DEVICE_INTENTS | {None} and not MONEY_TOTAL.search(q) and not RANKING.search(q):
        named = " ".join(dict.fromkeys(u.device_missing))
        similar = _similar_devices(brain, u.device_missing)
        tip = f" Closest in your {'Real' if record_type == 'real' else 'Demo'} records: {similar}." if similar else ""
        return done(f"I can't find \"{named}\" in your {'Real business' if record_type == 'real' else 'Demo'} records.{tip}")

    # Needs a device but none was given and there is no previous one.
    period_words = re.search(r"\b(today|yesterday|week|month|year|quarter|since|between|before|after|" + "|".join(MONTHS) + r")\b", q)
    if intent in ("buyer", "sold_when", "location", "paid", "invoice_issue") and (u.pronoun_device or len(q.split()) <= 6) \
            and not MONEY_TOTAL.search(q) and not RANKING.search(q) and not re.search(r"\b(last|latest|recent)\b", q) \
            and not period_words:
        unknown = [w for w in q.split() if w not in FILLER and w not in KEYWORDS and not w.isdigit()
                   and w not in {"phone", "phones", "device", "devices", "mobile", "tablet", "laptop", "item", "thing", "stuff", "is", "my"}
                   and len(w) > 2]
        if unknown and not u.pronoun_device:
            similar = _similar_devices(brain, unknown)
            tip = (f"Closest in your records: {similar}." if similar else
                   "I can look up devices by model, colour, storage, device number or IMEI.")
            return done(f"I can't find \"{' '.join(unknown)}\" in your {'Real business' if record_type == 'real' else 'Demo'} records. " + tip)
        return done("Which device do you mean? For example: \"Who bought the Samsung S24?\" or \"Where is device 21?\"")

    # --- whole-business questions ---------------------------------------
    if intent in ("invoice", "invoice_issue"):
        if re.search(r"\b(last|latest|recent|newest)\b", q) and brain.sales:
            return done(a.invoice_for_sale([brain.sales[0]]))
        if re.search(r"\bsold (?:device|phone|item)\b|\bfor (?:a|my) sale\b|\binvoice\b", q) and brain.sales:
            recent = brain.sales[:6]
            return done(a.invoice_choices(recent, "Which sale is the invoice for? Name the device or buyer, e.g. \"invoice for the iPhone 14\"."))
    if re.search(r"\b(oldest|longest|sitting|slow(?:est)? (?:moving|selling)|not selling|dead stock|aged stock|stuck)\b", q) and re.search(r"\b(stock|in stock|devices?|phones?|items?|sitting|selling|moving)\b", q):
        return done(a.oldest_stock())
    if re.search(r"\b(list|all|show|who are|my)\b.*\bcustomers\b|\bcustomer list\b", q) and not RANKING.search(q):
        return done(a.customers_list())
    if (intent in ("sales", "sold_when", "buyer") or re.search(r"\b(sales?|sold|sell)\b|\b(last|latest|recent) (customer|buyer)s?\b", q)) and not MONEY_TOTAL.search(q) \
            and not RANKING.search(q) and not re.search(r"\bhow many\b|\bchannel|facebook|shopkeeper|direct\b", q):
        if re.search(r"\b(today|yesterday|week|month|year|quarter|since|between|from|before|after|last|latest|recent|newest|"
                     + "|".join(MONTHS) + r")\b|\b(what|show|list)\b.*\b(sold|sales)\b|\bmy sales\b|\bwho did (?:i|we) sell\b", q):
            return done(a.sales_list(q))
    return None


def _similar_devices(brain, words):
    words = [w for phrase in words for w in str(phrase).split()]
    scored = []
    for d in brain.devices:
        toks = brain.dev_tokens[d["device_id"]]
        score = 0
        for w in words:
            if w in toks:
                score += 2
            elif any(t.startswith(w[:4]) for t in toks if len(w) >= 4):
                score += 1
            elif re.sub(r"\d+", "", w) and any(re.sub(r"\d+", "", w) == re.sub(r"\d+", "", t) for t in toks if re.search(r"\d", t)):
                score += 1
        if score:
            scored.append((score, d))
    scored.sort(key=lambda x: -x[0])
    names = list(dict.fromkeys(_device_name(d) + (" (sold)" if d.get("status") == "sold" else "") for _, d in scored))
    return ", ".join(names[:4])


GENERIC_FAILS = (
    "I couldn’t match that product",
    "I couldn't match that product",
    "I’m not sure which RecallTech records you mean",
    "I'm not sure which RecallTech records you mean",
    "I could not find an already-issued Real invoice",
)


def improve_fallback(result, question, record_type, previous_question=None):
    """If the older handlers gave a generic 'not sure' reply, say something useful."""
    text = result.get("answer") if isinstance(result, dict) else None
    if not text or not text.startswith(GENERIC_FAILS):
        return result
    try:
        records = _load_records(record_type)
        brain = Brain(record_type, records)
        u = brain.understand(question, previous_question)
        if u.intent in ("yes", "no"):
            return {**result, "answer": "OK. What would you like to know? For example: \"What's in stock?\" or \"Who bought the iPhone 14?\""}
        if u.device_missing:
            similar = _similar_devices(brain, u.device_missing)
            named = " ".join(dict.fromkeys(u.device_missing))
            tip = f" Closest in your records: {similar}." if similar else ""
            return {**result, "answer": f"I can't find \"{named}\" in your {'Real business' if record_type == 'real' else 'Demo'} records.{tip}"}
        return {**result, "answer": "Sorry, I didn't catch that one. " + HELP_TEXT}
    except Exception:
        return result


# ----------------------------------------------------------------------------
# Whole-business questions (summary, best day, averages, price filters, ...)
# ----------------------------------------------------------------------------

def _amounts(raw):
    """Money amounts as written by the user: '£500', '500 pounds', 'under 600'."""
    text = str(raw or "").lower().replace(",", "")
    found = re.findall(r"£\s?(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s?(?:pounds?|quid|gbp)\b|"
                       r"\b(?:under|below|less than|cheaper than|over|above|more than|upto|up to|max|maximum|min|minimum|between|and|to|for|around|about)\s+£?(\d{2,6}(?:\.\d+)?)\b", text)
    out = []
    for a, b, c in found:
        value = a or b or c
        if value:
            out.append(Decimal(value))
    return out


def _price(d):
    """Selling price for stock: asking price, else what was paid."""
    asking = _money(d.get("asking_price"))
    return asking if asking is not None else _money(d.get("purchase_price"))


def _profit_of(brain, s):
    cost = _money(brain.by_id.get(s["device_id"], {}).get("purchase_price"))
    if cost is None:
        return None
    return (_money(s.get("sale_price")) or Decimal("0")) - cost


def _window(q):
    try:
        from money_insights_v10 import date_window
        w = date_window(q)
    except Exception:
        return None
    if not w:
        return None
    label = re.sub(r"\b(" + "|".join(m for m in MONTHS if len(m) > 3) + r")\b", lambda m: m.group(1).capitalize(), w[2])
    return (w[0], w[1], label) + tuple(w[3:])


def _in_window(value, window):
    day = _day(value)
    return day is not None and window[0] <= day < window[1]


def _period_totals(brain, window):
    rows = [s for s in brain.sales if window is None or _in_window(s.get("sold_at"), window)]
    revenue = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
    profits = [_profit_of(brain, s) for s in rows]
    profit = sum((p for p in profits if p is not None), Decimal("0"))
    unknown = sum(1 for p in profits if p is None)
    return rows, revenue, profit, unknown


def _stock_line(d, price=True):
    bits = [f"{_device_name(d, True)} (device {d['device_id']})"]
    if _location_text(d):
        bits.append(f"in {_location_text(d)}")
    if price and d.get("asking_price") is not None:
        bits.append(f"asking {_gbp(d['asking_price'])}")
    elif price and d.get("purchase_price") is not None:
        bits.append(f"paid {_gbp(d['purchase_price'])}, no asking price yet")
    return ", ".join(bits)


def business_answer(brain, u, q, q_raw, record_type):
    b = brain
    today = _today()
    stock = [d for d in b.devices if d.get("status") == "in_stock"]
    if u.category:
        cat_stock = [d for d in stock if str(d.get("category") or "").lower() == u.category] or stock
    else:
        cat_stock = stock
    if u.devices:
        ids = {d["device_id"] for d in u.devices}
        cat_stock = [d for d in cat_stock if d["device_id"] in ids]
    window = _window(q)
    label = window[2] if window else "in total"

    # What's in a storage place: "what's in shelf a", "how many in drawer 2"
    places = {}
    for d in b.devices:
        loc = _location_text(d)
        if loc:
            places.setdefault(_plain(loc), loc)
    for key in sorted(places, key=len, reverse=True):
        if re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", q):
            here = [d for d in stock if _plain(_location_text(d)) == key]
            name = places[key]
            if not here:
                return f"Nothing in stock is recorded in {name} right now."
            if re.search(r"\bhow many\b", q):
                return f"{len(here)} device{'s' if len(here) != 1 else ''} in {name}: " + _list((_device_name(d, True) for d in here), 10) + "."
            return f"In {name} you have {len(here)} device{'s' if len(here) != 1 else ''}: " + _list((_stock_line(dict(d, storage_name=None)) for d in here), 10) + "."

    # Stock count: "how many phones are left", "how many in stock"
    if re.search(r"\bhow many\b", q) and re.search(r"\b(left|available|remaining|in stock|got|have|spare|to sell|for sale)\b", q) \
            and not re.search(r"\b(sold|sell|sales|customer|customers|buyer|bought|invoice|time|times)\b", q) and not window:
        pool = [d for d in b.devices if (not u.category or str(d.get("category") or "").lower() == u.category)]
        if u.devices:
            ids = {d["device_id"] for d in u.devices}
            pool = [d for d in pool if d["device_id"] in ids]
        avail = [d for d in pool if d.get("status") == "in_stock"]
        reserved = [d for d in pool if d.get("status") == "reserved"]
        what = {"phone": "phone", "tablet": "tablet", "laptop": "laptop"}.get(u.category, "device")
        names = {_device_name(d) for d in pool}
        if u.devices and len(names) == 1:
            text = f"You have {len(avail)} {next(iter(names))} available to sell"
        else:
            text = f"You have {len(avail)} {what}{'s' if len(avail) != 1 else ''} available to sell"
        if avail and len(avail) <= 8:
            text += ": " + _list((_stock_line(d) for d in avail), 8)
        text += "."
        if reserved:
            text += f" Plus {len(reserved)} reserved: " + _list((f"{_device_name(d, True)} (device {d['device_id']})" for d in reserved)) + "."
        return text

    # Money for a period: "how much money today", "this weeks takings"
    if window and not u.devices and not (u.customer and u.customer != "?") and not RANKING.search(q) \
            and re.search(r"\b(money|takings|taking|revenue|turnover|income|earn|earned|earnings|make|made|profit|profits|cash|how much did (?:i|we) sell)\b", q) \
            and not re.search(r"\b(spend|spent|invest|invested|loss|lose|lost|average|avg|margin|facebook|shopkeeper|direct|channel|compare|vs|versus)\b", q):
        rows, rev, prof, unk = _period_totals(b, window)
        if u.category:
            rows = [s for s in rows if str(b.by_id.get(s["device_id"], {}).get("category") or "").lower() == u.category]
            rev = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
            prof = sum((_profit_of(b, s) or Decimal("0")) for s in rows)
            unk = sum(1 for s in rows if _profit_of(b, s) is None)
        if not rows:
            return f"No sales {window[2]}, so nothing made yet."
        profit_first = re.search(r"\bprofit", q)
        if unk == len(rows):
            return (f"{window[2].capitalize()} you took {_gbp(rev)} from {len(rows)} sale{'s' if len(rows) != 1 else ''}. "
                    "Profit is unknown because no purchase price is recorded for "
                    + ("that item." if len(rows) == 1 else "those items."))
        main = (f"Your gross profit {window[2]} is {_gbp(prof)}, from {len(rows)} sale{'s' if len(rows) != 1 else ''} worth {_gbp(rev)}."
                if profit_first else
                f"{window[2].capitalize()} you took {_gbp(rev)} from {len(rows)} sale{'s' if len(rows) != 1 else ''}, gross profit {_gbp(prof)}.")
        if unk:
            main += f" ({unk} item{'s' if unk != 1 else ''} without a purchase price {'are' if unk != 1 else 'is'} not counted in profit.)"
        return main

    # Full stock list: "show all my stock", "stock list"
    if re.search(r"^(?:show|list|give|tell)(?: me)? (?:all |the |full |whole |complete )*(?:of )?(?:my |the )?(?:stock|inventory)\b|\b(?:full|whole|complete) (?:stock|inventory)\b|\bstock list\b|\beverything in stock\b|\bwhat (?:do|have) (?:i|we) (?:have|got)(?: in stock)?$", q) and not u.devices:
        items = cat_stock
        if not items:
            return "You have nothing in stock right now."
        cost = sum((_money(d.get("purchase_price")) or Decimal("0")) for d in items)
        return f"You have {len(items)} device{'s' if len(items) != 1 else ''} in stock ({_gbp(cost)} at cost): " + _list((_stock_line(d) for d in items), 15) + "."

    # Everything sold
    if re.search(r"\b(every|all|each)\b.*\bsold\b|\bsold (?:items|devices|phones|list)\b|\bsales (?:list|history)\b|\ball (?:my )?sales\b", q) and not u.devices and not window \
            and not re.search(r"\b(total|how much|how many|revenue|profit)\b", q):
        rows = b.sales
        if not rows:
            return "No sales are recorded yet."
        total = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
        return (f"All sales so far: {len(rows)} item{'s' if len(rows) != 1 else ''} for {_gbp(total)}. "
                + _list((f"{_device_name(b.by_id.get(s['device_id'], {}))} to {_customer_label(s)} for {_gbp(s.get('sale_price'))} ({_date_text(s.get('sold_at'))})" for s in rows), 15) + ".")

    # Missing information
    if re.search(r"\b(no|without|missing|not set|unknown|blank|empty)\b.*\b(location|place|shelf|storage)\b|\bnot (?:been )?(?:given|set|recorded) a (?:location|place)\b", q):
        missing = [d for d in stock if not _location_text(d)]
        if not missing:
            return "Every device in stock has a storage location. Nice and tidy."
        return f"{len(missing)} device{'s' if len(missing) != 1 else ''} in stock {'have' if len(missing) != 1 else 'has'} no storage location: " + _list((f"{_device_name(d, True)} (device {d['device_id']})" for d in missing), 10) + ". You can set them in Inventory."
    if re.search(r"\b(no|without|missing|not set)\b.*\b(price|asking)\b", q) and not re.search(r"\b(purchase|paid|cost)\b", q):
        missing = [d for d in stock if d.get("asking_price") is None]
        if not missing:
            return "Every device in stock has an asking price."
        return f"{len(missing)} device{'s' if len(missing) != 1 else ''} in stock {'have' if len(missing) != 1 else 'has'} no asking price: " + _list((f"{_device_name(d, True)} (device {d['device_id']})" for d in missing), 10) + "."
    if re.search(r"\b(no|without|missing)\b.*\b(purchase price|cost|paid)\b", q):
        missing = [d for d in b.devices if d.get("purchase_price") is None]
        if not missing:
            return "Every device has a purchase price recorded."
        return f"{len(missing)} device{'s' if len(missing) != 1 else ''} {'have' if len(missing) != 1 else 'has'} no purchase price: " + _list((f"{_device_name(d, True)} (device {d['device_id']})" for d in missing), 10) + "."
    if re.search(r"\b(no|without|missing)\b.*\bimei\b", q):
        missing = [d for d in stock if not d.get("imei")]
        if not missing:
            return "Every device in stock has an IMEI recorded."
        return f"{len(missing)} device{'s' if len(missing) != 1 else ''} in stock {'have' if len(missing) != 1 else 'has'} no IMEI: " + _list((f"{_device_name(d, True)} (device {d['device_id']})" for d in missing), 10) + "."

    # Losses
    if re.search(r"\b(loss|losses|lose|lost|lost money|at a loss|less than i paid|below cost)\b", q) and not re.search(r"\b(phone|device)s? (?:i )?lost\b", q):
        rows = [s for s in b.sales if window is None or _in_window(s.get("sold_at"), window)]
        losses = [(s, _profit_of(b, s)) for s in rows]
        losses = [(s, p) for s, p in losses if p is not None and p < 0]
        if not losses:
            return f"Good news: nothing was sold at a loss {label if window else 'so far'}."
        total = sum(-p for _, p in losses)
        return (f"{len(losses)} sale{'s' if len(losses) != 1 else ''} made a loss {label if window else 'so far'}, {_gbp(total)} in total: "
                + _list(f"{_device_name(b.by_id.get(s['device_id'], {}), True)}: sold {_gbp(s.get('sale_price'))}, paid {_gbp(b.by_id[s['device_id']].get('purchase_price'))}, lost {_gbp(-p)}" for s, p in losses) + ".")

    # Price filters on stock: "phones under 600", "anything over £500"
    amounts = _amounts(q_raw)
    lo = hi = None
    if amounts:
        if re.search(r"\bbetween\b", q) and len(amounts) >= 2:
            lo, hi = min(amounts[:2]), max(amounts[:2])
        elif re.search(r"\b(under|below|less than|cheaper than|up ?to|max|maximum|within|budget)\b", q):
            hi = amounts[0]
        elif re.search(r"\b(over|above|more than|at least|min|minimum|expensive than)\b", q):
            lo = amounts[0]
        elif re.search(r"\b(around|about|for|near)\b", q) and re.search(r"\b(sell|stock|have|got|phone|phones|anything|something|device)\b", q) \
                and not re.search(r"\b(sold|bought|paid)\b", q):
            lo, hi = amounts[0] * Decimal("0.85"), amounts[0] * Decimal("1.15")
    if lo is not None or hi is not None:
        hits = [d for d in cat_stock if _price(d) is not None and (lo is None or _price(d) >= lo) and (hi is None or _price(d) <= hi)]
        hits.sort(key=_price)
        rng = (f"between {_gbp(lo)} and {_gbp(hi)}" if lo is not None and hi is not None
               else f"up to {_gbp(hi)}" if hi is not None else f"from {_gbp(lo)} up")
        if not hits:
            return f"Nothing in stock is priced {rng}."
        return f"In stock and priced {rng} ({len(hits)}): " + _list((_stock_line(d) for d in hits), 10) + ". Prices are asking prices (or what you paid if no asking price is set)."

    # Cheapest / most expensive / newest / oldest in stock
    if re.search(r"\b(cheapest|lowest price|least expensive|cheaper)\b", q) and not re.search(r"\b(sold|sale)\b", q):
        priced = sorted((d for d in cat_stock if _price(d) is not None), key=_price)
        if not priced:
            return "Nothing in stock has a price recorded."
        d = priced[0]
        return f"The cheapest in stock is {_stock_line(d)}."
    if re.search(r"\b(most expensive|priciest|highest price|dearest|costliest)\b", q) and not re.search(r"\b(sold|sale)\b", q):
        priced = sorted((d for d in cat_stock if _price(d) is not None), key=_price, reverse=True)
        if not priced:
            return "Nothing in stock has a price recorded."
        return f"The most expensive in stock is {_stock_line(priced[0])}."
    if re.search(r"\b(newest|latest|most recent|recently added|just added|new)\b.*\b(stock|phone|device|added|arrival|item)s?\b|\bnew arrivals?\b", q) \
            and not re.search(r"\b(sold|sale|sales|customer|buyer|invoice)\b", q):
        recent = sorted(cat_stock, key=lambda d: (_day(d.get("created_at")) or date.min, d["device_id"]), reverse=True)
        if not recent:
            return "You have nothing in stock right now."
        return "Newest in stock: " + _list((f"{_stock_line(d, price=False)}, added {_date_text(d.get('created_at'))}" for d in recent[:5])) + "."

    # Stock bought / spending
    bought_q = re.search(r"\bwhat (?:did|have) (?:i|we) (?:buy|bought|add|added|purchase|purchased|get|got)\b|\b(?:stock|phones?|devices?) (?:i |we )?(?:bought|added|purchased)\b|\bwhat (?:stock|phones?|devices?) did (?:i|we) (?:buy|add|get)\b|\bnew stock\b", q)
    spend_q = re.search(r"\b(spend|spent|spending|invest|invested|investment|outlay)\b", q) or re.search(r"\bhow much\b.*\b(?:on|for) (?:stock|buying)\b", q)
    if (bought_q or spend_q) and not u.customer and not u.devices:
        added = [d for d in b.devices if window is None or _in_window(d.get("created_at"), window)]
        cost = sum((_money(d.get("purchase_price")) or Decimal("0")) for d in added)
        nocost = sum(1 for d in added if d.get("purchase_price") is None)
        if spend_q and not window and re.search(r"\b(invest|invested|investment|tied|sitting)\b", q):
            stock_cost = sum((_money(d.get("purchase_price")) or Decimal("0")) for d in stock)
            all_cost = sum((_money(d.get("purchase_price")) or Decimal("0")) for d in b.devices)
            return (f"Right now {_gbp(stock_cost)} is invested in the {len(stock)} device{'s' if len(stock) != 1 else ''} you have in stock. "
                    f"In total you've spent {_gbp(all_cost)} buying {len(b.devices)} device{'s' if len(b.devices) != 1 else ''}.")
        when = label if window else "so far"
        if not added:
            return f"You haven't added any stock {when}."
        text = f"You added {len(added)} device{'s' if len(added) != 1 else ''} {when} and spent {_gbp(cost)} on them"
        if nocost:
            text += f" ({nocost} without a purchase price)"
        if bought_q or len(added) <= 8:
            text += ": " + _list((f"{_device_name(d, True)} for {_gbp(d['purchase_price']) if d.get('purchase_price') is not None else 'no price'} ({_date_text(d.get('created_at'))})" for d in sorted(added, key=lambda d: _day(d.get('created_at')) or date.min, reverse=True)), 8)
        return text + "."

    # Since last sale
    if re.search(r"\b(how long|how many days|days?) since\b.*\b(sale|sold|sell)\b|\bwhen did i last sell\b", q) and b.sales:
        last = b.sales[0]
        days = (today - (_day(last.get("sold_at")) or today)).days
        ago = "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
        return (f"Your last sale was {ago}: {_device_name(b.by_id.get(last['device_id'], {}), True)} to "
                f"{_customer_label(last)} for {_gbp(last.get('sale_price'))}.")

    # Best / worst day, week, month
    m = re.search(r"\b(best|busiest|top|highest|biggest|worst|slowest|quietest|lowest)\b.*\b(day|week|month)\b|\b(day|week|month)\b.*\b(best|most sales|most profit)\b", q)
    if m and b.sales:
        unit = re.search(r"\b(day|week|month)\b", q).group(1)
        worst = re.search(r"\b(worst|slowest|quietest|lowest)\b", q)
        by_profit = re.search(r"\bprofit", q)
        groups = {}
        for s in b.sales:
            day = _day(s.get("sold_at"))
            if not day:
                continue
            key = day if unit == "day" else (day - timedelta(days=day.weekday())) if unit == "week" else day.replace(day=1)
            g = groups.setdefault(key, [Decimal("0"), Decimal("0"), 0])
            g[0] += _money(s.get("sale_price")) or Decimal("0")
            g[1] += _profit_of(b, s) or Decimal("0")
            g[2] += 1
        idx = 1 if by_profit else 0
        key, (rev, prof, n) = (min if worst else max)(groups.items(), key=lambda kv: kv[1][idx])
        name = (_date_text(key) if unit == "day" else f"the week of {_date_text(key)}" if unit == "week" else key.strftime("%B %Y"))
        word = "worst" if worst else "best"
        return (f"Your {word} {unit} {'by profit ' if by_profit else ''}was {name}: {n} item{'s' if n != 1 else ''} sold for {_gbp(rev)}, "
                f"gross profit {_gbp(prof)}." + (" (Only days with sales are counted.)" if worst else ""))

    # Averages and margin
    if re.search(r"\b(average|avg|typical|mean)\b", q) or re.search(r"\b(margin|markup|mark up)\b", q):
        rows, revenue, profit, unknown = _period_totals(b, window)
        if u.devices:
            ids = {d["device_id"] for d in u.devices}
            rows = [s for s in rows if s["device_id"] in ids]
            revenue = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
            profit = sum((_profit_of(b, s) or Decimal("0")) for s in rows)
            unknown = sum(1 for s in rows if _profit_of(b, s) is None)
        if not rows:
            return f"No sales {label if window else 'recorded yet'}, so there's nothing to average."
        known = len(rows) - unknown
        cost = revenue - profit if not unknown else sum(((_money(s.get("sale_price")) or 0) - (_profit_of(b, s) or 0)) for s in rows if _profit_of(b, s) is not None)
        known_rev = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows if _profit_of(b, s) is not None)
        parts = [f"Across {len(rows)} sale{'s' if len(rows) != 1 else ''} {label if window else 'so far'}: average selling price {_gbp(revenue / len(rows))}"]
        if known:
            parts.append(f"average profit {_gbp(profit / known)} per item")
            if known_rev:
                parts.append(f"margin {(profit / known_rev * 100):.0f}% of the selling price")
        text = ", ".join(parts) + "."
        if unknown:
            text += f" {unknown} item{'s' if unknown != 1 else ''} without a purchase price {'are' if unknown != 1 else 'is'} left out of the profit figures."
        stock_priced = [d for d in stock if _price(d) is not None]
        if re.search(r"\bstock\b", q) and stock_priced:
            text += f" Average price of stock on hand: {_gbp(sum(_price(d) for d in stock_priced) / len(stock_priced))}."
        return text

    # Brand / model ranking of sales
    if re.search(r"\b(brand|brands|makes|manufacturer)\b", q) and re.search(r"\b(sell|sells|sold|selling|best|most|top|popular|profit)\b", q):
        groups = {}
        for s in b.sales if window is None else [s for s in b.sales if _in_window(s.get("sold_at"), window)]:
            brand = str(b.by_id.get(s["device_id"], {}).get("brand") or "Unknown")
            g = groups.setdefault(brand, [0, Decimal("0"), Decimal("0")])
            g[0] += 1
            g[1] += _money(s.get("sale_price")) or Decimal("0")
            g[2] += _profit_of(b, s) or Decimal("0")
        if not groups:
            return f"No sales {label if window else 'recorded yet'}."
        key = 2 if re.search(r"\bprofit", q) else 0
        ranked = sorted(groups.items(), key=lambda kv: (kv[1][key], kv[1][1]), reverse=True)
        return (f"Sales by brand {label if window else 'so far'}: "
                + _list(f"{name}: {n} sold, {_gbp(rev)}, profit {_gbp(prof)}" for name, (n, rev, prof) in ranked)
                + f". {ranked[0][0]} is top.")

    # Customer ranking and counts
    if re.search(r"\bwho (?:buys|bought|spends|spent|purchases) (?:the )?most\b|\b(top|best|biggest|main|regular|loyal) (?:customer|buyer|client)s?\b|\bmost (?:loyal|regular)\b", q):
        groups = {}
        for s in b.sales if window is None else [s for s in b.sales if _in_window(s.get("sold_at"), window)]:
            g = groups.setdefault(_customer_label(s), [0, Decimal("0")])
            g[0] += 1
            g[1] += _money(s.get("sale_price")) or Decimal("0")
        if not groups:
            return f"No sales {label if window else 'recorded yet'}."
        by_count = re.search(r"\b(buys|bought|regular|loyal|times|often)\b", q) and not re.search(r"\b(spend|spent|money)\b", q)
        ranked = sorted(groups.items(), key=lambda kv: (kv[1][0], kv[1][1]) if by_count else (kv[1][1], kv[1][0]), reverse=True)
        top, (n, total) = ranked[0]
        text = f"{top} is your top customer {label if window else 'so far'}: {n} item{'s' if n != 1 else ''}, {_gbp(total)}."
        if len(ranked) > 1:
            text += " Next: " + _list((f"{name} ({c} item{'s' if c != 1 else ''}, {_gbp(t)})" for name, (c, t) in ranked[1:4])) + "."
        return text
    if re.search(r"\bhow many (?:customers|buyers|clients)\b|\bnumber of customers\b", q):
        rows = [s for s in b.sales if window is None or _in_window(s.get("sold_at"), window)]
        names = {_customer_label(s) for s in rows}
        return f"You've sold to {len(names)} different customer{'s' if len(names) != 1 else ''} {label if window else 'so far'}" + (": " + ", ".join(sorted(names)[:10]) if names else "") + "."

    # Compare two periods
    if re.search(r"\b(compare|comparison|vs|versus|against|compared)\b", q) or re.search(r"\b(this|last) (week|month|year)\b.*\b(and|or|to|with)\b.*\b(this|last|previous) (week|month|year)\b", q):
        pieces = re.split(r"\b(?:and|vs|versus|against|with|to|compared)\b", q)
        wins = []
        for piece in pieces:
            w = _window(piece)
            if w and w not in wins:
                wins.append(w)
        if len(wins) == 1:
            w = wins[0]
            length = w[1] - w[0]
            prev = (w[0] - length, w[0], "the period before")
            if w[2] == "this month":
                start = (w[0] - timedelta(days=1)).replace(day=1)
                prev = (start, w[0], "last month")
            elif w[2] == "this week":
                prev = (w[0] - timedelta(days=7), w[0], "last week")
            wins.append(prev)
        if len(wins) >= 2:
            lines = []
            totals = []
            for w in wins[:2]:
                rows, rev, prof, _ = _period_totals(b, w)
                totals.append((rev, prof))
                lines.append(f"{w[2].capitalize()}: {len(rows)} sold, {_gbp(rev)} revenue, {_gbp(prof)} profit")
            diff = totals[0][0] - totals[1][0]
            trend = (f"{wins[0][2].capitalize()} is up {_gbp(diff)} in revenue." if diff > 0 else
                     f"{wins[0][2].capitalize()} is down {_gbp(-diff)} in revenue." if diff < 0 else "Revenue is the same.")
            return ". ".join(lines) + ". " + trend

    # Business summary
    if re.search(r"\b(summary|summarise|summarize|overview|report|update|briefing|round ?up|recap|snapshot)\b|\bhow(?:'s| is| are)? (?:my |the )?(?:business|things|sales|shop|it going|we doing|i doing)\b|\bhow am i doing\b|\bwhat(?:'s| is) (?:new|happening|going on)\b|\bany news\b", q):
        w_today = (today, today + timedelta(days=1), "today")
        w_week = (today - timedelta(days=today.weekday()), today + timedelta(days=1), "this week")
        w_month = (today.replace(day=1), today + timedelta(days=1), "this month")
        if window:
            rows, rev, prof, unk = _period_totals(b, window)
            text = f"{window[2].capitalize()}: {len(rows)} sold for {_gbp(rev)}, gross profit {_gbp(prof)}."
        else:
            parts = []
            for w in (w_today, w_week, w_month):
                rows, rev, prof, unk = _period_totals(b, w)
                parts.append(f"{w[2].capitalize()}: {len(rows)} sold, {_gbp(rev)}, profit {_gbp(prof)}")
            text = ". ".join(parts) + "."
        stock_cost = sum((_money(d.get("purchase_price")) or Decimal("0")) for d in stock)
        text += f" In stock: {len(stock)} device{'s' if len(stock) != 1 else ''} worth {_gbp(stock_cost)} at cost."
        oldest = sorted(stock, key=lambda d: _day(d.get("created_at")) or today)
        if oldest and _day(oldest[0].get("created_at")) and (today - _day(oldest[0].get("created_at"))).days >= 30:
            d = oldest[0]
            text += f" Oldest stock: {_device_name(d)} ({(today - _day(d.get('created_at'))).days} days)."
        noloc = sum(1 for d in stock if not _location_text(d))
        if noloc:
            text += f" {noloc} device{'s' if noloc != 1 else ''} in stock {'have' if noloc != 1 else 'has'} no storage location yet."
        if b.sales:
            last = b.sales[0]
            text += f" Last sale: {_device_name(b.by_id.get(last['device_id'], {}))} to {_customer_label(last)} on {_date_text(last.get('sold_at'))}."
        return text

    # Totals that older handlers word as a device list
    if re.search(r"\b(total|all) (?:my )?sales\b|\bmy total sales\b|\bsales total\b|\btotal revenue\b", q) and not u.devices:
        rows, rev, prof, unk = _period_totals(b, window)
        if not rows:
            return f"No sales {label if window else 'recorded yet'}."
        text = f"Total sales {label if window else 'so far'}: {len(rows)} item{'s' if len(rows) != 1 else ''} for {_gbp(rev)}, gross profit {_gbp(prof)}."
        if unk:
            text += f" ({unk} without a purchase price not counted in profit.)"
        return text

    # Customer purchase count: "how many times has ali bought"
    if u.customer and u.customer != "?" and re.search(r"\bhow many (?:times|purchases|items|phones|devices)\b|\bhow often\b", q):
        rows = u.customer_sales
        sales_n = len({s["sale_id"] for s in rows})
        total = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
        return f"{u.customer} has bought from you {sales_n} time{'s' if sales_n != 1 else ''} ({len(rows)} item{'s' if len(rows) != 1 else ''}, {_gbp(total)} in total)."
    return None
