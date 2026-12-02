
from datetime import timedelta
from decimal import Decimal
from typing import Literal

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from db import get_connection


router = APIRouter(prefix="/reports", tags=["Financial Reports"])


def empty_month():
    return {
        "transactions": 0,
        "devices_sold": 0,
        "revenue": "0.00",
        "gross_profit": "0.00",
        "profit_on_known_costs": "0.00",
        "missing_purchase_costs": 0,
    }


@router.get("/monthly")
def monthly_financial_report(
    record_type: Literal["real", "test", "unverified"] = "real"
):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:

                # Use UK local time for monthly reporting.
                cur.execute("""
                    SELECT date_trunc(
                        'month',
                        NOW() AT TIME ZONE 'Europe/London'
                    )::date AS month_start
                """)

                current_month = cur.fetchone()["month_start"]
                previous_month = (
                    current_month - timedelta(days=1)
                ).replace(day=1)

                # Get completed sales for the current
                # and previous calendar months.
                cur.execute("""
                    SELECT
                        date_trunc(
                            'month',
                            s.sold_at AT TIME ZONE 'Europe/London'
                        )::date AS sale_month,

                        COUNT(DISTINCT s.sale_id) AS transactions,
                        COUNT(*) AS devices_sold,

                        SUM(si.sale_price) AS revenue,

                        SUM(
                            si.sale_price - d.purchase_price
                        ) FILTER (
                            WHERE d.purchase_price IS NOT NULL
                        ) AS profit_on_known_costs,

                        COUNT(*) FILTER (
                            WHERE d.purchase_price IS NULL
                        ) AS missing_purchase_costs

                    FROM sales s

                    JOIN sale_items si
                        ON si.sale_id = s.sale_id

                    JOIN devices d
                        ON d.device_id = si.device_id

                    WHERE s.sale_status = 'completed'
                      AND s.record_type = %s

                      AND (
                          s.sold_at AT TIME ZONE 'Europe/London'
                      ) >= (
                          date_trunc(
                              'month',
                              NOW() AT TIME ZONE 'Europe/London'
                          ) - INTERVAL '1 month'
                      )

                      AND (
                          s.sold_at AT TIME ZONE 'Europe/London'
                      ) < (
                          date_trunc(
                              'month',
                              NOW() AT TIME ZONE 'Europe/London'
                          ) + INTERVAL '1 month'
                      )

                    GROUP BY sale_month
                    ORDER BY sale_month
                """, (record_type,))

                results = cur.fetchall()

        monthly_data = {}

        for row in results:
            revenue = row["revenue"] or Decimal("0.00")
            known_profit = (
                row["profit_on_known_costs"]
                or Decimal("0.00")
            )
            missing = row["missing_purchase_costs"]

            monthly_data[row["sale_month"]] = {
                "transactions": row["transactions"],
                "devices_sold": row["devices_sold"],
                "revenue": str(revenue),
                "gross_profit": (
                    str(known_profit) if missing == 0 else None
                ),
                "profit_on_known_costs": str(known_profit),
                "missing_purchase_costs": missing,
            }

        current = monthly_data.get(
            current_month, empty_month()
        )

        previous = monthly_data.get(
            previous_month, empty_month()
        )

        current_revenue = Decimal(current["revenue"])
        previous_revenue = Decimal(previous["revenue"])

        # Growth is undefined if the previous month
        # had no revenue.
        growth = None

        if previous_revenue > 0:
            growth = str(
                (
                    (current_revenue - previous_revenue)
                    / previous_revenue
                    * 100
                ).quantize(Decimal("0.01"))
            )

        return {
            "record_type": record_type,
            "currency": "GBP",
            "current_month": {
                "month": current_month.isoformat(),
                **current,
            },
            "previous_month": {
                "month": previous_month.isoformat(),
                **previous,
            },
            "revenue_growth_percent": growth,
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve financial report"
        )
        
@router.get("/summary")
def financial_summary(
    record_type: Literal["real", "test"] = "real"
):
    try:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT
                        s.sale_channel,
                        COUNT(DISTINCT s.sale_id) AS transactions,
                        COUNT(*) AS devices_sold,
                        SUM(si.sale_price) AS revenue,

                        SUM(d.purchase_price) FILTER (
                            WHERE d.purchase_price IS NOT NULL
                        ) AS known_purchase_costs,

                        SUM(
                            si.sale_price - d.purchase_price
                        ) FILTER (
                            WHERE d.purchase_price IS NOT NULL
                        ) AS profit_on_known_costs,

                        COUNT(*) FILTER (
                            WHERE d.purchase_price IS NULL
                        ) AS missing_purchase_costs

                    FROM sales s
                    JOIN sale_items si
                        ON si.sale_id = s.sale_id
                    JOIN devices d
                        ON d.device_id = si.device_id

                    WHERE s.sale_status = 'completed'
                      AND s.record_type = %s

                    GROUP BY s.sale_channel
                    ORDER BY s.sale_channel
                """, (record_type,))

                rows = cur.fetchall()

    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve financial summary."
        ) from exc

    def amount(value):
        return str(
            Decimal(str(value or 0)).quantize(
                Decimal("0.01")
            )
        )

    total_transactions = 0
    total_devices = 0
    total_revenue = Decimal("0.00")
    total_known_costs = Decimal("0.00")
    total_known_profit = Decimal("0.00")
    total_missing_costs = 0

    channels = []

    for row in rows:
        transactions = int(row["transactions"])
        devices = int(row["devices_sold"])
        revenue = Decimal(str(row["revenue"] or 0))
        costs = Decimal(
            str(row["known_purchase_costs"] or 0)
        )
        known_profit = Decimal(
            str(row["profit_on_known_costs"] or 0)
        )
        missing = int(row["missing_purchase_costs"])

        channels.append({
            "channel": row["sale_channel"],
            "transactions": transactions,
            "devices_sold": devices,
            "revenue": amount(revenue),
            "known_purchase_costs": amount(costs),
            "gross_profit": (
                amount(known_profit)
                if missing == 0 else None
            ),
            "missing_purchase_costs": missing,
        })

        total_transactions += transactions
        total_devices += devices
        total_revenue += revenue
        total_known_costs += costs
        total_known_profit += known_profit
        total_missing_costs += missing

    return {
        "record_type": record_type,
        "currency": "GBP",
        "all_time": {
            "transactions": total_transactions,
            "devices_sold": total_devices,
            "revenue": amount(total_revenue),
            "known_purchase_costs": amount(
                total_known_costs
            ),
            "gross_profit": (
                amount(total_known_profit)
                if total_missing_costs == 0 else None
            ),
            "profit_on_known_costs": amount(
                total_known_profit
            ),
            "missing_purchase_costs": total_missing_costs,
        },
        "by_channel": channels,
    }

