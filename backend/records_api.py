"""Fix mistakes safely: edit a device, edit or cancel a sale, delete a device
added by mistake, check for duplicate IMEI/serial, and full device history.

Rules
-----
* Every change stays inside the selected mode (Real or Demo).
* Every change is written to the device's history (device_events), so
  nothing changes silently.
* A sale is never deleted. Cancelling marks it 'cancelled', puts its
  devices back in stock and voids its Real invoice (if one was issued).
* Only a device that has never been sold can be deleted. A sold device is
  part of the sales record; cancel the sale first if it was a mistake.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from db import get_connection

router = APIRouter(tags=["Corrections"])

Mode = Literal["test", "real"]

EDITABLE_FIELDS = {
    "category": "Category",
    "brand": "Brand",
    "model": "Model",
    "colour": "Colour",
    "storage_capacity": "Storage",
    "imei": "IMEI",
    "serial_number": "Serial number",
    "device_condition": "Condition",
    "purchase_price": "Purchase price",
    "asking_price": "Asking price",
    "storage_id": "Location",
    "notes": "Notes",
    "status": "Status",
}

STATUS_LABELS = {"in_stock": "In stock", "reserved": "Reserved", "in_transit": "In transit", "sold": "Sold"}
EVENT_LABELS = {
    "registered": "Added to inventory",
    "listed": "Listed for sale",
    "reserved": "Reserved",
    "reservation_cancelled": "Reservation cancelled",
    "sold": "Sold",
    "returned": "Back in stock",
    "moved": "Moved",
    "corrected": "Details corrected",
}


def _luhn_ok(imei: str) -> bool:
    if len(imei) != 15 or not imei.isdigit():
        return False
    total = 0
    for i, ch in enumerate(imei):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _clean_identifier(value):
    if value is None:
        return None
    text = "".join(str(value).split())
    return text or None


def _show(field, value, locations):
    if value is None or value == "":
        return "none"
    if field in ("purchase_price", "asking_price"):
        return f"£{Decimal(str(value)):,.2f}"
    if field == "storage_id":
        return locations.get(value, f"location {value}")
    if field == "status":
        return STATUS_LABELS.get(value, str(value))
    if field == "device_condition":
        return str(value).replace("_", " ")
    return str(value)


def _who_has(cur, column, value, exclude_id=None):
    cur.execute(
        f"""
        SELECT device_id, brand, model, status, record_type
        FROM devices
        WHERE REPLACE(UPPER({column}), ' ', '') = REPLACE(UPPER(%s), ' ', '')
          AND (%s::bigint IS NULL OR device_id <> %s::bigint)
        LIMIT 1
        """,
        (value, exclude_id, exclude_id),
    )
    return cur.fetchone()


def _duplicate_message(row, label):
    where = "Real Business" if row["record_type"] == "real" else "Demo Mode"
    status = STATUS_LABELS.get(row["status"], row["status"])
    return (f"This {label} is already recorded for {row['brand']} {row['model']} "
            f"(device #{row['device_id']}, {status.lower()}, {where}).")


# ---------------------------------------------------------------------------
# Duplicate check (used while adding or editing a device)
# ---------------------------------------------------------------------------

@router.get("/devices/lookup")
def lookup_identifier(imei: str | None = None, serial: str | None = None, exclude_id: int | None = None):
    imei = _clean_identifier(imei)
    serial = _clean_identifier(serial)
    if not imei and not serial:
        return {"matches": []}
    matches = []
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                if imei:
                    row = _who_has(cur, "imei", imei, exclude_id)
                    if row:
                        matches.append({**row, "field": "imei", "message": _duplicate_message(row, "IMEI")})
                if serial:
                    row = _who_has(cur, "serial_number", serial, exclude_id)
                    if row:
                        matches.append({**row, "field": "serial_number",
                                        "message": _duplicate_message(row, "serial number")})
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to check for duplicates.")
    return {"matches": matches}


# ---------------------------------------------------------------------------
# Edit a device
# ---------------------------------------------------------------------------

class DeviceUpdate(BaseModel):
    record_type: Mode
    category: str | None = Field(default=None, min_length=1, max_length=60)
    brand: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=150)
    colour: str | None = None
    storage_capacity: str | None = None
    imei: str | None = None
    serial_number: str | None = None
    device_condition: Literal["new", "like_new", "good", "fair", "poor"] | None = None
    purchase_price: Decimal | None = Field(default=None, ge=0)
    asking_price: Decimal | None = Field(default=None, ge=0)
    storage_id: int | None = None
    notes: str | None = None
    status: Literal["in_stock", "reserved", "in_transit"] | None = None
    # Fields listed here are set to empty (None) on purpose.
    clear: list[Literal["colour", "storage_capacity", "imei", "serial_number",
                        "purchase_price", "asking_price", "storage_id", "notes"]] = []


@router.patch("/devices/{device_id}")
def update_device(device_id: int, change: DeviceUpdate):
    sent = change.model_dump(exclude_unset=True)
    sent.pop("record_type", None)
    clear = set(sent.pop("clear", []) or [])
    wanted = {k: v for k, v in sent.items() if k in EDITABLE_FIELDS and v is not None}
    for field in clear:
        wanted[field] = None
    for key in ("brand", "model", "colour", "storage_capacity", "notes"):
        if isinstance(wanted.get(key), str):
            wanted[key] = " ".join(wanted[key].split()) or None
    if "imei" in wanted:
        wanted["imei"] = _clean_identifier(wanted["imei"])
        if wanted["imei"] and not _luhn_ok(wanted["imei"]):
            raise HTTPException(status_code=400, detail="Please check the 15-digit IMEI.")
    if "serial_number" in wanted:
        wanted["serial_number"] = _clean_identifier(wanted["serial_number"])
        if wanted["serial_number"]:
            wanted["serial_number"] = wanted["serial_number"].upper()
    if not wanted:
        raise HTTPException(status_code=400, detail="Nothing to change.")

    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """SELECT d.*, sl.storage_name FROM devices d
                       LEFT JOIN storage_locations sl ON sl.storage_id = d.storage_id
                       WHERE d.device_id = %s FOR UPDATE OF d""",
                    (device_id,),
                )
                device = cur.fetchone()
                if device is None:
                    raise HTTPException(status_code=404, detail="Device not found.")
                if device["record_type"] != change.record_type:
                    raise HTTPException(status_code=403, detail="Device does not belong to the selected business mode.")

                if "status" in wanted and device["status"] == "sold":
                    raise HTTPException(
                        status_code=409,
                        detail="This device is sold. To put it back in stock, cancel its sale in Sales History.",
                    )
                if "category" in wanted:
                    cur.execute("SELECT 1 FROM product_categories WHERE category_key = %s AND is_active", (wanted["category"],))
                    if cur.fetchone() is None:
                        raise HTTPException(status_code=400, detail="Invalid or inactive product category.")

                cur.execute("SELECT storage_id, storage_name FROM storage_locations")
                locations = {r["storage_id"]: r["storage_name"] for r in cur.fetchall()}
                if wanted.get("storage_id") is not None and wanted["storage_id"] not in locations:
                    raise HTTPException(status_code=400, detail="Invalid storage location.")

                for field, label in (("imei", "IMEI"), ("serial_number", "serial number")):
                    if wanted.get(field):
                        other = _who_has(cur, field, wanted[field], device_id)
                        if other:
                            raise HTTPException(status_code=409, detail=_duplicate_message(other, label))

                changes = {}
                for field, value in wanted.items():
                    old = device.get(field)
                    same = (Decimal(str(old)) == Decimal(str(value))) if (
                        field in ("purchase_price", "asking_price") and old is not None and value is not None) else old == value
                    if not same:
                        changes[field] = (old, value)
                if not changes:
                    return {"message": "Nothing changed.", "device_id": device_id, "changes": []}

                assignments = ", ".join(f"{field} = %s" for field in changes)
                cur.execute(
                    f"UPDATE devices SET {assignments}, updated_at = NOW() WHERE device_id = %s",
                    (*[new for _, new in changes.values()], device_id),
                )

                described = [
                    f"{EDITABLE_FIELDS[f]}: {_show(f, old, locations)} → {_show(f, new, locations)}"
                    for f, (old, new) in changes.items() if f not in ("storage_id", "status")
                ]
                if described:
                    cur.execute(
                        """INSERT INTO device_events (device_id, event_type, description, old_status, new_status)
                           VALUES (%s, 'corrected', %s, %s, %s)""",
                        (device_id, "; ".join(described), device["status"], device["status"]),
                    )
                if "storage_id" in changes:
                    old, new = changes["storage_id"]
                    cur.execute(
                        """INSERT INTO device_events (device_id, event_type, description, old_status, new_status)
                           VALUES (%s, 'moved', %s, %s, %s)""",
                        (device_id, f"Moved from {_show('storage_id', old, locations) if old else 'Unassigned'} "
                                    f"to {_show('storage_id', new, locations) if new else 'Unassigned'}",
                         device["status"], device["status"]),
                    )
                if "status" in changes:
                    old, new = changes["status"]
                    event = "reserved" if new == "reserved" else (
                        "reservation_cancelled" if old == "reserved" else "corrected")
                    cur.execute(
                        """INSERT INTO device_events (device_id, event_type, description, old_status, new_status)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (device_id, event, f"Status: {STATUS_LABELS.get(old, old)} → {STATUS_LABELS.get(new, new)}", old, new),
                    )
            conn.commit()
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="That IMEI or serial number is already recorded on another device.")
    except ForeignKeyViolation:
        raise HTTPException(status_code=400, detail="Invalid category or storage location.")
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to save the changes.")

    return {
        "message": "Changes saved.",
        "device_id": device_id,
        "changes": [EDITABLE_FIELDS[f] for f in changes],
    }


