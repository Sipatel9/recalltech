"""RecallTech demo invoice PDFs.

Read-only: never creates a sale, alters stock or edits invoice records.
For safety, this first version only produces documents for completed TEST sales.
Real invoices need the seller's verified legal/business details first.
"""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape
import os
from db import get_connection
from real_invoice_pdf import make_real_invoice_pdf

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
)

from db import get_connection
from psycopg.types.json import Jsonb

router = APIRouter(prefix="/invoices", tags=["Invoices"])

NAVY = colors.HexColor("#142B4B")
BLUE = colors.HexColor("#2563EB")
MUTED = colors.HexColor("#667892")
PALE = colors.HexColor("#EFF5FF")
BORDER = colors.HexColor("#DCE6F4")


def money(value):
    return f"£{Decimal(str(value)):,.2f}"  # Helvetica may lack GBP? £ is supported.


def text(value):
    return escape(str(value) if value is not None else "")


def make_demo_invoice_pdf(sale, items):
    buffer = BytesIO()
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=(210 * mm, 297 * mm),
        rightMargin=19 * mm,
        leftMargin=19 * mm,
        topMargin=24 * mm,
        bottomMargin=24 * mm,
        title=f"RecallTech Demo Invoice DEMO-{sale['sale_id']:05d}",
        author="RecallTech",
    )

    title_style = ParagraphStyle(
        "title", fontName="Helvetica-Bold", fontSize=23,
        leading=28, textColor=NAVY,
    )
    brand_style = ParagraphStyle(
        "brand", fontName="Helvetica-Bold", fontSize=11,
        leading=16, textColor=BLUE,
    )
    standard = ParagraphStyle(
        "standard", fontName="Helvetica", fontSize=10,
        leading=16, textColor=NAVY,
    )
    muted = ParagraphStyle(
        "muted", parent=standard, fontSize=9,
        textColor=MUTED,
    )
    small = ParagraphStyle(
        "small", parent=standard, fontSize=9, leading=13,
    )
    right = ParagraphStyle(
        "right", parent=standard, alignment=TA_RIGHT,
    )
    header_cell = ParagraphStyle(
        "headercell", parent=standard, fontName="Helvetica-Bold",
        fontSize=9, textColor=colors.white,
    )
    right_cell = ParagraphStyle(
        "rightcell", parent=small, alignment=TA_RIGHT,
    )
    warning_style = ParagraphStyle(
        "warning", parent=standard, textColor=colors.HexColor("#9A5218"),
        fontName="Helvetica-Bold", alignment=TA_CENTER, fontSize=9,
    )

    story = [
        Paragraph("RECALLTECH", brand_style),
        Spacer(1, 7 * mm),
        Paragraph("Demo invoice", title_style),
        Spacer(1, 3 * mm),
        Paragraph("SAMPLE DOCUMENT - NOT A REAL INVOICE", warning_style),
        Spacer(1, 10 * mm),
    ]


    # Demo documents are previews of completed test sales, not issued invoices.
    # The sales query contains sold_at, not a real invoice's issued_at.
    sold_at = sale.get("sold_at")
    if sold_at is None:
        raise ValueError("The demo sale has no recorded sale date.")

    def format_date(value):
        if isinstance(value, datetime):
            return value.strftime("%d %B %Y")
        return str(value)[:10]

    sale_date_label = format_date(sold_at)


    buyer = sale.get("customer_name") or "Customer not recorded"
    shop = sale.get("shop_name")
    buyer_lines = [f"<b>Customer</b><br/>{text(buyer)}"]
    if shop:
        buyer_lines.append(f"<br/>{text(shop)}")

    detail_table = Table(
        [[
            Paragraph("<b>SALE DETAILS</b><br/>" +
                      f"Reference: DEMO-{sale['sale_id']:05d}<br/>" +
                      f"Date: {text(sale_date_label)}<br/>" +
                      f"Channel: {text(sale.get('sale_channel', ''))}", standard),
            Paragraph("".join(buyer_lines), standard),
        ]],
        colWidths=[87 * mm, 85 * mm],
        hAlign="LEFT",
    )
    detail_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), .6, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("RIGHTPADDING", (0, 0), (-1, -1), 13),
        ("TOPPADDING", (0, 0), (-1, -1), 13),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 13),
    ]))
    story.extend([detail_table, Spacer(1, 13 * mm)])

    rows = [[
        Paragraph("DEVICE", header_cell),
        Paragraph("ID", header_cell),
        Paragraph("PRICE", header_cell),
    ]]
    for item in items:
        description = " ".join(str(x) for x in (
            item.get("brand"), item.get("model")
        ) if x)
        extras = " · ".join(str(x) for x in (
            item.get("storage_capacity"), item.get("colour")
        ) if x)
        label = text(description or "Device")
        if extras:
            label += f"<br/><font color='#667892' size='8'>{text(extras)}</font>"
        rows.append([
            Paragraph(label, small),
            Paragraph(str(item["device_id"]), small),
            Paragraph(text(money(item["sale_price"])), right_cell),
        ])

    items_table = Table(rows, colWidths=[126 * mm, 16 * mm, 30 * mm],
                        repeatRows=1, hAlign="LEFT")
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), .5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 11),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    story.extend([items_table, Spacer(1, 8 * mm)])

    total_row = Table([[
        Paragraph("<b>Recorded sale total</b>", right),
        Paragraph(f"<b>{text(money(sale['total_amount']))}</b>", right),
    ]], colWidths=[127 * mm, 45 * mm])
    total_row.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
    ]))
    story.extend([
        total_row, Spacer(1, 11 * mm),
        Paragraph(
            "This document represents a fictional test transaction in RecallTech. "
            "It is not proof of payment, does not certify that goods changed hands, "
            "and is not a VAT invoice.", muted
        ),
    ])

    def page_decoration(canvas, doc):
        canvas.saveState()
        w, h = doc.pagesize
        canvas.setStrokeColor(BORDER)
        canvas.line(19 * mm, h - 17 * mm, w - 19 * mm, h - 17 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(19 * mm, 13 * mm, "RECALLTECH · DEMONSTRATION ONLY")
        canvas.drawRightString(w - 19 * mm, 13 * mm, f"Page {doc.page}")
        canvas.restoreState()

    pdf.build(story, onFirstPage=page_decoration, onLaterPages=page_decoration)
    buffer.seek(0)
    return buffer


@router.get("/sales/{sale_id}/pdf", summary="Download a demo PDF for a test sale")
def download_demo_invoice(sale_id: int):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT s.sale_id, s.sale_status, s.record_type,
                           s.sale_channel, s.sold_at, s.total_amount,
                           c.customer_name, c.shop_name
                    FROM sales s
                    LEFT JOIN customers c ON c.customer_id = s.customer_id
                    WHERE s.sale_id = %s
                """, (sale_id,))
                sale = cur.fetchone()

                if not sale:
                    raise HTTPException(status_code=404, detail="Sale not found.")
                if sale["sale_status"] != "completed":
                    raise HTTPException(status_code=409, detail="Only completed sales can have this PDF.")
                if sale["record_type"] != "test":
                    raise HTTPException(
                        status_code=409,
                        detail="This first endpoint is for demo sales only. Real invoices require verified seller details.",
                    )

                cur.execute("""
                    SELECT si.device_id, si.sale_price,
                           d.brand, d.model, d.storage_capacity, d.colour
                    FROM sale_items si
                    JOIN devices d ON d.device_id = si.device_id
                    WHERE si.sale_id = %s
                    ORDER BY si.sale_item_id
                """, (sale_id,))
                items = cur.fetchall()
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="Invoice data could not be retrieved.") from exc

    if not items:
        raise HTTPException(status_code=409, detail="Sale has no items.")

    item_total = sum((Decimal(str(item["sale_price"])) for item in items), Decimal("0.00"))
    if item_total != Decimal(str(sale["total_amount"])):
        raise HTTPException(status_code=409, detail="Sale totals do not match its items. Please review the sale.")

    try:
        result = make_demo_invoice_pdf(sale, items)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return StreamingResponse(
        result,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="RecallTech-DEMO-{sale_id:05d}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/real-sales/{sale_id}/pdf",
    summary="Download an issued Real Business invoice"
)
def download_real_invoice(sale_id: int):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT
                        i.sale_id,
                        i.invoice_number,
                        i.issued_at,
                        i.invoice_status,
                        i.seller_snapshot,
                        i.customer_snapshot,
                        i.items_snapshot,
                        i.sale_date,
                        i.sale_channel,
                        i.total_amount
                    FROM real_invoices i
                    JOIN sales s
                        ON s.sale_id = i.sale_id
                    WHERE i.sale_id = %s
                      AND s.record_type = 'real'
                """, (sale_id,))

                invoice = cur.fetchone()

    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve invoice data."
        ) from exc

    if invoice is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "No invoice has been issued for this sale. "
                "Issue the invoice before downloading."
            )
        )

    if invoice["invoice_status"] != "issued":
        raise HTTPException(
            status_code=409,
            detail="This invoice is not available for download."
        )

    seller = invoice["seller_snapshot"]
    customer = invoice["customer_snapshot"]
    items = invoice["items_snapshot"]

    if not items:
        raise HTTPException(
            status_code=409,
            detail="The saved invoice contains no devices."
        )

    calculated_total = sum(
        (Decimal(str(item["sale_price"])) for item in items),
        Decimal("0.00")
    )

    if calculated_total != Decimal(str(invoice["total_amount"])):
        raise HTTPException(
            status_code=409,
            detail="Saved invoice totals do not match."
        )

    sale = {
        "sale_id": invoice["sale_id"],
        "sold_at": invoice["sale_date"],
        "issued_at": invoice["issued_at"],
        "sale_channel": invoice["sale_channel"],
        "total_amount": invoice["total_amount"],
        "customer_name": customer["customer_name"],
        "shop_name": customer.get("shop_name"),
        "billing_address": customer["billing_address"],
    }

    try:
        pdf_buffer = make_real_invoice_pdf(
            sale=sale,
            items=items,
            seller=seller,
            invoice_number=invoice["invoice_number"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc)
        ) from exc

    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{invoice["invoice_number"]}.pdf"'
            ),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )

