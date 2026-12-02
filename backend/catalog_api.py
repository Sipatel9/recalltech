"""Read-only public barcode catalogue preview; never queries IMEI/serial numbers.

Public community catalogues are incomplete and are NOT identity/authenticity checks.
No remote data is stored in RecallTech's database.
"""
from __future__ import annotations
import json
import os
import re
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix='/catalog', tags=['Product lookup (read-only)'])

# Factual, externally linked community sources, not a verified manufacturer source.
CATALOGUES = (
    ('Open Products Facts', 'https://world.openproductsfacts.org'),
    ('Open Beauty Facts', 'https://world.openbeautyfacts.org'),
    ('Open Food Facts', 'https://world.openfoodfacts.org'),
)


def valid_gtin(code: str) -> bool:
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in code]
    check = digits.pop()
    expected = (10 - sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits))) % 10) % 10
    return expected == check


def _clean_field(value):
    if not isinstance(value, str):
        return ''
    return re.sub(r'\s+', ' ', value).strip()[:180]


def _fetch(base: str, code: str):
    # Hard-coded HTTPS hosts and digits-only path prevent caller URL injection.
    url = f'{base}/api/v2/product/{code}.json?fields=code,product_name,product_name_en,brands,categories,image_front_small_url'
    ua = os.getenv('RECALLTECH_CATALOG_USER_AGENT', 'RecallTech/0.1 (local development prototype)')
    request = Request(url, headers={'User-Agent': ua, 'Accept': 'application/json'})
    with urlopen(request, timeout=3.5) as response:
        if int(response.headers.get('Content-Length', '0')) > 250_000:
            raise ValueError('Catalogue response too large')
        raw = response.read(250_001)
        if len(raw) > 250_000:
            raise ValueError('Catalogue response too large')
    return json.loads(raw)


@router.get('/lookup')
def lookup_product(code: str = Query(min_length=8, max_length=14, pattern=r'^\d+$')):
    if not valid_gtin(code):
        raise HTTPException(status_code=422, detail='Enter a valid EAN/UPC/GTIN product barcode with a correct check digit.')

    unavailable = []
    for source, base in CATALOGUES:
        try:
            payload = _fetch(base, code)
        
        except HTTPError as error:
            if error.code != 404:
                unavailable.append(source)
            continue
        except (URLError, TimeoutError, ValueError, OSError, json.JSONDecodeError):
            unavailable.append(source)
            continue

        if payload.get('status') != 1 or not isinstance(payload.get('product'), dict):
            continue
        p = payload['product']
        name = _clean_field(p.get('product_name_en')) or _clean_field(p.get('product_name'))
        brand = _clean_field(p.get('brands')).split(',')[0].strip()
        if not name and not brand:
            continue
        return {
            'status': 'match', 'code': code, 'source': source,
            'source_url': f'{base}/product/{code}',
            'brand': brand, 'name': name, 'category_hint': _clean_field(p.get('categories')),
            'verified': False, 'authenticity_checked': False,
            'notice': 'Community catalogue match only. Check label, variant, storage, colour and authenticity independently.',
        }
    return {
        'status': 'unavailable' if len(unavailable) == len(CATALOGUES) else 'not_found',
        'code': code, 'source': None, 'source_url': None,
        'brand': '', 'name': '', 'category_hint': '',
        'verified': False, 'authenticity_checked': False,
        'notice': ('Catalogue lookup temporarily unavailable. Keep the scanned code and enter product details manually.'
                   if len(unavailable) == len(CATALOGUES)
                   else 'No public catalogue match found. Keep the code and enter the product details manually.'),
    }