# ---------------------------------------------------------------------------
# Delete a device added by mistake
# ---------------------------------------------------------------------------

@router.delete("/devices/{device_id}")
def delete_device(device_id: int, record_type: Mode):
    image_path = None
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM devices WHERE device_id = %s FOR UPDATE", (device_id,))
                device = cur.fetchone()
                if device is None:
                    raise HTTPException(status_code=404, detail="Device not found.")
                if device["record_type"] != record_type:
                    raise HTTPException(status_code=403, detail="Device does not belong to the selected business mode.")
                cur.execute(
                    """SELECT s.sale_id, s.sale_status FROM sale_items si JOIN sales s ON s.sale_id = si.sale_id
                       WHERE si.device_id = %s ORDER BY s.sale_id""",
                    (device_id,),
                )
                sales = cur.fetchall()
                if sales:
                    ids = ", ".join(f"#{s['sale_id']}" for s in sales)
                    raise HTTPException(
                        status_code=409,
                        detail=(f"This device is part of sale {ids}, so it can't be deleted - the sales record must stay. "
                                "If the sale was a mistake, cancel it in Sales History; the device then goes back in stock."),
                    )
                image_path = device.get("image_path")
                cur.execute("DELETE FROM device_events WHERE device_id = %s", (device_id,))
                cur.execute("DELETE FROM devices WHERE device_id = %s", (device_id,))
            conn.commit()
    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to delete the device.")

    if image_path:
        try:
            from device_photos import IMAGE_DIR
            photo = IMAGE_DIR / Path(image_path).name
            if photo.is_file():
                photo.unlink()
        except Exception:
            pass
    return {"message": f"Device #{device_id} deleted.", "device_id": device_id}


