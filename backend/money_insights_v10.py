"""RecallTech V10: profit per model, custom date ranges, time-filtered rankings.

Fills only the gaps the earlier handlers decline:
  * custom ranges   "profit in October", "revenue since 1 November",
                    "sales between 1 and 15 November", "last 30 days",
                    "this quarter"
  * one model       "profit on the iPhone 16 Pro" (V2 can only filter by
                    brand, which would include every iPhone)
  * profit ranking  "most profitable phone", "lowest margin"
  * rankings for a period  "best selling this month",
                           "top customer in October"
Everything else returns None so V2/V6 keep answering as before.

Read-only and mode-scoped: uses the existing get_assistant_records reader,
no SQL, no writes, nothing sent to an external service.
"""

import re
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from device_followups_v9 import device_phrase, device_words_from

LONDON = ZoneInfo("Europe/London")

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7,
    "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12,
    "dec": 12,
}
_MONTH = r"(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")"

# Words that only name a brand or a type of device. A question containing
# only these ("profit on iphones") is left to V2, which filters by brand.
GENERIC = {
    "apple", "samsung", "iphone", "iphones", "ipad", "ipads", "galaxy",
    "google", "pixel", "phone", "phones", "tablet", "tablets", "laptop",
    "laptops", "macbook", "black", "white", "blue", "green", "silver",
    "gold", "purple", "pink", "red", "grey", "gray", "titanium", "device",
}

_MONEY = re.compile(
    r"\b(?:profit|profits|revenue|turnover|earnings|takings|margin|margins|"
    r"sales total|total sales|sales of|how much (?:money )?(?:did|have|do) (?:i|we) "
    r"(?:make|made|earn|earned|take)|made (?:me )?(?:on|from)|"
    r"how many\b.*\b(?:sold|sell))\b"
)
_SALES_WORD = re.compile(r"\bsales\b")
# With a date range, any sales wording is clearly about sales totals:
# "sale between 21 and 22 oct", "what did I sell since 1 Nov", "sold in October".
_SALES_ANY = re.compile(r"\b(?:sales?|sold|sell|selling)\b")
_PROFIT_RANK = re.compile(
    r"\b(?:most|least|more|less|highest|lowest|best|worst|biggest|smallest)\s+"
    r"(?:profitable|profit|margins?)\b|"
    r"\bwhich\b.*\bmade (?:me )?(?:the )?most (?:money|profit)\b"
)
_TOP_SELLING = re.compile(
    r"\b(?:best[ -]?selling|top[ -]?selling|most sold|most popular|sold the most|"
    r"sells? the most|popular products?)\b"
)
_TOP_CUSTOMER = re.compile(
    r"\b(?:top|best|biggest|highest|most)\b.*\b(?:customers?|buyers?|shopkeepers?)\b|"
    r"\b(?:customers?|buyers?|shopkeepers?)\b.*\b(?:most|highest|biggest)\b"
)
_STANDARD_PERIOD = re.compile(
    r"\b(?:today|yesterday|this week|last week|this month|last month|previous month|"
    r"this year|last year)\b"
)


# -----------------------------------
# Dates
# -----------------------------------

def _year_for(month, today, explicit_year=None):
    """'October' said in November means this year; said in January, last year."""
    if explicit_year:
        return explicit_year
    return today.year if month <= today.month else today.year - 1


def _parse_date(text, today, default_month=None, default_year=None):
    """'1 november', '1st nov 2026', 'november 1', '1/11', '1/11/2026', '2026-11-01'."""
    text = text.strip().lower().replace(",", " ")
    text = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"\s+", " ", text)

    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?", text)
    if m:  # UK order: day/month
        year = int(m[3]) if m[3] else None
        if year and year < 100:
            year += 2000
        month = int(m[2])
        return date(_year_for(month, today, year), month, int(m[1]))
    m = re.fullmatch(rf"(\d{{1,2}}) ({_MONTH})(?: (\d{{4}}))?", text)
    if m:
        month = MONTHS[m[2]]
        return date(_year_for(month, today, int(m[3]) if m[3] else None), month, int(m[1]))
    m = re.fullmatch(rf"({_MONTH}) (\d{{1,2}})(?: (\d{{4}}))?", text)
    if m:
        month = MONTHS[m[1]]
        return date(_year_for(month, today, int(m[3]) if m[3] else None), month, int(m[2]))
    m = re.fullmatch(r"(\d{1,2})", text)
    if m and default_month:  # "between 1 and 15 november": first part has no month
        return date(default_year, default_month, int(m[1]))
    return None


