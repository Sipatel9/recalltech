r"""RecallTech invoice integration test using isolated PostgreSQL TEMP tables.

Run from the project root:
    backend\.venv\Scripts\python.exe backend\test_invoice_postgres_integration.py

No real sale, customer, device, or invoice is inserted. This test is NOT a
substitute for later end-to-end testing of the running FastAPI application.
"""

import asyncio
import os
from contextlib import contextmanager
from unittest.mock import patch
from decimal import Decimal
import invoice_api
from db import get_connection


async def collect_pdf(response):
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk.encode() if isinstance(chunk, str) else chunk)
    return b"".join(chunks)


# Open ONE real PostgreSQL connection. Do not use `with conn:` here, because
# psycopg commits on a successful connection-context exit.
conn = get_connection()


@contextmanager
def isolated_connection():
    # invoice_api uses `with get_connection() as conn:`. Yield the existing
    # connection WITHOUT entering its own context manager or committing.
    yield conn


try:
    with conn.cursor() as cur:
        # Read only: select a permitted category and condition from existing stock.
        cur.execute("""
            SELECT category, device_condition, storage_id
            FROM public.devices
            ORDER BY device_id
            LIMIT 1
        """)
        template = cur.fetchone()
        if template is None:
            raise RuntimeError("No device exists to provide valid test category/condition values.")
        category, condition, storage_id = template

        # Preserve the initial count to verify the permanent invoice table
        # hasn't changed. No test code writes to public tables.
        cur.execute("SELECT COUNT(*) FROM public.real_invoices")
        original_invoice_count = cur.fetchone()[0]

        # Temporary copies do not copy foreign keys or permanent ID sequences.
        # Provide explicit IDs to avoid consuming any real ID sequences.
        for table in ("customers", "devices", "sales", "sale_items"):
            cur.execute(
                f"CREATE TEMP TABLE {table} "
                f"(LIKE public.{table} INCLUDING CONSTRAINTS) ON COMMIT DROP"
            )

        # INCLUDING ALL copies the generated invoice number and creates a new,
        # separate TEMP identity sequence rather than using the real one.
        cur.execute("""
            CREATE TEMP TABLE real_invoices
            (LIKE public.real_invoices INCLUDING ALL)
            ON COMMIT DROP
        """)

        # All unqualified SQL in invoice_api now resolves to TEMP tables.
        cur.execute("SET LOCAL search_path TO pg_temp, public")
        for table in ("customers", "devices", "sales", "sale_items", "real_invoices"):
            cur.execute("SELECT to_regclass(%s) = to_regclass(%s)",
                        (table, f"pg_temp.{table}"))
            if cur.fetchone()[0] is not True:
                raise RuntimeError(f"Temporary table was not selected: {table}")

        cur.execute("""
            INSERT INTO customers (
                customer_id, customer_name, customer_type,
                billing_address, created_at
            ) VALUES (
                900000001, 'ISOLATED TEST BUYER', 'individual',
                '123 Example Street | Bolton', NOW()
            )
        """)

        # updated_at is NOT NULL in the actual devices schema.
        cur.execute("""
            INSERT INTO devices (
                device_id, category, brand, model, device_condition,
                storage_id, status, record_type, purchase_price,
                asking_price, created_at, updated_at
            ) VALUES (
                900000001, %s, 'TEST ONLY', 'INVOICE INTEGRATION TEST',
                %s, %s, 'sold', 'real', 200.00, 350.00, NOW(), NOW()
            )
        """, (category, condition, storage_id))

        cur.execute("""
            INSERT INTO sales (
                sale_id, customer_id, sale_channel, sale_status,
                total_amount, sold_at, record_type, created_at
            ) VALUES (
                900000001, 900000001, 'direct', 'completed',
                350.00, NOW(), 'real', NOW()
            )
        """)

        cur.execute("""
            INSERT INTO sale_items (
                sale_item_id, sale_id, device_id, sale_price
            ) VALUES (900000001, 900000001, 900000001, 350.00)
        """)

    # Fictional seller data is supplied ONLY to this test, not saved to .env.
    seller_config = {
        "INVOICE_SELLER_NAME": "ISOLATED TEST ELECTRONICS",
        "INVOICE_SELLER_ADDRESS": "1 Test Street | Bolton",
        "INVOICE_SELLER_PHONE": "",
        "INVOICE_SELLER_EMAIL": "",
        "INVOICE_SELLER_VAT_NUMBER": "",
    }

    with (
        patch.object(invoice_api, "get_connection", new=isolated_connection),
        patch.dict(os.environ, seller_config),
    ):
        first = invoice_api.issue_real_invoice(900000001)
        second = invoice_api.issue_real_invoice(900000001)
        response = invoice_api.download_real_invoice(900000001)
        pdf_data = asyncio.run(collect_pdf(response))

    assert first["already_issued"] is False
    assert second["already_issued"] is True
    assert first["invoice_number"] == second["invoice_number"]
    assert first["invoice_number"].startswith("RT-INV-")
    assert response.media_type == "application/pdf"
    assert pdf_data.startswith(b"%PDF-")
    assert len(pdf_data) > 1000

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM pg_temp.real_invoices")
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT COUNT(*) FROM public.real_invoices")
        assert cur.fetchone()[0] == original_invoice_count

    print("PASS: PostgreSQL TEMP test records created")
    print("PASS: Invoice issued using real PostgreSQL queries")
    print("PASS: Repeat issuance returned the same invoice")
    print("PASS: Premium PDF generated from saved invoice snapshot")
    
    # Verify Real Business Sales History using TEMP records.
    import invoice_history_api
    from contextlib import contextmanager
    from unittest.mock import patch

    @contextmanager
    def history_test_connection():
        yield conn

    with patch.object(
        invoice_history_api,
        "get_connection",
        new=history_test_connection
    ):
        history = invoice_history_api.list_real_sales()

    matching_sales = [
        sale for sale in history["sales"]
        if sale["sale_id"] == 900000001
    ]

    assert len(matching_sales) == 1, history

    history_sale = matching_sales[0]

    assert history_sale["customer_name"] == "ISOLATED TEST BUYER"
    assert history_sale["billing_address"] == "123 Example Street | Bolton"
    assert history_sale["invoice_number"] == first["invoice_number"]
    assert history_sale["invoice_status"] == "issued"
    assert history_sale["invoice_issued_at"] is not None
    assert str(history_sale["total_amount"]) == "350.00"

    print("PASS: Real sales history returns the issued invoice and billing address")
    
    # Check that voided invoices cannot be downloaded or reissued.
    from fastapi import HTTPException

    with conn.cursor() as cur:
        cur.execute("""
            UPDATE pg_temp.real_invoices
            SET invoice_status = 'void'
            WHERE sale_id = 900000001
        """)

    with patch.object(
        invoice_api,
        "get_connection",
        new=history_test_connection
    ):
        try:
            invoice_api.download_real_invoice(900000001)
            raise AssertionError("Voided invoice download was allowed.")
        except HTTPException as exc:
            assert exc.status_code == 409

        try:
            invoice_api.issue_real_invoice(900000001)
            raise AssertionError("Voided invoice was reissued.")
        except HTTPException as exc:
            assert exc.status_code == 409

    print("PASS: Voided invoice download and reissuance blocked")

     
    # Test financial reports using temporary PostgreSQL data.
    import financial_reports

    with patch.object(
        financial_reports,
        "get_connection",
        new=history_test_connection
    ):
        financial = financial_reports.financial_summary(
            record_type="real"
        )

        demo_financial = financial_reports.financial_summary(
            record_type="test"
        )

    totals = financial["all_time"]

    assert totals["transactions"] == 1
    assert totals["devices_sold"] == 1
    assert Decimal(totals["revenue"]) == Decimal("350.00")
    assert Decimal(totals["known_purchase_costs"]) == Decimal("200.00")
    assert Decimal(totals["gross_profit"]) == Decimal("150.00")
    assert totals["missing_purchase_costs"] == 0

    assert len(financial["by_channel"]) == 1
    assert financial["by_channel"][0]["channel"] == "direct"

    assert demo_financial["all_time"]["transactions"] == 0
    assert demo_financial["all_time"]["revenue"] == "0.00"

    print("PASS: Financial revenue and purchase costs calculated")
    print("PASS: Gross profit correctly calculated")
    print("PASS: Direct sales channel calculated")
    print("PASS: Demo data excluded from real financial reports")
    
    # Test a sold device with a missing purchase cost.
    # Update TEMP data only, never actual business devices.
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE pg_temp.devices
            SET purchase_price = NULL
            WHERE device_id = 900000001
        """)
        assert cur.rowcount == 1

    with patch.object(
        financial_reports,
        "get_connection",
        new=history_test_connection
    ):
        missing_summary = financial_reports.financial_summary(
            record_type="real"
        )

        missing_monthly = financial_reports.monthly_financial_report(
            record_type="real"
        )

    totals = missing_summary["all_time"]

    assert Decimal(totals["revenue"]) == Decimal("350.00")
    assert totals["known_purchase_costs"] == "0.00"
    assert totals["gross_profit"] is None
    assert totals["missing_purchase_costs"] == 1

    month = missing_monthly["current_month"]

    assert Decimal(month["revenue"]) == Decimal("350.00")
    assert month["gross_profit"] is None
    assert month["missing_purchase_costs"] == 1

    print("PASS: Missing purchase cost detected")
    print("PASS: Incomplete gross profit correctly reported")
    print("PASS: Monthly financial report handles missing costs")

    print("PASS: Permanent invoice count unchanged")
    print("Temporary test invoice:", first["invoice_number"])

finally:
    # The API's connection context was deliberately bypassed, so no commit
    # can occur. Roll back every test insert/table and close the connection.
    conn.rollback()
    conn.close()
    print("PostgreSQL test transaction rolled back.")
