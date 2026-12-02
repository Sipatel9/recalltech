"""Read-only REAL invoice lookup for the authenticated RecallTech assistant.

Only existing, issued real invoices are offered for download. This module never
issues or modifies invoices, inventory, sales, or customers. Existing invoice
PDF route independently verifies the invoice before streaming it.
"""
import re
from decimal import Decimal
from datetime import datetime
from psycopg.rows import dict_row
from db import get_connection
from smart_search import search_terms

_LATEST = re.compile(r'\b(last|latest|recent|newest|most recent)\b')

_STOP = set('''i me my our you we can could please recalltech hey siri create make generate
prepare give get show find download want need send provide invoice invoices receipt receipts
copy the a an to of for on from and with about that this was did sold sale sales
transaction order number no id today yesterday last latest recent most last one
pdf document issue issued already a please'''.split())


def is_invoice_intent(question):
    return bool(re.search(r'\b(?:invoices?|receipts?)\b', str(question), re.I))


def _normalise(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value or '').lower()).strip()


def _preview(row):
    items = row.get('items_snapshot') or []
    customer = row.get('customer_snapshot') or {}
    return {
        'sale_id': int(row['sale_id']),
        'record_type': 'real',
        'invoice_number': str(row['invoice_number']),
        'buyer': str(customer.get('shop_name') or customer.get('customer_name') or 'Buyer not recorded'),
        'devices': [{'brand': str(item.get('brand') or ''), 'model': str(item.get('model') or '')} for item in items],
        'total_amount': f"{Decimal(str(row['total_amount'])):.2f}",
        'sold_at': row['sale_date'].isoformat() if isinstance(row.get('sale_date'), datetime) else str(row.get('sale_date') or ''),
    }


def resolve_real_invoice(question, rows):
    """Pure resolver receives ONLY real/issued invoice rows from the database reader."""
    if not is_invoice_intent(question):
        return None
    q = _normalise(question)
    sale_match = re.search(r'\b(?:sale|transaction|order)\s*(?:number|no|id)?\s*#?\s*(\d+)\b', question, re.I)
    invoice_match = re.search(r'\b(?:invoice)\s*(?:number|no|id)?\s*#?\s*([a-z]{2,}[-/]\d[\w/-]*)\b', question, re.I)
    if sale_match:
        wanted = int(sale_match.group(1))
        matches = [row for row in rows if int(row['sale_id']) == wanted]
    elif invoice_match:
        wanted = invoice_match.group(1).lower()
        matches = [row for row in rows if str(row['invoice_number']).lower() == wanted]
    else:
        # Ignore filler words ("kindly", "bro") instead of requiring them.
        known_words = set()
        for row in rows:
            customer = row.get('customer_snapshot') or {}
            known_words.update(_normalise(' '.join([
                str(customer.get('customer_name') or ''), str(customer.get('shop_name') or ''),
                *[' '.join(str(item.get(field) or '') for field in ('brand','model','storage_capacity','colour'))
                  for item in (row.get('items_snapshot') or [])],
            ])).split())
        kept, _ignored = search_terms([w for w in q.split() if w not in _STOP], known_words)
        tokens = set(kept)
        if tokens:
            matches = []
            for row in rows:
                customer = row.get('customer_snapshot') or {}
                items = row.get('items_snapshot') or []
                searchable = _normalise(' '.join([
                    str(customer.get('customer_name') or ''), str(customer.get('shop_name') or ''),
                    *[' '.join(str(item.get(field) or '') for field in ('brand','model','storage_capacity','colour')) for item in items],
                ]))
                if tokens <= set(searchable.split()):
                    matches.append(row)
        else:
            matches = list(rows)[:5]
        # "invoice for my last sale" -> the most recently issued one.
        if _LATEST.search(q) and matches:
            matches = matches[:1]
    if not matches:
        return {'answer': 'I could not find an already-issued Real invoice matching that request. Check the sale number or buyer name. If the sale has no issued invoice yet, open Real Sales History, review the transaction and use its existing Issue Invoice action. I will not issue an invoice automatically.'}
    if len(matches) > 1:
        return {
            'answer': 'I found multiple already-issued Real invoices. Please select the correct transaction before downloading.',
            'invoice_action': 'choices', 'invoices': [_preview(row) for row in matches[:10]]
        }
    invoice = _preview(matches[0])
    return {
        'answer': f"I found issued Real invoice {invoice['invoice_number']} for Sale #{invoice['sale_id']} (buyer {invoice['buyer']}, total £{Decimal(invoice['total_amount']):,.2f}). Please confirm it is the correct invoice before downloading the PDF. No new invoice will be issued.",
        'invoice_action': 'confirm', 'invoice': invoice,
    }


def handle_real_invoice_question(question):
    if not is_invoice_intent(question):
        return None
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''
                SELECT i.sale_id, i.invoice_number, i.customer_snapshot,
                       i.items_snapshot, i.total_amount, i.sale_date
                FROM real_invoices i
                JOIN sales s ON s.sale_id = i.sale_id
                WHERE s.record_type = 'real'
                  AND i.invoice_status = 'issued'
                ORDER BY i.issued_at DESC, i.sale_id DESC
                LIMIT 500
            ''')
            rows = cur.fetchall()
    return resolve_real_invoice(question, rows)