def _fmt(day):
    return f"{day.day} {day.strftime('%B %Y')}"


_DATE = rf"(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}[/.]\d{{1,2}}(?:[/.]\d{{2,4}})?|" \
        rf"\d{{1,2}}(?:st|nd|rd|th)? {_MONTH}(?: \d{{4}})?|{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?(?: \d{{4}})?)"


def date_window(question, today=None):
    """Return (start, end_exclusive, label, is_custom) or None if no period was said.

    is_custom is True for ranges the older handlers cannot answer.
    """
    q = " ".join(str(question or "").lower().split())
    today = today or datetime.now(LONDON).date()

    # between X and Y / from X to Y
    m = re.search(rf"\b(?:between|from) (\d{{1,2}}(?:st|nd|rd|th)?|{_DATE}) (?:and|to|until|till|-) ({_DATE})\b", q)
    if m:
        end_day = _parse_date(m[2], today)
        if end_day:
            start_day = _parse_date(m[1], today, end_day.month, end_day.year)
            if start_day and start_day <= end_day:
                if (start_day.month, start_day.year) == (end_day.month, end_day.year):
                    label = f"between {start_day.day} and {_fmt(end_day)}"
                else:
                    label = f"between {_fmt(start_day)} and {_fmt(end_day)}"
                return start_day, end_day + timedelta(days=1), label, True
    m = re.search(rf"\bsince ({_DATE})\b", q)
    if m and (day := _parse_date(m[1], today)):
        return day, today + timedelta(days=1), f"since {_fmt(day)}", True
    m = re.search(rf"\b(?:before|until|up to) ({_DATE})\b", q)
    if m and (day := _parse_date(m[1], today)):
        return date(1900, 1, 1), day, f"before {_fmt(day)}", True
    m = re.search(rf"\bafter ({_DATE})\b", q)
    if m and (day := _parse_date(m[1], today)):
        return day + timedelta(days=1), today + timedelta(days=1), f"after {_fmt(day)}", True
    m = re.search(rf"\bon ({_DATE})\b", q)
    if m and (day := _parse_date(m[1], today)):
        return day, day + timedelta(days=1), f"on {_fmt(day)}", True

    m = re.search(r"\b(?:last|past|previous) (\d{1,3}) (days?|weeks?|months?)\b", q)
    if m:
        n, unit = int(m[1]), m[2]
        days = n * (1 if unit.startswith("day") else 7 if unit.startswith("week") else 30)
        return today - timedelta(days=days - 1), today + timedelta(days=1), f"in the last {n} {unit}", True

    quarter = (today.month - 1) // 3
    if re.search(r"\bthis quarter\b", q):
        start = date(today.year, quarter * 3 + 1, 1)
        return start, _add_months(start, 3), "this quarter", True
    if re.search(r"\b(?:last|previous) quarter\b", q):
        start = _add_months(date(today.year, quarter * 3 + 1, 1), -3)
        return start, _add_months(start, 3), "last quarter", True

    # "in October", "October 2026", "for october"
    m = re.search(rf"\b(?:in |for |during |of )?({_MONTH})(?: (\d{{4}}))?\b", q)
    if m and not re.search(rf"\b{m[1]} \d{{1,2}}\b", q):
        month = MONTHS[m[1]]
        # "may" is also an ordinary word; only accept it after in/for/during.
        if m[1] != "may" or re.search(r"\b(?:in|for|during|of) may\b", q):
            year = _year_for(month, today, int(m[2]) if m[2] else None)
            start = date(year, month, 1)
            return start, _add_months(start, 1), f"in {start.strftime('%B %Y')}", True

    # Standard periods (already supported by V2 for totals; needed here when
    # combined with a model, a profit ranking or a ranking).
    if re.search(r"\byesterday\b", q):
        return today - timedelta(days=1), today, "yesterday", False
    if re.search(r"\btoday\b", q):
        return today, today + timedelta(days=1), "today", False
    week = today - timedelta(days=today.weekday())
    if re.search(r"\blast week\b", q):
        return week - timedelta(days=7), week, "last week", False
    if re.search(r"\bthis week\b", q):
        return week, week + timedelta(days=7), "this week", False
    month_start = today.replace(day=1)
    if re.search(r"\b(?:last|previous) month\b", q):
        start = _add_months(month_start, -1)
        return start, month_start, "last month", False
    if re.search(r"\bthis month\b", q):
        return month_start, _add_months(month_start, 1), "this month", False
    if re.search(r"\blast year\b", q):
        return date(today.year - 1, 1, 1), date(today.year, 1, 1), "last year", False
    if re.search(r"\bthis year\b", q):
        return date(today.year, 1, 1), date(today.year + 1, 1, 1), "this year", False
    return None


