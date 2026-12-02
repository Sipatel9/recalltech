"""RecallTech Assistant V2: read-only financial and movement answers.

Requires an authenticated API caller. Every database query is scoped to the
requested record_type; no external AI receives the selected business records.
Returns None when an existing Siri handler should handle the question.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from db import get_connection

LONDON = ZoneInfo('Europe/London')


def normalise(q: str) -> str:
    return re.sub(r'\s+', ' ', q.lower()).strip()


def report_window(q: str, now: datetime | None = None):
    """Return (local start, local end, label) with an exclusive end.

    Unspecified time means all recorded history. Dates use UK local dates.
    """
    now = (now or datetime.now(LONDON)).astimezone(LONDON)
    today = now.date()
    if re.search(r'\byesterday\b', q):
        start = today - timedelta(days=1)
        return start, today, 'yesterday'
    if re.search(r'\btoday\b', q):
        return today, today + timedelta(days=1), 'today'
    if re.search(r'\blast week\b', q):
        this_week = today - timedelta(days=today.weekday())
        return this_week - timedelta(days=7), this_week, 'last week'
    if re.search(r'\bthis week\b', q):
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7), 'this week'
    if re.search(r'\b(last|previous) month\b', q):
        first = today.replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        return prev, first, 'last month'
    if re.search(r'\bthis month\b', q):
        start = today.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, end, 'this month'
    if re.search(r'\blast year\b', q):
        return today.replace(year=today.year-1,month=1,day=1), today.replace(month=1,day=1), 'last year'
    if re.search(r'\bthis year\b', q):
        return today.replace(month=1,day=1), today.replace(year=today.year+1,month=1,day=1), 'this year'
    return None, None, 'all recorded time'


def _gbp(v):
    return f'£{Decimal(str(v or 0)):,.2f}'


def _device_filter(q):
    """Only explicit brand/category clues; never guess a model from prose."""
    for term in ('iphone','ipad','samsung','apple','macbook','pixel'):
        if re.search(rf'\b{term}s?\b', q):
            return term
    for term in ('phone','tablet','laptop'):
        if re.search(rf'\b{term}s?\b', q):
            return term
    return None


def _is_financial(q):
    if re.search(r"\bhow many\b", q) and re.search(r"\b(sell|sold|sales|completed transactions|completed orders)\b", q):
        return True
    return bool(re.search(
        r'\b(revenue|turnover|gross profit|profit|earnings|sales report|financial report|'
        r'sales total|sales summary|sales by channel|top selling|best selling|'
        r'how much (?:money )?(?:did|have|do) (?:i|we) (?:make|made|earn|earned|sell)|'
        r'how many (?:sales|orders|devices|items|phones|tablets|laptops) (?:did (?:i|we) )?(?:sell|sold|were sold)|'
        r'how many (?:sales|orders|transactions) (?:were |are )?(?:completed|pending))\b', q
    ))


def _is_movement(q):
    return bool(re.search(r'\b(movement|movements|moved|transfer|transferred|movement history|location history)\b', q))


def answer_business_question(question: str, record_type: str) -> dict | None:
    if record_type not in ('test','real'):
        raise ValueError('Unsupported record_type')
    q = normalise(question)
    if _is_movement(q):
        return _movement_answer(q, record_type)
    if _is_financial(q):
        return _financial_answer(q, record_type)
    return None


def _financial_answer(q, mode):
    # Explicitly unsupported question types are never answered with the wrong period.
    if re.search(r'\b(between|from .+ to |since |before |after |quarter|daily breakdown|weekly breakdown)\b', q):
        return {'answer': 'I cannot reliably calculate that custom date range or breakdown yet. Try today, yesterday, this week, last week, this month, last month, this year, last year, or all time.'}
    start, end, period = report_window(q)
    channel = next((x for x in ('facebook','shopkeeper','direct','other') if re.search(rf'\b{x}\b', q)), None)
    device_term = _device_filter(q)
    where = ["s.record_type = %s", "d.record_type = %s", "s.sale_status = 'completed'"]
    args = [mode, mode]
    if start is not None:
        where.extend(["(s.sold_at AT TIME ZONE 'Europe/London') >= %s", "(s.sold_at AT TIME ZONE 'Europe/London') < %s"])
        args.extend([start, end])
    if channel is not None:
        where.append('s.sale_channel = %s')
        args.append(channel)
    if device_term:
        where.append('(d.brand ILIKE %s OR d.model ILIKE %s OR d.category ILIKE %s)')
        args.extend([f'%{device_term}%']*3)
    sql = f"""
      SELECT COUNT(DISTINCT s.sale_id) AS transactions,
             COUNT(*) AS units,
             COALESCE(SUM(si.sale_price),0) AS revenue,
             COALESCE(SUM(si.sale_price-d.purchase_price) FILTER (WHERE d.purchase_price IS NOT NULL),0) AS profit_known,
             COUNT(*) FILTER (WHERE d.purchase_price IS NULL) AS missing_costs
      FROM sales s
      JOIN sale_items si ON si.sale_id = s.sale_id
      JOIN devices d ON d.device_id = si.device_id
      WHERE {' AND '.join(where)}
    """
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, args)
            row = cur.fetchone()
    transactions = int(row['transactions'])
    units = int(row['units'])
    revenue = _gbp(row['revenue'])
    missing = int(row['missing_costs'])
    qualifier = ', '.join(x for x in (channel, device_term) if x)
    scope = f'{mode == "test" and "Demo" or "Real"} sales {period}' + (f' for {qualifier}' if qualifier else '')
    if 'profit' in q:
        if missing:
            answer = (f'{scope}: gross profit on items with known purchase costs is {_gbp(row["profit_known"])}. '
                      f'{missing} sold item(s) have no purchase cost recorded, so the full gross profit is unknown. '
                      'This excludes other expenses and taxes.')
        else:
            answer = f'{scope}: gross profit is {_gbp(row["profit_known"])} before other expenses and taxes.'
    elif re.search(r'\bhow many\b|\bcount\b|\bnumber of\b', q):
        answer = f'{scope}: {units} items sold across {transactions} completed transactions.'
    else:
        answer = f'{scope}: {revenue} revenue from {transactions} completed transactions and {units} sold items. Revenue is not profit.'
    return {'answer':answer}


def _movement_answer(q, mode):
    # Current event data only records description/time; do not invent who moved it.
    if re.search(r'\bwho\b', q):
        return {'answer':'RecallTech movement history currently records the event and time, but does not reliably identify who performed the movement.'}
    # A device id gives a precise and safely scoped lookup.
    m = re.search(r'\b(?:device|id|#)\s*#?\s*(\d+)\b', q)
    if not m:
        return {'answer':'To see movement history, please ask with a device ID, for example: “Show movement history for device 12”.'}
    device_id = int(m.group(1))
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""
              SELECT d.brand, d.model, e.description, e.event_time
              FROM devices d
              LEFT JOIN device_events e ON e.device_id = d.device_id AND e.event_type = 'moved'
              WHERE d.device_id = %s AND d.record_type = %s
              ORDER BY e.event_time DESC NULLS LAST LIMIT 5
            """, (device_id, mode))
            rows = cur.fetchall()
    if not rows:
        return {'answer':f'No device {device_id} exists in the selected {"Demo" if mode == "test" else "Real"} records.'}
    item = ' '.join(str(v) for v in (rows[0]['brand'],rows[0]['model']) if v) or f'Device {device_id}'
    events = [r for r in rows if r['event_time'] is not None]
    if not events:
        return {'answer':f'{item} (device {device_id}) has no recorded movement events.'}
    details = '; '.join(f'{r["event_time"].strftime("%d %b %Y %H:%M")}: {r["description"]}' for r in events)
    return {'answer':f'Latest {len(events)} movements for {item} (device {device_id}): {details}.'}
