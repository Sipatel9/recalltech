"""Authenticated, read-only Deal Check API and deterministic voice integration.

The existing main.py auth middleware protects this router. record_type scopes every
query but is NOT seller-level authorisation: multi-tenancy requires owner IDs.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from psycopg.rows import dict_row
from psycopg import Error as DatabaseError

from db import get_connection
from deal_check_engine import clean_imei, evaluate_deal, normalise_capacity
from authenticity_risk import evaluate_risks

router = APIRouter(prefix='/deal-check', tags=['Deal Check — read-only'])


class DealCheckRequest(BaseModel):
    brand: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=150)
    storage_capacity: str = Field(min_length=1, max_length=30)
    device_condition: Literal['new', 'like_new', 'good', 'fair', 'poor']
    asking_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    target_margin_percent: Decimal = Field(default=Decimal('20'), ge=0, lt=100)
    estimated_costs: Decimal = Field(default=Decimal('0'), ge=0)
    imei: str | None = Field(default=None, max_length=50)
    # Optional physical checks. Unknown is the default, never assumed safe.
    serial_number: str | None = Field(default=None, max_length=80)
    box_imei: str | None = Field(default=None, max_length=50)
    device_imei: str | None = Field(default=None, max_length=50)
    box_serial: str | None = Field(default=None, max_length=80)
    device_serial: str | None = Field(default=None, max_length=80)
    operating_system: Literal['ios', 'android', 'other', 'unknown'] = 'unknown'
    receipt_status: Literal['unknown', 'not_provided', 'appears_consistent', 'suspicious'] = 'unknown'
    seller_id_status: Literal['unknown', 'consistent', 'inconsistent'] = 'unknown'
    activation_lock: Literal['yes', 'no', 'unknown'] = 'unknown'
    record_type: Literal['test', 'real'] = 'test'


def calculate_from_database(request: DealCheckRequest) -> dict:
    """Read only; DB filters sales AND devices by mode. No stock mutation."""
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''
                    SELECT si.sale_price, d.storage_capacity, d.device_condition
                    FROM sale_items si
                    JOIN sales s ON s.sale_id = si.sale_id
                    JOIN devices d ON d.device_id = si.device_id
                    WHERE s.sale_status = 'completed'
                      AND s.record_type = %s AND d.record_type = %s
                      AND LOWER(TRIM(d.brand)) = LOWER(TRIM(%s))
                      AND LOWER(TRIM(d.model)) = LOWER(TRIM(%s))
                    ORDER BY s.sold_at DESC NULLS LAST
                    LIMIT 500
                ''', (request.record_type, request.record_type,
                      request.brand.strip(), request.model.strip()))
                comparable_rows = cur.fetchall()

                duplicate_count = 0
                imei = clean_imei(request.imei)
                if imei:
                    cur.execute('''
                        SELECT COUNT(*) AS n FROM devices
                        WHERE record_type = %s AND imei = %s
                    ''', (request.record_type, imei))
                    duplicate_count = cur.fetchone()['n']

                duplicate_serial_count = 0
                serial = (request.serial_number or request.device_serial or request.box_serial or '').strip()
                if serial:
                    cur.execute('''
                        SELECT COUNT(*) AS n FROM devices
                        WHERE record_type = %s AND UPPER(TRIM(serial_number)) = UPPER(%s)
                    ''', (request.record_type, serial))
                    duplicate_serial_count = cur.fetchone()['n']
    except DatabaseError as exc:
        raise HTTPException(status_code=503, detail='Deal Check database unavailable.') from exc

    result = evaluate_deal(
        asking_price=request.asking_price,
        target_margin_percent=request.target_margin_percent,
        estimated_costs=request.estimated_costs,
        comparables=comparable_rows,
        storage_capacity=request.storage_capacity,
        device_condition=request.device_condition,
        imei=request.imei,
        matching_imei_count=duplicate_count,
    )
    result['authenticity_risk'] = evaluate_risks(
        brand=request.brand, model=request.model,
        imei=request.imei, box_imei=request.box_imei, device_imei=request.device_imei,
        serial_number=request.serial_number, box_serial=request.box_serial,
        device_serial=request.device_serial, operating_system=request.operating_system,
        receipt_status=request.receipt_status, seller_id_status=request.seller_id_status,
        activation_lock=request.activation_lock,
        matching_imei_count=duplicate_count,
        matching_serial_count=duplicate_serial_count,
    )
    # A favourable price must never supersede a high-risk identifier/ownership flag.
    if result['authenticity_risk']['status'] == 'high_risk_flags':
        result['verdict'] = 'walk_away'
        result['provisional'] = True
        result['explanation'] = 'Pause the purchase until the identified device-risk concerns are resolved. Resale pricing is not an authenticity check.'
    result['record_type'] = request.record_type
    result['device'] = {
        'brand': request.brand.strip(),
        'model': request.model.strip(),
        'storage_capacity': request.storage_capacity.strip(),
        'device_condition': request.device_condition,
    }
    result['read_only'] = True
    return result


@router.post('/evaluate')
def evaluate(request: DealCheckRequest):
    try:
        return calculate_from_database(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _norm(s: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()


def _is_deal_question(question: str) -> bool:
    return bool(re.search(r'\bdeal[ -]?check\b|\bshould\s+i\s+buy\b|\bworth\s+buying\b|\bgood\s+deal\b|\bmaximum\s+(?:buy|purchase)\s+price\b|\bwhat\s+should\s+i\s+pay\b', question, re.I))


def _spoken_price(q: str) -> Decimal | None:
    # Use explicit currency first. Do not misread '128GB' or '20%'.
    currency = re.search(r'(?:£\s*|\bGBP\s*)(\d{1,8}(?:\.\d{1,2})?)', q, re.I)
    if currency:
        return Decimal(currency.group(1))
    price = re.search(r'\b(?:for|asking|price|pay)\s*(?:of|is|at|:)?\s*(\d{2,8}(?:\.\d{1,2})?)\b(?!\s*(?:%|gb|tb))', q, re.I)
    return Decimal(price.group(1)) if price else None


def _spoken_margin(q: str) -> Decimal:
    match = re.search(r'\bmargin\s*(?:of|:|is)?\s*(\d{1,2}(?:\.\d+)?)\s*%', q, re.I)
    if not match:
        match = re.search(r'\b(\d{1,2}(?:\.\d+)?)\s*%\s*margin\b', q, re.I)
    return Decimal(match.group(1)) if match else Decimal('20')


def _spoken_condition(q: str) -> str | None:
    lower = _norm(q)
    if 'like new' in lower or 'like_new' in q.lower():
        return 'like_new'
    for c in ('good', 'fair', 'poor', 'new'):
        if re.search(r'\b' + c + r'\b', lower):
            return c
    return None


def _spoken_storage(q: str) -> str | None:
    match = re.search(r'\b(\d{2,4})\s*(gb|tb)\b', q, re.I)
    return match.group(1) + match.group(2).upper() if match else None


def _known_device_model(q: str, mode: str) -> tuple[str, str] | None:
    # Match the longest model known to the selected mode; never access the
    # opposite mode or invent a database match.
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''
                SELECT DISTINCT brand, model FROM devices
                WHERE record_type = %s AND brand IS NOT NULL AND model IS NOT NULL
            ''', (mode,))
            catalog = cur.fetchall()
    question = ' ' + _norm(q) + ' '
    matches = []
    for row in catalog:
        brand, model = row['brand'], row['model']
        model_normal = _norm(model)
        if model_normal and ' ' + model_normal + ' ' in question:
            matches.append((len(model_normal), brand, model))
    if not matches:
        return None
    matches.sort(reverse=True)
    best_len = matches[0][0]
    top = {(brand, model) for length, brand, model in matches if length == best_len}
    return next(iter(top)) if len(top) == 1 else None


def _model_from_question(question: str) -> tuple[str, str] | None:
    """Parse common phone models without requiring existing inventory.

    This identifies the model ONLY; prices still come exclusively from
    completed comparable sales in the selected database mode.
    """
    q = _norm(question)

    iphone = re.search(
        r'\b(?:apple\s+)?iphone\s*(?P<series>\d{1,2}|se(?:\s*\d{1,2})?|x[rs]?)'
        r'(?:\s+(?P<variant>pro\s+max|pro|plus|mini|max))?\b', q
    )
    if iphone:
        series = iphone.group('series').upper() if iphone.group('series').startswith(('se', 'x')) else iphone.group('series')
        if series.startswith('SE') and len(series) > 2:
            series = 'SE ' + series[2:].strip()
        variant = iphone.group('variant')
        suffix = ' ' + ' '.join(word.capitalize() for word in variant.split()) if variant else ''
        return ('Apple', 'iPhone ' + series + suffix)

    samsung = re.search(
        r'\b(?:(?:samsung\s+)?galaxy\s+|samsung\s+)'
        r'(?P<series>[sa]\s*\d{1,3}|z\s*(?:fold|flip)\s*\d{1,2}|note\s*\d{1,2})'
        r'(?:\s+(?P<variant>ultra|plus|fe|5g))?\b', q
    )
    if samsung:
        series = re.sub(r'\s+', '', samsung.group('series'))
        if series.startswith('z'):
            match = re.fullmatch(r'z(fold|flip)(\d+)', series)
            series = 'Z ' + match.group(1).capitalize() + ' ' + match.group(2) if match else series
        elif series.startswith('note'):
            series = 'Note ' + series[4:]
        else:
            series = series[0].upper() + series[1:]
        variant = samsung.group('variant')
        suffix = ' ' + (variant.upper() if variant in ('fe', '5g') else variant.capitalize()) if variant else ''
        return ('Samsung', 'Galaxy ' + series + suffix)

    pixel = re.search(
        r'\b(?:google\s+)?pixel\s+(?P<series>\d{1,2})'
        r'(?:\s*(?P<variant>pro\s+xl|pro|xl|a))?\b', q
    )
    if pixel:
        variant = pixel.group('variant')
        suffix = ('a' if variant == 'a' else
                  ' ' + ' '.join(w.upper() if w == 'xl' else w.capitalize()
                               for w in variant.split()) if variant else '')
        return ('Google', 'Pixel ' + pixel.group('series') + suffix)

    return None

def answer_deal_question(question: str, record_type: Literal['test', 'real']) -> dict | None:
    """Called BEFORE general stock, finance and invoice question routing."""
    if not _is_deal_question(question):
        return None
    price = _spoken_price(question)
    storage = _spoken_storage(question)
    condition = _spoken_condition(question)
    missing = []
    if price is None:
        missing.append('asking price (e.g. £300)')
    if storage is None:
        missing.append('storage (e.g. 128GB)')
    if condition is None:
        missing.append('condition (new, like new, good, fair or poor)')
    if missing:
        return {'answer': 'For Deal Check, please include ' + ', '.join(missing) + '. Example: Should I buy an iPhone 15 Pro 128GB in good condition for £300?'}

    # Recognise the *whole* spoken model first. A recorded iPhone 15 must
    # never be mistaken for a spoken iPhone 15 Pro.
    parsed = _model_from_question(question)
    try:
        known = _known_device_model(question, record_type)
    except DatabaseError:
        return {'answer': 'I cannot access Deal Check records right now. Please check the backend database connection.'}
    if parsed:
        # Reuse known database spelling only if the brand and complete model agree.
        found = (known if known and _norm(known[0]) == _norm(parsed[0])
                 and _norm(known[1]) == _norm(parsed[1]) else parsed)
    else:
        found = known
    if not found:
        return {'answer': (
            'Please state the exact device model, such as iPhone 15 Pro, '
            'Samsung Galaxy S23 or Google Pixel 8 Pro. '
            'For other electronics, enter the brand and model in the Deal Check form.'
        )}
    brand, model = found
    imei_match = re.search(r'\bimei\s*[:#]?\s*([\d\s-]{15,25})', question, re.I)
    request = DealCheckRequest(
        brand=brand, model=model, storage_capacity=storage,
        device_condition=condition, asking_price=price,
        target_margin_percent=_spoken_margin(question),
        imei=imei_match.group(1).strip() if imei_match else None,
        record_type=record_type,
    )
    try:
        result = calculate_from_database(request)
    except HTTPException:
        return {'answer': 'Deal Check records are temporarily unavailable. Please try again when the database is connected.'}

    name = f'{brand} {model} {storage} ({condition.replace("_", " ")})'
    if result['comparison_count'] < result['minimum_comparisons']:
        return {'answer': (
            f'Deal Check for {name}: I found only {result["comparison_count"]} closely matching completed sales in {record_type} records. '
            'At least three are required, so I cannot give a trustworthy resale price or buying recommendation yet. '
            + ('Warning: ' + '; '.join(result['warnings'][:2]) if result['duplicate_imei_in_selected_mode'] or result['imei_validation'] == 'invalid_checksum_or_format' else '')
        )}
    verdict = result['verdict'].replace('_', ' ').upper()
    warning = (' Important: ' + '; '.join(result['warnings'][:2])) if result['duplicate_imei_in_selected_mode'] or result['imei_validation'] == 'invalid_checksum_or_format' else ''
    return {'answer': (
        f'Deal Check for {name}. {verdict}. Historical median resale price £{result["estimated_resale_price"]} '
        f'from {result["comparison_count"]} closely matching sales. '
        f'Maximum buying price £{result["max_purchase_price"]} at {result["target_margin_percent"]}% target gross margin '
        f'with £{result["estimated_direct_costs"]} estimated direct costs. '
        f'{result["explanation"]} This is a provisional estimate, not an external IMEI check or guaranteed sale. '
        f'Days to sell are unavailable without recorded purchase dates.' + warning
    )}
