
"""Premium PDF generator for verified Real Business invoices."""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#102946")
BLUE = colors.HexColor("#2563EB")
PALE = colors.HexColor("#EFF5FF")
MUTED = colors.HexColor("#61748C")
BORDER = colors.HexColor("#DAE4F0")


def safe(value):
    return escape(str(value) if value is not None else "")


def money(value):
    return f"\u00a3{Decimal(str(value)):,.2f}"


def address_lines(value):
    return "<br/>".join(
        safe(part.strip())
        for part in str(value or "").split("|")
        if part.strip()
    )


def make_real_invoice_pdf(sale, items, seller, invoice_number):
    """Create a PDF in memory. Does not modify the database."""

    if not seller.get("name") or not seller.get("address"):
        raise ValueError("Seller name and address are required.")

    if not sale.get("customer_name") or not sale.get("billing_address"):
        raise ValueError("Customer name and billing address are required.")

    if seller.get("vat_number"):
        raise ValueError(
            "VAT invoices need separate VAT calculations and validation."
        )

    buffer = BytesIO()

    pdf = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=17 * mm,
        leftMargin=17 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"Invoice {invoice_number}",
        author=seller["name"],
    )

    normal = ParagraphStyle(
        "RealNormal",
        fontName="Helvetica",
        fontSize=10,
        leading=15,
        textColor=NAVY,
    )

    small = ParagraphStyle(
        "RealSmall",
        parent=normal,
        fontSize=9,
        leading=13,
    )

    white = ParagraphStyle(
        "RealWhite",
        parent=normal,
        textColor=colors.white,
    )

    white_title = ParagraphStyle(
        "RealWhiteTitle",
        parent=white,
        fontName="Helvetica-Bold",
        fontSize=21,
        leading=27,
    )

    muted = ParagraphStyle(
        "RealMuted",
        parent=small,
        textColor=MUTED,
    )

    right = ParagraphStyle(
        "RealRight",
        parent=normal,
        alignment=TA_RIGHT,
    )

    right_white = ParagraphStyle(
        "RealRightWhite",
        parent=white,
        alignment=TA_RIGHT,
    )
    
    invoice_title_style = ParagraphStyle(
        "RealInvoiceTitle",
        parent=right_white,
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=27,
    )


    heading = ParagraphStyle(
        "RealHeading",
        parent=normal,
        fontName="Helvetica-Bold",
        fontSize=10,
        textColor=BLUE,
    )

    story = []

    # Premium invoice header.
    header = Table(
        [[
            Paragraph(
                f"<b>{safe(seller['name'])}</b><br/>"
                "<font size='8'>ELECTRONICS &amp; TECHNOLOGY</font>",
                white,
            ),
            
            [
                Paragraph("INVOICE", invoice_title_style),
                Spacer(1, 2 * mm),
                Paragraph(safe(invoice_number), right_white),
            ],

        ]],
        colWidths=[105 * mm, 71 * mm],
    )

    header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 16),
        ("RIGHTPADDING", (0, 0), (-1, -1), 16),
        ("TOPPADDING", (0, 0), (-1, -1), 23),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 23),
    ]))

    story.extend([header, Spacer(1, 12 * mm)])

    sold_at = sale.get("sold_at")
    if isinstance(sold_at, datetime):
        date_label = sold_at.strftime("%d %B %Y")
    else:
        date_label = str(sold_at)[:10] if sold_at else "Not recorded"

    seller_contact = [
    f"<b>{safe(seller['name'])}</b>",
    address_lines(seller.get("address")),
    safe(seller.get("phone")),
    safe(seller.get("email")),
     ]


    buyer_lines = [
        f"<b>{safe(sale['customer_name'])}</b>",
        address_lines(sale["billing_address"]),
    ]

    if sale.get("shop_name"):
        buyer_lines.insert(1, safe(sale["shop_name"]))

    parties = Table(
        [[
            [
                Paragraph("FROM", heading),
                Spacer(1, 3 * mm),
                Paragraph(
                    "<br/>".join(line for line in seller_contact if line),
                    small,
                ),
            ],
            [
                Paragraph("BILL TO", heading),
                Spacer(1, 3 * mm),
                Paragraph("<br/>".join(buyer_lines), small),
            ],
        ]],
        colWidths=[88 * mm, 88 * mm],
    )

    parties.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("TOPPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
    ]))

    
    issued_at = sale.get("issued_at")
    sold_at = sale.get("sold_at")

    if not issued_at:
        raise ValueError("Invoice issue date is required.")

    def format_date(value):
        if isinstance(value, datetime):
            return value.strftime("%d %B %Y")
        return str(value)[:10] if value else "Not recorded"

    issue_date_label = format_date(issued_at)
    sale_date_label = format_date(sold_at)


    invoice_details = Table(
        [[
            
            Paragraph(
                f"<b>INVOICE ISSUE DATE</b><br/>"
                f"{safe(issue_date_label)}<br/>"
                f"<font color='#61748C' size='8'>"
                f"SALE DATE: {safe(sale_date_label)}"
                f"</font>",
                normal,
            ),

            Paragraph(
                f"<b>SALE REFERENCE</b><br/>"
                f"#{safe(sale['sale_id'])}",
                right,
            ),
        ]],
        colWidths=[88 * mm, 88 * mm],
    )

    invoice_details.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.7, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))

    story.extend([
        parties,
        Spacer(1, 9 * mm),
        invoice_details,
        Spacer(1, 10 * mm),
    ])


    # Sold devices.
    rows = [[
        Paragraph("<b>DEVICE</b>", white),
        Paragraph("<b>ID</b>", white),
        Paragraph("<b>PRICE</b>", right_white),
    ]]

    for item in items:
        name = " ".join(
            str(value)
            for value in (item.get("brand"), item.get("model"))
            if value
        )

        details = " / ".join(
            str(value)
            for value in (
                item.get("storage_capacity"),
                item.get("colour"),
            )
            if value
        )

        description = safe(name or "Device")
        if details:
            description += (
                f"<br/><font color='#61748C' size='8'>"
                f"{safe(details)}</font>"
            )
        identifiers = " / ".join(
            f"{label} {value}"
            for label, value in (
                ("IMEI", item.get("imei")),
                ("S/N", item.get("serial_number")),
            )
            if value
        )
        if identifiers:
            description += (
                f"<br/><font color='#61748C' size='8'>"
                f"{safe(identifiers)}</font>"
            )

        rows.append([
            Paragraph(description, small),
            Paragraph(safe(item["device_id"]), small),
            Paragraph(money(item["sale_price"]), right),
        ])

    device_table = Table(
        rows,
        colWidths=[116 * mm, 20 * mm, 40 * mm],
        repeatRows=1,
    )

    device_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))

    story.extend([
        device_table,
        Spacer(1, 10 * mm),
    ])

    total_table = Table(
        [[
            Paragraph("<b>TOTAL AMOUNT</b>", normal),
            Paragraph(
                f"<b>{money(sale['total_amount'])}</b>",
                right,
            ),
        ]],
        colWidths=[110 * mm, 66 * mm],
    )

    total_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("LINEABOVE", (0, 0), (-1, -1), 1, BLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 16),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 16),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
    ]))

    story.extend([
        total_table,
        Spacer(1, 13 * mm),
        Paragraph("<b>Thank you for your business.</b>", normal),
        Spacer(1, 3 * mm),
        Paragraph(
            "This invoice is based on the recorded sale. "
            "It does not independently confirm payment. "
            "This is not a VAT invoice.",
            muted,
        ),
    ])

    def footer(canvas, doc):
        canvas.saveState()
        width, _ = A4
        canvas.setStrokeColor(BORDER)
        canvas.line(17 * mm, 16 * mm, width - 17 * mm, 16 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            17 * mm, 11 * mm,
            "Business invoice | Prepared using RecallTech",
        )
        canvas.drawRightString(
            width - 17 * mm,
            11 * mm,
            f"Page {doc.page}",
        )
        canvas.restoreState()

    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    buffer.seek(0)

    return buffer
