"""Read-only, mode-scoped business insights for RecallTech V6.

Uses the existing assistant's record loader. No SQL, writes, external AI calls,
invoice issuance, or unrestricted model-generated calculations.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re


def _money(value):
    try:
        if value is None or str(value).strip() == '':
            return None
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _gbp(amount):
    return f'£{amount:,.2f}'


def _name(device):
    return ' '.join(str(device.get(x) or '').strip() for x in ('brand', 'model')).strip() or 'Unnamed product'


def _complete(sales):
    return [s for s in sales if s.get('sale_status') == 'completed']


def _scope_label(record_type):
    return 'Demo' if record_type == 'test' else 'Real'


def answer_business_insight(question, record_type, get_records):
    """Return an assistant answer for narrow, verifiable analytics; otherwise None."""
    q = ' '.join(question.casefold().split())
    top = bool(re.search(r'\b(best[ -]?selling|top[ -]?selling|most sold|popular products?|most popular)\b', q))
    customer = bool(re.search(r'\b(top|best|biggest|highest|most)\b.*\b(customers?|buyers?|shopkeepers?)\b|\b(customers?|buyers?|shopkeepers?)\b.*\b(most|highest|biggest)\b', q))
    channels = bool(re.search(r'\b(breakdown|compare|split|by channel|each channel)\b', q) and re.search(r'\b(sales?|revenue|channels?)\b', q))
    stock_value = bool(re.search(r'\b(stock|inventory)\b.*\b(value|worth|investment|cost)\b|\b(value|worth)\b.*\b(stock|inventory)\b', q))
    if re.search(r'\bmost profitable\b', q):
        return {'answer': 'I cannot reliably rank net profit, margin, or forecasted sales yet. I can rank completed sales by recorded item count or revenue.'}
    if not any((top, customer, channels, stock_value)):
        return None

    # Explicit guardrails: ranked historical all-time data only until time
    # filters and margin-aware rankings have been implemented.
    if re.search(r'\b(today|yesterday|this week|last week|this month|last month|this year|last year|between|since|before|after)\b', q):
        return {'answer': 'These advanced rankings currently cover all recorded time only. For a specific period, ask for revenue, sales count or gross profit for that period.'}
    if re.search(r'\b(net profit|most profitable|highest profit|margin|forecast|predict)\b', q):
        return {'answer': 'I cannot reliably rank net profit, margin, or forecasted sales yet. I can rank completed sales by recorded item count or revenue.'}

    # get_records is the already existing record_type-scoped backend reader.
    # Nothing from Real Mode is sent to an external model.
    data = get_records(record_type=record_type)
    devices = {d['device_id']: d for d in data['devices']}
    sales = [s for s in _complete(data['sales']) if s.get('device_id') in devices]
    mode = _scope_label(record_type)

    if stock_value:
        if re.search(r'\b(selling|retail|asking)\b', q):
            field, label = 'asking_price', 'asking prices'
        else:
            field, label = 'purchase_price', 'purchase costs'
        held = [d for d in devices.values() if d.get('status') in ('in_stock', 'reserved')]
        known = [v for d in held if (v := _money(d.get(field))) is not None]
        missing = len(held) - len(known)
        amount = sum(known, Decimal('0'))
        reply = f'{mode} inventory: {_gbp(amount)} in recorded {label} across {len(known)} of {len(held)} in-stock or reserved products.'
        if missing:
            reply += f' {missing} product(s) have no {label} recorded, so the full value is unknown.'
        if not held:
            reply += ' No in-stock or reserved products were found.'
        if field == 'asking_price':
            reply += ' Asking prices are estimates, not completed revenue.'
        else:
            reply += ' This is recorded purchase cost, not market value or profit.'
        return {'answer': reply}

    if top:
        counts = defaultdict(lambda: {'items': 0, 'revenue': Decimal('0')})
        for s in sales:
            device = devices[s['device_id']]
            label = _name(device)
            counts[label]['items'] += 1
            price = _money(s.get('sale_price'))
            if price is not None:
                counts[label]['revenue'] += price
        if not counts:
            return {'answer': f'No completed {mode.lower()} sales are recorded for product rankings.'}
        ranked = sorted(counts.items(), key=lambda t: (-t[1]['items'], -t[1]['revenue'], t[0].lower()))[:5]
        details = '; '.join(f'{name}: {v["items"]} sold ({_gbp(v["revenue"])} recorded revenue)' for name, v in ranked)
        return {'answer': f'{mode} top-selling products by completed item count, all recorded time: {details}. Products with equal counts are ordered by recorded revenue. This is not a profit ranking.'}

    if customer:
        stats = defaultdict(lambda: {'items': 0, 'revenue': Decimal('0')})
        for s in sales:
            buyer = str(s.get('shop_name') or s.get('customer_name') or 'Unrecorded buyer').strip()
            stats[buyer]['items'] += 1
            value = _money(s.get('sale_price'))
            if value is not None:
                stats[buyer]['revenue'] += value
        if not stats:
            return {'answer': f'No completed {mode.lower()} sales are recorded for customer rankings.'}
        ranked = sorted(stats.items(), key=lambda t: (-t[1]['revenue'], -t[1]['items'], t[0].lower()))[:5]
        details = '; '.join(f'{name}: {_gbp(v["revenue"])} from {v["items"]} sold item(s)' for name, v in ranked)
        return {'answer': f'{mode} customers by completed sales revenue, all recorded time: {details}. This is not profit; buyer names are based on recorded sales.'}

    if channels:
        totals = defaultdict(lambda: {'items': 0, 'revenue': Decimal('0'), 'missing': 0})
        for s in sales:
            key = str(s.get('sale_channel') or 'unspecified').replace('_', ' ').title()
            totals[key]['items'] += 1
            price = _money(s.get('sale_price'))
            if price is None:
                totals[key]['missing'] += 1
            else:
                totals[key]['revenue'] += price
        if not totals:
            return {'answer': f'No completed {mode.lower()} sales are recorded for a channel breakdown.'}
        details = '; '.join(f'{ch}: {_gbp(v["revenue"])} from {v["items"]} sold item(s)' + (f' ({v["missing"]} missing prices)' if v['missing'] else '') for ch, v in sorted(totals.items()))
        return {'answer': f'{mode} completed sales by channel, all recorded time: {details}. Revenue is not profit.'}

    return None
