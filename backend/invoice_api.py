"""RecallTech demo invoice PDFs.

Read-only: never creates a sale, alters stock or edits invoice records.
For safety, this first version only produces documents for completed TEST sales.
Real invoices need the seller's verified legal/business details first.
"""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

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

    sold_at = sale.get("sold_at")
    if isinstance(sold_at, datetime):
        date_label = sold_at.strftime("%d %B %Y")
    else:
        date_label = str(sold_at)[:10] if sold_at else "Not recorded"

    buyer = sale.get("customer_name") or "Customer not recorded"
    shop = sale.get("shop_name")
    buyer_lines = [f"<b>Customer</b><br/>{text(buyer)}"]
    if shop:
        buyer_lines.append(f"<br/>{text(shop)}")

    detail_table = Table(
        [[
            Paragraph("<b>SALE DETAILS</b><br/>" +
                      f"Reference: DEMO-{sale['sale_id']:05d}<br/>" +
                      f"Date: {text(date_label)}<br/>" +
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

    result = make_demo_invoice_pdf(sale, items)
    return StreamingResponse(
        result,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="RecallTech-DEMO-{sale_id:05d}.pdf"',
            "Cache-Control": "no-store",
        },
    )
