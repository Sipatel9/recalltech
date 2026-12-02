
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
import os

import invoice_api

now = datetime.now(timezone.utc)

# Fictional completed Real Business sale
sale = {
    "sale_id": 999999,
    "record_type": "real",
    "sale_status": "completed",
    "sold_at": now,
    "sale_channel": "direct",
    "total_amount": Decimal("350.00"),
    "customer_name": "TEST CUSTOMER",
    "shop_name": None,
    "billing_address": "123 Example Street | Bolton",
}

items = [{
    "device_id": 999999,
    "sale_price": Decimal("350.00"),
    "brand": "Apple",
    "model": "iPhone 14 Pro",
    "storage_capacity": "128GB",
    "colour": "Purple",
    "record_type": "real",
}]

expected_invoice = {
    "invoice_number": "RT-INV-000001",
    "issued_at": now,
}

# Simulate database responses without connecting to PostgreSQL
cursor = MagicMock()
cursor.fetchone.side_effect = [
    sale,
    None,
    expected_invoice,
]
cursor.fetchall.return_value = items

connection = MagicMock()
connection.__enter__.return_value = connection
connection.cursor.return_value.__enter__.return_value = cursor

seller_config = {
    "INVOICE_SELLER_NAME": "TEST ELECTRONICS",
    "INVOICE_SELLER_ADDRESS": "Example Street | Bolton",
    "INVOICE_SELLER_VAT_NUMBER": "",
}

with patch.object(
    invoice_api, "get_connection", return_value=connection
), patch.dict(os.environ, seller_config):

    result = invoice_api.issue_real_invoice(999999)

assert result["invoice_number"] == "RT-INV-000001"
assert result["already_issued"] is False

inserts = [
    call for call in cursor.execute.call_args_list
    if "INSERT INTO real_invoices" in call.args[0]
]

assert len(inserts) == 1

print("PASS: Real invoice issuance logic")
print("PASS: Invoice number returned")
print("PASS: Invoice insert prepared")
print("PASS: No PostgreSQL connection used")
print("No real invoice was created.")
