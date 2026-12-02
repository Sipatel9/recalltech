
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from real_invoice_pdf import make_real_invoice_pdf

# Fictional seller information
seller = {
    "name": "SAMPLE ELECTRONICS - TEST ONLY",
    "address": "123 Example Street | Bolton | BL1 1ZZ",
    "phone": "01234 000000",
    "email": "sample@example.com",
    "vat_number": "",
}

# Fictional customer and transaction
sale = {
    "sale_id": 999999,
    "sold_at": datetime(2026, 11, 4, 14, 30),
    "issued_at": datetime(2026, 11, 5, 10, 0),
    "customer_name": "TEST CUSTOMER",
    "shop_name": "Example Mobile Shop",
    "billing_address": "45 Sample Road | Manchester | M1 1AA",
    "total_amount": Decimal("600.00"),
}

# Two fictional devices to test the invoice layout
items = [
    {
        "device_id": 90001,
        "brand": "Apple",
        "model": "iPhone 14 Pro",
        "storage_capacity": "128GB",
        "colour": "Deep Purple",
        "sale_price": Decimal("350.00"),
    },
    {
        "device_id": 90002,
        "brand": "Samsung",
        "model": "Galaxy S23",
        "storage_capacity": "256GB",
        "colour": "Black",
        "sale_price": Decimal("250.00"),
    },
]

pdf_buffer = make_real_invoice_pdf(
    sale=sale,
    items=items,
    seller=seller,
    invoice_number="PREVIEW-NOT-VALID",
)

output = Path(__file__).with_name(
    "SAMPLE_PREMIUM_INVOICE.pdf"
)

output.write_bytes(pdf_buffer.getvalue())

print("Sample premium invoice created successfully!")
print(output)
