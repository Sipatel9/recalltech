"""Sales, bulk sales, Sales History and Real invoices."""
from decimal import Decimal

import pytest
from fastapi import HTTPException

import invoice_api
import invoice_history_api
import sales
from conftest import read_streaming_body, run_sql, sql_value


def _add_bulk_test_stock():
    """Two identical phones and one tablet, all in stock (fictional)."""
    run_sql(
        "INSERT INTO devices (device_id, category, brand, model, colour, storage_capacity, serial_number, "
        "device_condition, status, purchase_price, asking_price, storage_id, record_type) VALUES "
        "(40, 'phone', 'Samsung', 'Galaxy S23', 'Black', '128GB', 'R5CWTESTAA1', 'good', 'in_stock', 300, 420, 1, 'real'), "
        "(41, 'phone', 'Samsung', 'Galaxy S23', 'Black', '128GB', 'R5CWTESTAA2', 'good', 'in_stock', 300, 420, 2, 'real'), "
        "(42, 'tablet', 'Apple', 'iPad 10', 'Silver', '64GB', NULL, 'good', 'in_stock', 200, 300, 3, 'real')"
    )


def _bulk_sale():
    return sales.record_sale(sales.SaleCreate(
        customer_name="Bulk Buyer", customer_type="shopkeeper", shop_name="Bulk Shop",
        billing_address="9 Bulk Road, Bolton", sale_channel="shopkeeper", record_type="real",
        items=[sales.SaleItem(device_id=40, sale_price=Decimal("410")),
               sales.SaleItem(device_id=42, sale_price=Decimal("290"))],
    ))


def test_sales_history_lists_device_names():
    rows = invoice_history_api.list_real_sales()["sales"]
    sale = next(r for r in rows if r["sale_id"] == 31)
    assert sale["device_names"] == "Apple iPhone 14"
    assert sale["device_count"] == 1


def test_sales_history_never_shows_demo_sales():
    ids = {r["sale_id"] for r in invoice_history_api.list_real_sales()["sales"]}
    assert 5 not in ids


def test_bulk_sale_sells_only_the_chosen_identical_phone():
    _add_bulk_test_stock()
    result = _bulk_sale()

    assert result["total_amount"] == "700.00"
    assert sql_value("SELECT status FROM devices WHERE device_id = 40") == "sold"
    assert sql_value("SELECT status FROM devices WHERE device_id = 41") == "in_stock"   # the identical twin stays
    assert sql_value("SELECT status FROM devices WHERE device_id = 42") == "sold"

    row = next(r for r in invoice_history_api.list_real_sales()["sales"] if r["sale_id"] == result["sale_id"])
    assert row["device_count"] == 2
    assert row["device_names"] == "Samsung Galaxy S23, Apple iPad 10"


def test_selling_an_already_sold_device_is_refused():
    with pytest.raises(HTTPException) as error:
        sales.record_sale(sales.SaleCreate(
            customer_name="Someone", customer_type="individual", sale_channel="direct", record_type="real",
            items=[sales.SaleItem(device_id=20, sale_price=Decimal("500"))],
        ))
    assert error.value.status_code in (400, 409)


def test_invoice_lists_every_item_serial_and_total():
    _add_bulk_test_stock()
    sale_id = _bulk_sale()["sale_id"]

    issued = invoice_api.issue_real_invoice(sale_id)
    assert issued["invoice_number"]

    assert sql_value("SELECT jsonb_array_length(items_snapshot) FROM real_invoices WHERE sale_id = %s", (sale_id,)) == 2
    assert sql_value("SELECT total_amount FROM real_invoices WHERE sale_id = %s", (sale_id,)) == Decimal("700")
    assert sql_value(
        "SELECT items_snapshot->0->>'serial_number' FROM real_invoices WHERE sale_id = %s", (sale_id,)
    ) == "R5CWTESTAA1"

    pdf = read_streaming_body(invoice_api.download_real_invoice(sale_id))
    assert pdf.startswith(b"%PDF")


def test_issuing_twice_returns_the_same_invoice():
    first = invoice_api.issue_real_invoice(31)
    second = invoice_api.issue_real_invoice(31)
    assert first["invoice_number"] == second["invoice_number"]
    assert sql_value("SELECT count(*) FROM real_invoices WHERE sale_id = 31") == 1


def test_invoice_needs_a_billing_address():
    # Sale 30's buyer has no billing address recorded.
    with pytest.raises(HTTPException) as error:
        invoice_api.issue_real_invoice(30)
    assert error.value.status_code == 409