def _add_months(day, months):
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _sale_day(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=LONDON)
        return value.astimezone(LONDON).date()
    if isinstance(value, date):
        return value
    return None


# -----------------------------------
# Helpers
# -----------------------------------

def _money(value):
    try:
        if value is None or str(value).strip() == "":
            return None
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _gbp(amount):
    sign = "-" if amount < 0 else ""
    return f"{sign}£{abs(amount):,.2f}"


def _name(device):
    return " ".join(str(device.get(x) or "").strip() for x in ("brand", "model")).strip() or "Unnamed product"


def _norm(text):
    text = str(text or "").lower()
    text = re.sub(r"(\d+)\s*(gb|tb)\b", r"\1\2", text)
    return re.findall(r"[a-z0-9]+", text)


def _device_tokens(device):
    return set(_norm(" ".join(str(device.get(f) or "") for f in ("brand", "model", "colour", "storage_capacity"))))


def _specific_model(question, device_words):
    """'profit on the iphone 16 pro' -> ['iphone', '16', 'pro']; brand-only -> []."""
    q = re.sub(rf"\b{_MONTH}\b|\b\d{{4}}\b", " ", question.lower())  # dates aren't models
    q = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)?\b(?=\s+(?:and|to|until|-)\b)", " ", q)
    phrase, _first, _indexes = device_phrase(q, device_words)
    tokens = phrase.split()
    if not tokens or all(t in GENERIC for t in tokens):
        return []
    return tokens


def _select_devices(tokens, devices):
    """Devices matching every token, preferring the exact model over e.g. 'Pro Max'."""
    wanted = set(tokens) | {t[:-1] for t in tokens if t.endswith("s")}
    matches = [d for d in devices if all(
        t in _device_tokens(d) or (t.endswith("s") and t[:-1] in _device_tokens(d)) for t in tokens)]
    exact = [d for d in matches if set(_norm(d.get("model"))) <= wanted]
    return exact or matches


def _label(record_type):
    return "Demo" if record_type == "test" else "Real"


# -----------------------------------
# Main entry
# -----------------------------------

