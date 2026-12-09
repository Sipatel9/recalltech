"""Read-only list of completed demonstration sales for the invoice UI.

Never returns real or unverified sales. Invoice downloads are handled by
invoice_api.py, which independently checks sale status and record_type.
"""

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from db import get_connection

router = APIRouter(prefix="/invoices", tags=["Invoices"])


@router.get("/demo-sales", summary="List completed demo sales for PDF invoices")
def list_demo_sales():
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT
                        s.sale_id,
                        s.sold_at,
                        s.total_amount,
                        s.sale_channel,
                        c.customer_name,
                        c.shop_name,
                        COUNT(si.sale_item_id) AS device_count,
                        STRING_AGG(
                            CONCAT_WS(' ', d.brand, d.model),
                            ', ' ORDER BY si.sale_item_id
                        ) AS device_names
                    FROM sales AS s
                    JOIN sale_items AS si ON si.sale_id = s.sale_id
                    JOIN devices AS d ON d.device_id = si.device_id
                    LEFT JOIN customers AS c ON c.customer_id = s.customer_id
                    WHERE s.sale_status = 'completed'
                      AND s.record_type = 'test'
                    GROUP BY
                        s.sale_id, s.sold_at, s.total_amount,
                        s.sale_channel, c.customer_name, c.shop_name
                    ORDER BY s.sold_at DESC NULLS LAST, s.sale_id DESC
                    LIMIT 25
                """)
                rows = cur.fetchall()
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503, detail="Unable to retrieve demonstration sales."
        ) from exc

    return {
        "sales": [
            {
                "sale_id": row["sale_id"],
                "sold_at": row["sold_at"].isoformat() if row["sold_at"] else None,
                "total_amount": str(row["total_amount"]),
                "sale_channel": row["sale_channel"],
                "customer_name": row["customer_name"] or "Buyer not recorded",
                "shop_name": row["shop_name"],
                "device_count": row["device_count"],
                "device_names": row["device_names"],
            }
            for row in rows
        ]
    }
    
@router.get("/real-sales", summary="List completed Real Business sales")
def list_real_sales():
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT
                        s.sale_id,
                        s.sold_at,
                        s.total_amount,
                        s.sale_channel,
                        c.customer_name,
                        c.shop_name,
                        c.billing_address,
                        MAX(i.invoice_number) AS invoice_number,
                        MAX(i.invoice_status) AS invoice_status,
                        MAX(i.issued_at) AS invoice_issued_at,
                        COUNT(si.sale_item_id) AS device_count,
                        STRING_AGG(
                            CONCAT_WS(' ', d.brand, d.model),
                            ', ' ORDER BY si.sale_item_id
                        ) AS device_names
                    FROM sales AS s
                    JOIN sale_items AS si ON si.sale_id = s.sale_id
                    JOIN devices AS d ON d.device_id = si.device_id
                    LEFT JOIN customers AS c ON c.customer_id = s.customer_id
                    LEFT JOIN real_invoices AS i ON i.sale_id = s.sale_id
                    WHERE s.sale_status = 'completed'
                      AND s.record_type = 'real'
                    GROUP BY
                        s.sale_id, s.sold_at, s.total_amount,
                        s.sale_channel, c.customer_name, c.shop_name,
                        c.billing_address
                    ORDER BY s.sold_at DESC NULLS LAST, s.sale_id DESC
                    LIMIT 25
                """)
                rows = cur.fetchall()
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve Real Business sales."
        ) from exc

    return {
        "sales": [
            {
                "sale_id": row["sale_id"],
                "sold_at": row["sold_at"].isoformat() if row["sold_at"] else None,
                "total_amount": str(row["total_amount"]),
                "sale_channel": row["sale_channel"],
                "customer_name": row["customer_name"] or "Buyer not recorded",
                "shop_name": row["shop_name"],
                "billing_address": row["billing_address"],
                "device_count": row["device_count"],
                "device_names": row["device_names"],
                "invoice_number": row["invoice_number"],
                "invoice_status": row["invoice_status"],
                 "invoice_issued_at": (
                  row["invoice_issued_at"].isoformat()
                  if row["invoice_issued_at"] else None
                ),
                }
            for row in rows
        ]
    }

