"""Fixing mistakes: edit / delete devices, edit / cancel sales, history, duplicates."""
from decimal import Decimal

import pytest
from fastapi import HTTPException

import invoice_api
import invoice_history_api
import records_api as records
import sales
from conftest import run_sql, sql_value


def _error(call):
    with pytest.raises(HTTPException) as error:
        call()
    return error.value


# --- Edit a device -------------------------------------------------------

def test_edit_device_saves_and_records_history():
    result = records.update_device(21, records.DeviceUpdate(
        record_type="real", asking_price=Decimal("540"), storage_id=3, colour="Phantom Black"))

    assert set(result["changes"]) == {"Asking price", "Location", "Colour"}
    assert sql_value("SELECT asking_price FROM devices WHERE device_id = 21") == Decimal("540")

    events = records.device_history(21, "real")["events"]
    types = {e["event_type"] for e in events}
    assert {"corrected", "moved"} <= types
    assert any("£560.00 → £540.00" in (e["description"] or "") for e in events)
    assert any("Shelf A to Box 3" in (e["description"] or "") for e in events)


def test_edit_with_no_real_change_does_nothing():
    result = records.update_device(21, records.DeviceUpdate(record_type="real", asking_price=Decimal("560.00")))
    assert result["changes"] == []
    assert sql_value("SELECT count(*) FROM device_events WHERE device_id = 21") == 0


def test_duplicate_serial_is_blocked_even_with_spaces_and_lower_case():
    error = _error(lambda: records.update_device(21, records.DeviceUpdate(record_type="real", serial_number="f2lx k9qwerty")))
    assert error.status_code == 409
    assert "already recorded" in error.detail


def test_invalid_imei_is_blocked():
    error = _error(lambda: records.update_device(21, records.DeviceUpdate(record_type="real", imei="123456789012345")))
    assert error.status_code == 400


def test_sold_device_status_cannot_be_edited():
    error = _error(lambda: records.update_device(20, records.DeviceUpdate(record_type="real", status="in_stock")))
    assert error.status_code == 409
    assert "cancel its sale" in error.detail


def test_reserve_and_clear_a_price():
    records.update_device(22, records.DeviceUpdate(record_type="real", status="reserved"))
    assert sql_value("SELECT status FROM devices WHERE device_id = 22") == "reserved"
    assert sql_value("SELECT event_type FROM device_events WHERE device_id = 22") == "reserved"

    records.update_device(22, records.DeviceUpdate(record_type="real", clear=["asking_price"]))
    assert sql_value("SELECT asking_price FROM devices WHERE device_id = 22") is None


def test_real_and_demo_records_cannot_be_mixed():
    assert _error(lambda: records.update_device(21, records.DeviceUpdate(record_type="test", colour="Red"))).status_code == 403
    assert _error(lambda: records.delete_device(21, "test")).status_code == 403
    assert _error(lambda: records.cancel_sale(31, records.SaleCancel(record_type="test"))).status_code == 403


# --- Duplicate check while adding a device ------------------------------

def test_lookup_finds_existing_imei_and_serial():
    by_imei = records.lookup_identifier(imei="356789012345678")["matches"]
    assert by_imei[0]["device_id"] == 20

    by_serial = records.lookup_identifier(serial="F2LX K9QW ERTY")["matches"]
    assert by_serial[0]["device_id"] == 22

    assert records.lookup_identifier(imei="356789012345678", exclude_id=20)["matches"] == []


# --- Delete a device ------------------------------------------------------

def test_unsold_device_can_be_deleted_with_its_history():
    run_sql("INSERT INTO devices (device_id, category, brand, model, device_condition, record_type) "
            "VALUES (43, 'phone', 'Mistake', 'Entry', 'good', 'real')")
    run_sql("INSERT INTO device_events (device_id, event_type) VALUES (43, 'registered')")

    records.delete_device(43, "real")

    assert sql_value("SELECT count(*) FROM devices WHERE device_id = 43") == 0
    assert sql_value("SELECT count(*) FROM device_events WHERE device_id = 43") == 0


def test_sold_device_cannot_be_deleted():
    error = _error(lambda: records.delete_device(20, "real"))
    assert error.status_code == 409
    assert "part of sale #31" in error.detail


# --- Edit a sale ------------------------------------------------------------

def test_edit_sale_before_invoice_updates_buyer_and_total():
    records.update_sale(31, records.SaleUpdate(
        record_type="real", billing_address="1 Test Street, Bolton BL1",
        items=[records.SaleItemPrice(device_id=20, sale_price=Decimal("610"))]))

    assert sql_value("SELECT total_amount FROM sales WHERE sale_id = 31") == Decimal("610")
    assert sql_value("SELECT billing_address FROM customers WHERE customer_id = 1") == "1 Test Street, Bolton BL1"


def test_edit_sale_is_blocked_after_invoice():
    error = _error(lambda: records.update_sale(29, records.SaleUpdate(record_type="real", shop_name="Changed")))
    assert error.status_code == 409
    assert "already been issued" in error.detail


# --- Cancel a sale ------------------------------------------------------------

def test_cancel_sale_returns_stock_and_voids_invoice():
    invoice_api.issue_real_invoice(31)

    result = records.cancel_sale(31, records.SaleCancel(record_type="real", reason="Customer returned it"))

    assert result["devices_returned"] == [20]
    assert result["voided_invoice"]
    assert sql_value("SELECT status FROM devices WHERE device_id = 20") == "in_stock"
    assert sql_value("SELECT sale_status FROM sales WHERE sale_id = 31") == "cancelled"
    assert sql_value("SELECT invoice_status FROM real_invoices WHERE sale_id = 31") == "void"
    assert sql_value("SELECT event_type FROM device_events WHERE device_id = 20 AND sale_id = 31") == "returned"

    # The sale is kept (cancelled), but no longer listed as a completed sale.
    assert 31 not in {r["sale_id"] for r in invoice_history_api.list_real_sales()["sales"]}


def test_cancelling_twice_is_harmless():
    records.cancel_sale(31, records.SaleCancel(record_type="real"))
    again = records.cancel_sale(31, records.SaleCancel(record_type="real"))
    assert "already cancelled" in again["message"]


def test_returned_device_can_be_sold_again():
    records.cancel_sale(31, records.SaleCancel(record_type="real"))
    sales.record_sale(sales.SaleCreate(
        customer_name="New Buyer", customer_type="individual", sale_channel="direct", record_type="real",
        items=[sales.SaleItem(device_id=20, sale_price=Decimal("590"))]))
    assert sql_value("SELECT status FROM devices WHERE device_id = 20") == "sold"