def answer_money_insight(question, record_type, get_records, today=None):
    """Return {"answer": ...} for the gaps described above, otherwise None."""
    q = " ".join(str(question or "").lower().split())
    profit_rank = bool(_PROFIT_RANK.search(q))
    top_selling = bool(_TOP_SELLING.search(q))
    top_customer = bool(_TOP_CUSTOMER.search(q))
    money = bool(_MONEY.search(q))
    if not (profit_rank or top_selling or top_customer or money or _SALES_ANY.search(q)):
        return None

    window = date_window(q, today)
    custom_range = bool(window and window[3])

    data = get_records(record_type=record_type)
    devices = {d["device_id"]: d for d in data["devices"]}
    model_tokens = _specific_model(q, device_words_from(data["devices"]))

    owns = (
        profit_rank
        or ((top_selling or top_customer) and window is not None)
        or ((money or _SALES_ANY.search(q)) and custom_range)
        # with only a model, "sales" must be said: "is the s24 sold?" stays a stock question
        or ((money or _SALES_WORD.search(q)) and model_tokens)
    )
    if not owns:
        return None  # V2 / V6 answer it exactly as before

    channel = next((c for c in ("facebook", "shopkeeper", "direct") if re.search(rf"\b{c}s?\b", q)), None)
    category = next((c for c in ("phone", "tablet", "laptop") if re.search(rf"\b{c}s?\b", q)), None)

    chosen = list(devices.values())
    scope_parts = []
    if model_tokens:
        chosen = _select_devices(model_tokens, chosen)
        if not chosen:
            return {"answer": f"I couldn't find {' '.join(model_tokens)} in your {_label(record_type)} records."}
        names = sorted({_name(d) for d in chosen})
        scope_parts.append(names[0] if len(names) == 1 else " / ".join(names[:3]))
    elif category:
        chosen = [d for d in chosen if str(d.get("category") or "").lower() == category]
        scope_parts.append(f"{category}s")
    chosen_ids = {d["device_id"] for d in chosen}

    sales = []
    for sale in data["sales"]:
        if sale.get("sale_status") != "completed" or sale.get("device_id") not in chosen_ids:
            continue
        if channel and sale.get("sale_channel") != channel:
            continue
        if window:
            day = _sale_day(sale.get("sold_at"))
            if day is None or not (window[0] <= day < window[1]):
                continue
        sales.append(sale)
    period = window[2] if window else "for all recorded time"
    scope = f"{_label(record_type)} sales {period}" + (f" for {' '.join(scope_parts)}" if scope_parts else "")
    if channel:
        scope += f" via {channel.title()}"

    if not sales:
        return {"answer": f"{scope}: no completed sales were found."}

    if profit_rank:
        return {"answer": _profit_ranking(q, scope, sales, devices)}
    if top_customer:
        return {"answer": _customer_ranking(scope, sales)}
    if top_selling:
        return {"answer": _selling_ranking(scope, sales, devices)}
    return {"answer": _totals(q, scope, sales, devices)}


def _totals(q, scope, sales, devices):
    revenue = sum((_money(s.get("sale_price")) or Decimal("0") for s in sales), Decimal("0"))
    profit, missing = Decimal("0"), 0
    for s in sales:
        cost = _money(devices[s["device_id"]].get("purchase_price"))
        price = _money(s.get("sale_price"))
        if cost is None or price is None:
            missing += 1
        else:
            profit += price - cost
    units = len(sales)
    transactions = len({s.get("sale_id") for s in sales})
    if missing == units:
        profit_text = "gross profit unknown, because no purchase cost is recorded for the sold items"
    else:
        profit_text = (
        f"gross profit {_gbp(profit)}"
        + (f" on items with known costs ({missing} sold item(s) have no purchase cost, so the full profit is unknown)"
           if missing else "")
    )
    if re.search(r"\b(?:what|which)\b.*\b(?:sell|sold)\b", q):
        names = defaultdict(int)
        for sale in sales:
            names[_name(devices[sale["device_id"]])] += 1
        listed = [f"{n} x {name}" if n > 1 else name for name, n in list(names.items())[:6]]
        more = f" and {len(names) - 6} more" if len(names) > 6 else ""
        return (f"{scope}: you sold {units} {'item' if units == 1 else 'items'} - "
                + "; ".join(listed) + more
                + f". Total {_gbp(revenue)} revenue; {profit_text}.")
    if re.search(r"\bhow many\b", q):
        return (f"{scope}: {units} {'item' if units == 1 else 'items'} sold across "
                f"{transactions} completed {'sale' if transactions == 1 else 'sales'}, "
                f"{_gbp(revenue)} revenue.")
    if re.search(r"\b(?:profit|profits|margin|margins|make|made|earn|earned)\b", q):
        if missing == units:
            return (f"{scope}: {_gbp(revenue)} revenue from {units} sold "
                    f"{'item' if units == 1 else 'items'}, but the profit is unknown because no "
                    "purchase cost is recorded. Add the purchase price in Inventory to see profit.")
        margin = f" ({profit / revenue * 100:.0f}% of revenue)" if revenue and not missing else ""
        return (f"{scope}: {profit_text}{margin} from {_gbp(revenue)} revenue and {units} sold "
                f"{'item' if units == 1 else 'items'}. This excludes other expenses and taxes.")
    return (f"{scope}: {_gbp(revenue)} revenue from {transactions} completed "
            f"{'sale' if transactions == 1 else 'sales'} and {units} sold "
            f"{'item' if units == 1 else 'items'}; {profit_text}. Revenue is not profit.")


