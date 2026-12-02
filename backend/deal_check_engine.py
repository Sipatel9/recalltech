"""Deal Check V1: conservative, read-only resale decision calculations.

No network connections or database writes. All figures are estimates based only on
completed, mode-matched sales provided by the caller. A verdict is NOT a guarantee.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from statistics import median
from typing import Any

PENNY = Decimal('0.01')
MIN_COMPARABLES = 3


def _money(value: Any) -> Decimal:
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Price must be a valid amount.') from exc
    if not n.is_finite() or n < 0:
        raise ValueError('Prices must be non-negative finite amounts.')
    return n.quantize(PENNY, rounding=ROUND_HALF_UP)


def _display_money(value: Decimal) -> str:
    return f'{value.quantize(PENNY, rounding=ROUND_HALF_UP):.2f}'


def normalise_capacity(value: str | None) -> str:
    """Treat '128', '128 GB', '128GB' as equivalent; never infer storage if absent."""
    s = re.sub(r'\s+', '', str(value or '').lower())
    match = re.fullmatch(r'(\d+)(gb|tb)?', s)
    if match:
        return match.group(1) + (match.group(2) or 'gb')
    return s


def normalise_condition(value: str | None) -> str:
    return re.sub(r'[\s-]+', '_', str(value or '').strip().lower())


def clean_imei(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r'[\s-]+', '', value.strip())


def imei_luhn_valid(value: str) -> bool:
    """Checksum validation only. Does NOT check theft, blacklist, or ownership."""
    if not re.fullmatch(r'\d{15}', value):
        return False
    total = 0
    for i, ch in enumerate(reversed(value)):
        n = int(ch)
        if i % 2:
            n *= 2
            n = n // 10 + n % 10
        total += n
    return total % 10 == 0


def evaluate_deal(
    *,
    asking_price: Any,
    target_margin_percent: Any,
    estimated_costs: Any,
    comparables: list[dict],
    storage_capacity: str,
    device_condition: str,
    imei: str | None,
    matching_imei_count: int = 0,
) -> dict:
    """Returns JSON-safe dict with grounded estimates and explicit uncertainty.

    comparables are already selected from completed sales and filtered by caller's
    authenticated business mode + exact brand/model. Here we require an exact
    storage+condition match and at least MIN_COMPARABLES before a numeric verdict.
    """
    asking = _money(asking_price)
    costs = _money(estimated_costs)
    try:
        margin = Decimal(str(target_margin_percent))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Margin must be a number from 0 up to (but not including) 100.') from exc
    if not margin.is_finite() or not 0 <= margin < 100:
        raise ValueError('Margin must be from 0 up to (but not including) 100.')
    if not normalise_capacity(storage_capacity):
        raise ValueError('Storage capacity is required for a comparable sale estimate.')
    if not normalise_condition(device_condition):
        raise ValueError('Device condition is required for a comparable sale estimate.')

    relevant = []
    for row in comparables:
        if normalise_capacity(row.get('storage_capacity')) != normalise_capacity(storage_capacity):
            continue
        if normalise_condition(row.get('device_condition')) != normalise_condition(device_condition):
            continue
        if row.get('sale_price') is None:
            continue
        relevant.append(_money(row['sale_price']))

    cleaned = clean_imei(imei)
    warnings = []
    if cleaned is None:
        imei_status = 'not_provided'
        warnings.append('IMEI not supplied. Verify the physical device and ownership before purchase.')
    elif not imei_luhn_valid(cleaned):
        imei_status = 'invalid_checksum_or_format'
        warnings.append('IMEI format/checksum failed. Recheck the scan or manually verify the digits.')
    else:
        imei_status = 'checksum_valid_only'

    if matching_imei_count:
        warnings.append('This IMEI already appears in inventory records for the selected business mode. Investigate before buying.')

    warnings.append('No external blacklist, lost/stolen or ownership check has been performed.')
    warnings.append('Days-to-sell cannot be estimated until actual acquisition dates are recorded.')

    result = {
        'verdict': 'insufficient_data',
        'provisional': True,
        'comparison_count': len(relevant),
        'minimum_comparisons': MIN_COMPARABLES,
        'data_confidence': 'none' if not relevant else 'insufficient',
        'estimated_resale_price': None,
        'max_purchase_price': None,
        'estimated_gross_profit_at_asking_price': None,
        'estimated_gross_margin_at_asking_price_percent': None,
        'estimated_days_to_sell': None,
        'asking_price': _display_money(asking),
        'target_margin_percent': str(margin),
        'estimated_direct_costs': _display_money(costs),
        'imei_validation': imei_status,
        'imei_external_check': 'not_performed',
        'duplicate_imei_in_selected_mode': bool(matching_imei_count),
        'warnings': warnings,
        'explanation': 'Not enough comparable completed sales. No resale prediction or buy recommendation is available.',
    }

    if matching_imei_count or imei_status == 'invalid_checksum_or_format':
        result['verdict'] = 'walk_away'
        result['explanation'] = 'Do not proceed until the IMEI concern has been resolved.'

    if len(relevant) < MIN_COMPARABLES:
        return result

    expected = Decimal(str(median(relevant))).quantize(PENNY, rounding=ROUND_HALF_UP)
    max_buy = max(Decimal('0.00'), expected * (Decimal('1') - margin / 100) - costs).quantize(PENNY, rounding=ROUND_HALF_UP)
    profit = expected - asking - costs
    gross_margin = (profit / expected * 100) if expected > 0 else None
    result.update({
        'estimated_resale_price': _display_money(expected),
        'max_purchase_price': _display_money(max_buy),
        'estimated_gross_profit_at_asking_price': _display_money(profit),
        'estimated_gross_margin_at_asking_price_percent': str(gross_margin.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) if gross_margin is not None else None,
        'data_confidence': 'limited' if len(relevant) < 10 else 'moderate',
    })

    if expected > 0 and asking < expected * Decimal('0.5'):
        warnings.append('Unusually low asking price relative to past sales; investigate condition, ownership and authenticity.')
        result['verdict'] = 'walk_away'
        result['explanation'] = 'Potentially unusual pricing. Pause until identity, condition and ownership can be checked.'
    elif matching_imei_count or imei_status == 'invalid_checksum_or_format':
        pass  # Existing risk verdict takes priority.
    elif asking <= max_buy and max_buy > 0:
        result['verdict'] = 'buy'
        result['explanation'] = 'The asking price meets your target gross margin on the historical median, subject to verification.'
    elif asking <= max_buy * Decimal('1.10') and max_buy > 0:
        result['verdict'] = 'negotiate'
        result['explanation'] = 'Negotiate the price down to the stated maximum to target your gross margin.'
    else:
        result['verdict'] = 'walk_away'
        result['explanation'] = 'The asking price is above the calculated maximum; buying now would miss your target margin.'
    return result
