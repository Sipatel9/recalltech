
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import invoice_api

# Fictional invoice record
invoice = {
    "sale_id": 999999,
    "invoice_number": "PREVIEW-NOT-VALID",
    "issued_at": datetime(2026, 11, 5, tzinfo=timezone.utc),
    "invoice_status": "issued",

    "seller_snapshot": {
        "name": "SAMPLE ELECTRONICS - TEST ONLY",
        "address": "123 Example Street | Bolton",
        "phone": "01234 000000",
        "email": "sample@example.com",
        "vat_number": "",
    },

    "customer_snapshot": {
        "customer_name": "TEST CUSTOMER",
        "shop_name": "Example Mobile Shop",
        "billing_address": "45 Sample Road | Manchester",
    },

    "items_snapshot": [
        {
            "device_id": 90001,
            "brand": "Apple",
            "model": "iPhone 14 Pro",
            "storage_capacity": "128GB",
            "colour": "Purple",
            "sale_price": "350.00",
        },
        {
            "device_id": 90002,
            "brand": "Samsung",
            "model": "Galaxy S23",
            "storage_capacity": "256GB",
            "colour": "Black",
            "sale_price": "250.00",
        },
    ],

    "sale_date": datetime(2026, 11, 4, tzinfo=timezone.utc),
    "sale_channel": "direct",
    "total_amount": Decimal("600.00"),
}

# Simulate an existing PostgreSQL invoice.
cursor = MagicMock()
cursor.fetchone.return_value = invoice

connection = MagicMock()
connection.__enter__.return_value = connection
connection.cursor.return_value.__enter__.return_value = cursor

with patch.object(
    invoice_api,
    "get_connection",
    return_value=connection
):
    response = invoice_api.download_real_invoice(999999)

assert response.media_type == "application/pdf"

async def read_pdf():
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(
            chunk if isinstance(chunk, bytes)
            else chunk.encode()
        )
    return b"".join(chunks)

pdf_data = asyncio.run(read_pdf())

assert pdf_data.startswith(b"%PDF-")
assert len(pdf_data) > 1000

# Confirm this request did not insert or update records.
queries = [
    call.args[0].upper()
    for call in cursor.execute.call_args_list
]

assert not any(
    "INSERT INTO" in query
    or "UPDATE " in query
    or "DELETE FROM" in query
    for query in queries
)

output = Path(__file__).with_name(
    "PREVIEW_ISSUED_INVOICE_OFFLINE.pdf"
)

output.write_bytes(pdf_data)

print("PASS: Existing invoice retrieved")
print("PASS: Premium PDF generated")
print("PASS: PDF contains valid file header")
print("PASS: No database writes performed")
print("PASS: PostgreSQL was not contacted")
print("Saved preview:", output)