@router.post(
    "/real-sales/{sale_id}/issue",
    summary="Issue a permanent Real Business invoice"
)
def issue_real_invoice(sale_id: int):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:

                # Lock the sale to prevent two invoices
                # from being issued simultaneously.
                cur.execute("""
                    SELECT
                        s.sale_id,
                        s.record_type,
                        s.sale_status,
                        s.sold_at,
                        s.sale_channel,
                        s.total_amount,
                        c.customer_name,
                        c.shop_name,
                        c.billing_address
                    FROM sales s
                    LEFT JOIN customers c
                        ON c.customer_id = s.customer_id
                    WHERE s.sale_id = %s
                    FOR UPDATE OF s
                """, (sale_id,))

                sale = cur.fetchone()

                if sale is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Sale not found."
                    )

                if sale["record_type"] != "real":
                    raise HTTPException(
                        status_code=403,
                        detail="Only Real Business sales can receive real invoices."
                    )

                if sale["sale_status"] != "completed":
                    raise HTTPException(
                        status_code=409,
                        detail="The sale must be completed first."
                    )

                # Reuse an existing invoice.
                cur.execute("""
                    SELECT invoice_number, issued_at, invoice_status
                    FROM real_invoices
                    WHERE sale_id = %s
                """, (sale_id,))

                existing = cur.fetchone()

                if existing:
                    if existing["invoice_status"] != "issued":
                        raise HTTPException(
                            status_code=409,
                            detail="This invoice has been voided."
                        )

                    return {
                        "invoice_number": existing["invoice_number"],
                        "issued_at": existing["issued_at"].isoformat(),
                        "already_issued": True,
                    }

                seller = {
                    "name": os.getenv("INVOICE_SELLER_NAME", "").strip(),
                    "address": os.getenv("INVOICE_SELLER_ADDRESS", "").strip(),
                    "phone": os.getenv("INVOICE_SELLER_PHONE", "").strip(),
                    "email": os.getenv("INVOICE_SELLER_EMAIL", "").strip(),
                    "vat_number": os.getenv("INVOICE_SELLER_VAT_NUMBER", "").strip(),
                }

                if not seller["name"] or not seller["address"]:
                    raise HTTPException(
                        status_code=409,
                        detail="Seller name and address must be configured."
                    )

                if seller["vat_number"]:
                    raise HTTPException(
                        status_code=409,
                        detail="VAT invoice handling must be configured before issuance."
                    )

                if not sale["customer_name"] or not (
                    sale["billing_address"] or ""
                ).strip():
                    raise HTTPException(
                        status_code=409,
                        detail="Customer name and billing address are required."
                    )

                if sale["sold_at"] is None:
                    raise HTTPException(
                        status_code=409,
                        detail="The sale date is missing."
                    )

                cur.execute("""
                    SELECT
                        si.device_id,
                        si.sale_price,
                        d.brand,
                        d.model,
                        d.storage_capacity,
                        d.colour,
                        d.imei,
                        d.serial_number,
                        d.record_type
                    FROM sale_items si
                    JOIN devices d
                        ON d.device_id = si.device_id
                    WHERE si.sale_id = %s
                    ORDER BY si.sale_item_id
                """, (sale_id,))

                items = cur.fetchall()

                if not items:
                    raise HTTPException(
                        status_code=409,
                        detail="No devices were found for this sale."
                    )

                if any(item["record_type"] != "real" for item in items):
                    raise HTTPException(
                        status_code=409,
                        detail="This sale contains a non-real device."
                    )

                calculated_total = sum(
                    (Decimal(str(item["sale_price"])) for item in items),
                    Decimal("0.00")
                )

                if calculated_total != Decimal(str(sale["total_amount"])):
                    raise HTTPException(
                        status_code=409,
                        detail="Invoice total does not match the sale items."
                    )

                customer_snapshot = {
                    "customer_name": sale["customer_name"],
                    "shop_name": sale["shop_name"],
                    "billing_address": sale["billing_address"],
                }

                items_snapshot = [
                    {
                        "device_id": item["device_id"],
                        "sale_price": str(item["sale_price"]),
                        "brand": item["brand"],
                        "model": item["model"],
                        "storage_capacity": item["storage_capacity"],
                        "colour": item["colour"],
                        "imei": item["imei"],
                        "serial_number": item["serial_number"],
                    }
                    for item in items
                ]

                # Save permanent invoice details.
                cur.execute("""
                    INSERT INTO real_invoices (
                        sale_id,
                        seller_snapshot,
                        customer_snapshot,
                        items_snapshot,
                        sale_date,
                        sale_channel,
                        total_amount
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING invoice_number, issued_at
                """, (
                    sale_id,
                    Jsonb(seller),
                    Jsonb(customer_snapshot),
                    Jsonb(items_snapshot),
                    sale["sold_at"],
                    sale["sale_channel"],
                    sale["total_amount"],
                ))

                invoice = cur.fetchone()

        return {
            "invoice_number": invoice["invoice_number"],
            "issued_at": invoice["issued_at"].isoformat(),
            "already_issued": False,
        }

    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to issue the invoice."
        ) from exc


