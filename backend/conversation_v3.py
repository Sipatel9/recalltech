"""Conservative, read-only RecallTech conversation interpretation.

No customer records are sent to an external model. The client sends at most the
prior *question*, not a previous answer or private database record. An explicit
new topic always overrides follow-up handling.
"""
import re

PERIOD = r'(?:today|yesterday|this week|last week|this month|last month|this year|last year|all time)'
CHANNEL = r'(?:facebook|shopkeeper|direct|other)'


def is_finance(q):
    return bool(re.search(r'\b(revenue|turnover|profit|sold|sales|earnings|transactions|orders)\b', q, re.I))


def resolve_followup(question: str, previous_question: str | None):
    q = question.strip()
    prev = (previous_question or '').strip()
    if not prev or not is_finance(prev):
        return q
    # Only clear follow-up forms. A full new question is handled as written.
    m = re.fullmatch(r'(?:and\s+)?(?:what|how)\s+about\s+(' + PERIOD + r'|' + CHANNEL + r')\s*[?.!]*', q, re.I)
    if not m:
        m = re.fullmatch(r'(?:and\s+)?(' + PERIOD + r'|' + CHANNEL + r')\s*[?.!]*', q, re.I)
    if not m:
        return q
    replacement = m.group(1).lower()
    base = re.sub(r'[?.!]+$', '', prev)
    if re.fullmatch(PERIOD, replacement):
        # Replace any previous period; do not silently merge two windows.
        base = re.sub(r'\b' + PERIOD + r'\b', '', base, flags=re.I)
    else:
        base = re.sub(r'\b' + CHANNEL + r'\b', '', base, flags=re.I)
        # Remove stale phrases such as "from Facebook sales" only when safe.
    base = re.sub(r'\s+', ' ', base).strip()
    return f'{base} {replacement}?'


def answer_inventory(question, record_type, get_records):
    """Read-only answers for clear count/status inventory questions.

    Deliberately returns None for locations, histories, sales and fuzzy model
    searches so the existing specialists handle them.
    """
    q = re.sub(r'\s+', ' ', question.lower()).strip()
    if not re.search(r'\b(how many|number of|count|total)\b', q):
        return None
    if re.search(r'\b(sold|sell|sales|orders|transactions|revenue|profit|moved|history|buyer)\b', q):
        return None
    if not re.search(r'\b(inventory|stock|devices|items|products|reserved|available|phones|laptops|tablets)\b', q):
        return None
    # If a model/brand-specific query is requested, use the existing device
    # matcher rather than pretend brand-specific counts are supported here.
    brands = ('samsung','apple','iphone','ipad','pixel','macbook','galaxy')
    if any(re.search(r'\b'+x+r'\b', q) for x in brands):
        return None
    records = get_records(record_type=record_type)
    devices = records['devices']
    if re.search(r'\breserved\b', q):
        selected = [d for d in devices if d.get('status') == 'reserved']
        label = 'reserved'
    elif re.search(r'\b(in stock|available|stock|inventory)\b', q):
        selected = [d for d in devices if d.get('status') == 'in_stock']
        label = 'in stock'
    else:
        selected = devices
        label = 'registered'
    categories = {'phones':'phone','laptops':'laptop','tablets':'tablet'}
    for word,category in categories.items():
        if re.search(r'\b'+word+r'\b', q):
            selected = [d for d in selected if str(d.get('category') or '').lower() in (category, word)]
            label += f' {word}'
            break
    mode = 'Demo' if record_type == 'test' else 'Real'
    return {'answer': f'{mode} inventory: {len(selected)} {label} device(s).'}