def _profit_ranking(q, scope, sales, devices):
    groups = defaultdict(lambda: {"profit": Decimal("0"), "revenue": Decimal("0"), "units": 0})
    missing = 0
    for s in sales:
        device = devices[s["device_id"]]
        cost, price = _money(device.get("purchase_price")), _money(s.get("sale_price"))
        if cost is None or price is None:
            missing += 1
            continue
        g = groups[_name(device)]
        g["profit"] += price - cost
        g["revenue"] += price
        g["units"] += 1
    if not groups:
        return f"{scope}: none of the sold items have a purchase cost recorded, so profit can't be ranked."

    by_margin = bool(re.search(r"\bmargins?\b", q))
    lowest = bool(re.search(r"\b(?:least|less|lowest|worst|smallest)\b", q))

    def key(item):
        g = item[1]
        return (g["profit"] / g["revenue"]) if by_margin and g["revenue"] else g["profit"]

    ranked = sorted(groups.items(), key=key, reverse=not lowest)
    parts = []
    for name, g in ranked[:3]:
        margin = f", {g['profit'] / g['revenue'] * 100:.0f}% margin" if g["revenue"] else ""
        parts.append(f"{name}: {_gbp(g['profit'])} profit from {g['units']} sold{margin}")
    heading = ("lowest" if lowest else "highest") + (" margin" if by_margin else " profit")
    answer = f"{scope}, {heading} first: " + "; ".join(parts) + "."
    if missing:
        answer += f" {missing} sold item(s) have no purchase cost and are left out."
    return answer + " Gross profit, before other expenses and taxes."


def _selling_ranking(scope, sales, devices):
    groups = defaultdict(lambda: {"units": 0, "revenue": Decimal("0")})
    for s in sales:
        g = groups[_name(devices[s["device_id"]])]
        g["units"] += 1
        g["revenue"] += _money(s.get("sale_price")) or Decimal("0")
    ranked = sorted(groups.items(), key=lambda i: (i[1]["units"], i[1]["revenue"]), reverse=True)
    parts = [f"{name}: {g['units']} sold, {_gbp(g['revenue'])}" for name, g in ranked[:3]]
    return f"{scope}, best selling first: " + "; ".join(parts) + "."


def _customer_ranking(scope, sales):
    groups = defaultdict(lambda: {"units": 0, "revenue": Decimal("0")})
    for s in sales:
        buyer = s.get("shop_name") or s.get("customer_name")
        if not buyer:
            continue
        g = groups[buyer]
        g["units"] += 1
        g["revenue"] += _money(s.get("sale_price")) or Decimal("0")
    if not groups:
        return f"{scope}: no buyer names are recorded for these sales."
    ranked = sorted(groups.items(), key=lambda i: (i[1]["revenue"], i[1]["units"]), reverse=True)
    parts = [f"{name}: {_gbp(g['revenue'])} from {g['units']} item(s)" for name, g in ranked[:3]]
    return f"{scope}, top customers by revenue: " + "; ".join(parts) + ". Revenue is not profit."


def stock_value_wording(question):
    """V6 answers stock value for 'investment'/'worth'; also accept everyday wording.

    "how much money is invested in my stock" / "money tied up in stock" /
    "what did my stock cost me" -> "... - stock value", which V6 recognises.
    """
    q = str(question or "")
    if re.search(r"\b(?:stock|inventory)\b", q, re.I) and re.search(
            r"\b(?:invested|tied up|sunk|spent on|cost me)\b", q, re.I):
        return f"{q} - stock value"
    return question
