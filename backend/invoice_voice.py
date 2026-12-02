"""Read-only invoice request resolution for the RecallTech chat and voice assistant.

Supports DEMO invoices only, using already-recorded completed test sales.
No sale creation, invoice issuance or stock writes occur in this module.
The user must confirm a candidate in the frontend before a download link is shown.
"""

import re
from decimal import Decimal
from datetime import datetime

from psycopg.rows import dict_row
from db import get_connection
from smart_search import search_terms

_LATEST = re.compile(r"\b(last|latest|recent|newest|most recent)\b")


def _normalise(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _is_invoice_request(question):
    q = _normalise(question)
    return bool(re.search(r"\b(invoice|invoices)\b", q) and re.search(
        r"\b(create|make|generate|download|prepare|get|need|want|show|give|send|can|could|please|for|provide|print|email|kindly|of)\b", q
    ))


_STOP = {
    'hey', 'recall', 'recalltech', 'siri', 'please', 'can', 'could', 'you',
    'i', 'we', 'my', 'our', 'me', 'the', 'a', 'an', 'for', 'of', 'to', 'and',
    'make', 'create', 'generate', 'get', 'give', 'send', 'show', 'prepare',
    'need', 'want', 'download', 'invoice', 'invoices', 'sale', 'sales',
    'sold', 'device', 'devices', 'phone', 'phones', 'that', 'this', 'one',
    'on', 'from', 'was', 'did', 'today', 'yesterday', 'last', 'already',
    'test', 'demo', 'sample', 'number', 'id', 'no', 'transaction', 'order',
    'after', 'recently', 'just', 'it', 'is', 'with', 'at', 'by', 'now', 'an',
}


def _preview(sale):
    return {
        "sale_id": sale["sale_id"],
        "record_type": "test",
        "buyer": sale.get("shop_name") or sale.get("customer_name") or "Unrecorded buyer",
        "devices": sale["devices"],
        "total_amount": f"{Decimal(str(sale['total_amount'])):.2f}",
        "sold_at": sale["sold_at"].isoformat() if isinstance(sale.get("sold_at"), datetime) else str(sale.get("sold_at") or ""),
    }


def resolve_invoice_request(question, sales):
    """Pure resolver: sales is a list of sale dicts with devices:[{brand,model,...}]."""
    if not _is_invoice_request(question):
        return None

    q = _normalise(question)
    sale_id_match = re.search(
        r"\b(?:sale|transaction|order)\s*(?:number|no|id)?\s*#?\s*(\d+)\b",
        question,
        flags=re.IGNORECASE,
    )

    if sale_id_match:
        requested_id = int(sale_id_match.group(1))
        matches = [s for s in sales if s["sale_id"] == requested_id]
    else:
        # Every word the records know (devices and buyers). Unknown filler
        # words such as "provide" or "kindly" are ignored, not required.
        known_words = set()
        for sale in sales:
            for device in sale["devices"]:
                known_words.update(_normalise(" ".join(str(device.get(f) or "") for f in (
                    "brand", "model", "storage_capacity", "colour"))).split())
            known_words.update(_normalise(sale.get("customer_name") or "").split())
            known_words.update(_normalise(sale.get("shop_name") or "").split())
        kept, _ignored = search_terms(
            [w for w in q.split() if w not in _STOP], known_words)
        query_tokens = set(kept)
        if query_tokens:
            matches = []
            for sale in sales:
                device_tokens = set()
                for device in sale["devices"]:
                    device_tokens.update(_normalise(" ".join([
                        str(device.get("brand") or ""),
                        str(device.get("model") or ""),
                        str(device.get("storage_capacity") or ""),
                        str(device.get("colour") or ""),
                    ])).split())
                buyer_tokens = set(_normalise(sale.get("customer_name") or "").split())
                buyer_tokens.update(_normalise(sale.get("shop_name") or "").split())
                if query_tokens <= device_tokens or query_tokens <= buyer_tokens:
                    matches.append(sale)
        else:
            matches = sales[:5]

        # "invoice for my last sale" / "latest iPhone sale" -> most recent one.
        if _LATEST.search(q) and matches:
            matches = matches[:1]

    if not matches:
        return {"answer": "I couldn't find a matching completed demonstration sale. Please check the device model, buyer name or sale number."}

    if len(matches) > 1:
        return {
            "answer": "I found more than one demonstration sale. Choose the correct transaction before creating a PDF.",
            "invoice_action": "choices",
            "invoices": [_preview(s) for s in matches[:10]],
        }

    sale = _preview(matches[0])
    device_names = ", ".join(" ".join(filter(None, [d.get("brand"), d.get("model")])) for d in sale["devices"])
    return {
        "answer": (
            f"I found demonstration Sale #{sale['sale_id']}: {device_names}, "
            f"buyer {sale['buyer']}, total £{Decimal(sale['total_amount']):,.2f}. "
            "Please confirm the details before downloading the sample PDF. "
            "This is not a real invoice."
        ),
        "invoice_action": "confirm",
        "invoice": sale,
    }


def handle_invoice_question(question):
    """Query demo sales only when the utterance is an invoice request."""
    if not _is_invoice_request(question):
        return None

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""
                SELECT s.sale_id, s.total_amount, s.sold_at,
                       c.customer_name, c.shop_name,
                       si.device_id, si.sale_price,
                       d.brand, d.model, d.colour, d.storage_capacity
                FROM sales s
                JOIN sale_items si ON si.sale_id = s.sale_id
                JOIN devices d ON d.device_id = si.device_id
                LEFT JOIN customers c ON c.customer_id = s.customer_id
                WHERE s.sale_status = 'completed'
                  AND s.record_type = 'test'
                  AND d.record_type = 'test'
                ORDER BY s.sold_at DESC NULLS LAST, s.sale_id DESC, si.sale_item_id
                LIMIT 500
            """)
            rows = cur.fetchall()

    grouped = {}
    for row in rows:
        sale_id = row["sale_id"]
        if sale_id not in grouped:
            grouped[sale_id] = {
                "sale_id": sale_id,
                "total_amount": row["total_amount"],
                "sold_at": row["sold_at"],
                "customer_name": row["customer_name"],
                "shop_name": row["shop_name"],
                "devices": [],
            }
        grouped[sale_id]["devices"].append({
            "device_id": row["device_id"],
            "brand": row["brand"],
            "model": row["model"],
            "colour": row["colour"],
            "storage_capacity": row["storage_capacity"],
        })

    return resolve_invoice_request(question, list(grouped.values()))