# ---------------------------------------------------------------------------
# Full device history
# ---------------------------------------------------------------------------

@router.get("/devices/{device_id}/history")
def device_history(device_id: int, record_type: Mode):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """SELECT e.event_id, e.event_type, e.description, e.old_status, e.new_status,
                              e.sale_id, e.event_time
                       FROM device_events e JOIN devices d ON d.device_id = e.device_id
                       WHERE e.device_id = %s AND d.record_type = %s
                       ORDER BY e.event_time DESC, e.event_id DESC""",
                    (device_id, record_type),
                )
                rows = cur.fetchall()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to load the device history.")
    return {
        "device_id": device_id,
        "events": [
            {
                "event_id": r["event_id"],
                "event_type": r["event_type"],
                "label": EVENT_LABELS.get(r["event_type"], r["event_type"].replace("_", " ").capitalize()),
                "description": r["description"],
                "sale_id": r["sale_id"],
                "event_time": r["event_time"].isoformat() if r["event_time"] else None,
            }
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------
# Edit a sale (buyer details, channel, prices) - only before an invoice
# ---------------------------------------------------------------------------

class SaleItemPrice(BaseModel):
    device_id: int
    sale_price: Decimal = Field(ge=0, decimal_places=2)


class SaleUpdate(BaseModel):
    record_type: Mode
    customer_name: str | None = Field(default=None, min_length=1, max_length=200)
    customer_type: Literal["shopkeeper", "individual"] | None = None
    shop_name: str | None = None
    billing_address: str | None = None
    phone_number: str | None = None
    sale_channel: Literal["facebook", "shopkeeper", "direct", "other"] | None = None
    items: list[SaleItemPrice] | None = None


def _locked_sale(cur, sale_id, record_type):
    cur.execute(
        """SELECT s.*, c.customer_name, c.shop_name, c.billing_address, c.customer_type, c.phone_number
           FROM sales s LEFT JOIN customers c ON c.customer_id = s.customer_id
           WHERE s.sale_id = %s FOR UPDATE OF s""",
        (sale_id,),
    )
    sale = cur.fetchone()
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found.")
    if sale["record_type"] != record_type:
        raise HTTPException(status_code=403, detail="Sale does not belong to the selected business mode.")
    return sale


@router.patch("/sales/{sale_id}")
def update_sale(sale_id: int, change: SaleUpdate):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                sale = _locked_sale(cur, sale_id, change.record_type)
                if sale["sale_status"] != "completed":
                    raise HTTPException(status_code=409, detail="Only completed sales can be edited.")
                cur.execute("SELECT invoice_number, invoice_status FROM real_invoices WHERE sale_id = %s", (sale_id,))
                invoice = cur.fetchone()
                if invoice and invoice["invoice_status"] == "issued":
                    raise HTTPException(
                        status_code=409,
                        detail=(f"Invoice {invoice['invoice_number']} has already been issued for this sale, so it can't be edited. "
                                "If it's wrong, cancel the sale (this voids the invoice) and record it again."),
                    )
                notes = []
                customer = {}
                for field in ("customer_name", "customer_type", "shop_name", "billing_address", "phone_number"):
                    value = getattr(change, field)
                    if value is not None:
                        value = " ".join(value.split()) if field != "billing_address" else value.strip()
                        customer[field] = value or None
                if "customer_name" in customer and not customer["customer_name"]:
                    raise HTTPException(status_code=400, detail="The buyer's name can't be empty.")
                if customer and sale["customer_id"]:
                    cur.execute(
                        "UPDATE customers SET " + ", ".join(f"{f} = %s" for f in customer) + " WHERE customer_id = %s",
                        (*customer.values(), sale["customer_id"]),
                    )
                    notes.append("buyer details")
                if change.sale_channel and change.sale_channel != sale["sale_channel"]:
                    cur.execute("UPDATE sales SET sale_channel = %s WHERE sale_id = %s", (change.sale_channel, sale_id))
                    notes.append("channel")
                if change.items:
                    cur.execute("SELECT device_id, sale_price FROM sale_items WHERE sale_id = %s", (sale_id,))
                    current = {r["device_id"]: r["sale_price"] for r in cur.fetchall()}
                    for item in change.items:
                        if item.device_id not in current:
                            raise HTTPException(status_code=400, detail=f"Device #{item.device_id} is not part of this sale.")
                    for item in change.items:
                        if Decimal(str(current[item.device_id])) != item.sale_price:
                            cur.execute("UPDATE sale_items SET sale_price = %s WHERE sale_id = %s AND device_id = %s",
                                        (item.sale_price, sale_id, item.device_id))
                            cur.execute(
                                """INSERT INTO device_events (device_id, event_type, description, old_status, new_status, sale_id)
                                   VALUES (%s, 'corrected', %s, 'sold', 'sold', %s)""",
                                (item.device_id, f"Sale price: £{Decimal(str(current[item.device_id])):,.2f} → £{item.sale_price:,.2f}", sale_id),
                            )
                            notes.append(f"price of device #{item.device_id}")
                    cur.execute("SELECT COALESCE(SUM(sale_price), 0) AS total FROM sale_items WHERE sale_id = %s", (sale_id,))
                    cur.execute("UPDATE sales SET total_amount = %s WHERE sale_id = %s", (cur.fetchone()["total"], sale_id))
            conn.commit()
    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to save the sale changes.")
    return {"message": "Sale updated." if notes else "Nothing changed.", "sale_id": sale_id, "changed": notes}


# ---------------------------------------------------------------------------
# Cancel a sale
# ---------------------------------------------------------------------------

class SaleCancel(BaseModel):
    record_type: Mode
    reason: str | None = Field(default=None, max_length=300)


@router.post("/sales/{sale_id}/cancel")
def cancel_sale(sale_id: int, request: SaleCancel):
    reason = " ".join((request.reason or "").split())
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                sale = _locked_sale(cur, sale_id, request.record_type)
                if sale["sale_status"] == "cancelled":
                    return {"message": f"Sale #{sale_id} was already cancelled.", "sale_id": sale_id, "devices_returned": []}
                if sale["sale_status"] != "completed":
                    raise HTTPException(status_code=409, detail="Only completed sales can be cancelled.")

                cur.execute(
                    """SELECT si.device_id, d.status, d.brand, d.model FROM sale_items si
                       JOIN devices d ON d.device_id = si.device_id
                       WHERE si.sale_id = %s ORDER BY si.sale_item_id FOR UPDATE OF d""",
                    (sale_id,),
                )
                items = cur.fetchall()
                returned = []
                for item in items:
                    # Only put it back if this sale is what made it 'sold'.
                    cur.execute(
                        """SELECT 1 FROM sale_items si JOIN sales s ON s.sale_id = si.sale_id
                           WHERE si.device_id = %s AND s.sale_id <> %s AND s.sale_status = 'completed'""",
                        (item["device_id"], sale_id),
                    )
                    sold_elsewhere = cur.fetchone() is not None
                    if item["status"] == "sold" and not sold_elsewhere:
                        cur.execute("UPDATE devices SET status = 'in_stock', updated_at = NOW() WHERE device_id = %s",
                                    (item["device_id"],))
                        returned.append(item["device_id"])
                    cur.execute(
                        """INSERT INTO device_events (device_id, event_type, description, old_status, new_status, sale_id)
                           VALUES (%s, 'returned', %s, %s, %s, %s)""",
                        (item["device_id"],
                         f"Sale #{sale_id} cancelled" + (f": {reason}" if reason else "") + ("" if item["device_id"] in returned else " (status unchanged)"),
                         item["status"], "in_stock" if item["device_id"] in returned else item["status"], sale_id),
                    )

                note = f"Cancelled" + (f": {reason}" if reason else "")
                cur.execute(
                    """UPDATE sales SET sale_status = 'cancelled',
                              notes = CASE WHEN COALESCE(notes, '') = '' THEN %s ELSE notes || E'\\n' || %s END
                       WHERE sale_id = %s""",
                    (note, note, sale_id),
                )
                cur.execute(
                    "UPDATE real_invoices SET invoice_status = 'void' WHERE sale_id = %s AND invoice_status = 'issued' RETURNING invoice_number",
                    (sale_id,),
                )
                voided = cur.fetchone()
            conn.commit()
    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to cancel the sale.")

    text = f"Sale #{sale_id} cancelled. {len(returned)} device{'s' if len(returned) != 1 else ''} back in stock."
    if voided:
        text += f" Invoice {voided['invoice_number']} has been voided."
    return {"message": text, "sale_id": sale_id, "devices_returned": returned,
            "voided_invoice": voided["invoice_number"] if voided else None}
