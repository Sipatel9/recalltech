"""Business Advisor: a daily summary and practical tips from the records.

Read-only. Uses the same records as the Assistant (selected mode only):
* today / this week / this month: items sold, money taken, gross profit
* stock on hand and the money tied up in it
* dead stock: in stock for 30+ days (60+ days is flagged louder)
* what to sell first: oldest stock, then the most money tied up
* housekeeping: no location, no asking price, asking price below cost
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException

import assistant_brain as brain

router = APIRouter(tags=["Advisor"])

SLOW_DAYS = 30
DEAD_DAYS = 60


def _money(value):
    return brain._money(value)


def _name(d):
    return brain._device_name(d, True)


def _totals(b, start, end):
    rows = [s for s in b.sales if brain._day(s.get("sold_at")) and start <= brain._day(s.get("sold_at")) < end]
    revenue = sum((_money(s.get("sale_price")) or Decimal("0")) for s in rows)
    profit = Decimal("0")
    unknown = 0
    for s in rows:
        p = brain._profit_of(b, s)
        if p is None:
            unknown += 1
        else:
            profit += p
    return {"items": len(rows), "sales": len({s["sale_id"] for s in rows}),
            "revenue": f"{revenue:.2f}", "profit": f"{profit:.2f}", "profit_unknown_items": unknown}


def build_advice(record_type: str, today: date | None = None):
    records = brain._load_records(record_type)
    b = brain.Brain(record_type, records)
    today = today or brain._today()
    tomorrow = today + timedelta(days=1)

    periods = {
        "today": _totals(b, today, tomorrow),
        "this_week": _totals(b, today - timedelta(days=today.weekday()), tomorrow),
        "this_month": _totals(b, today.replace(day=1), tomorrow),
    }

    stock = [d for d in b.devices if d.get("status") == "in_stock"]
    reserved = [d for d in b.devices if d.get("status") == "reserved"]
    cost_known = [d for d in stock if _money(d.get("purchase_price")) is not None]
    stock_cost = sum((_money(d.get("purchase_price")) for d in cost_known), Decimal("0"))
    asking_known = [d for d in stock if _money(d.get("asking_price")) is not None]
    stock_asking = sum((_money(d.get("asking_price")) for d in asking_known), Decimal("0"))

    def age(d):
        day = brain._day(d.get("created_at"))
        return (today - day).days if day else None

    aged = sorted(((age(d), d) for d in stock if age(d) is not None), key=lambda x: -x[0])
    slow = [(a, d) for a, d in aged if a >= SLOW_DAYS]
    dead = [(a, d) for a, d in aged if a >= DEAD_DAYS]

    tips = []

    def tip(kind, text, device_ids=None):
        tips.append({"kind": kind, "text": text, "device_ids": device_ids or []})

    if dead:
        tied = sum((_money(d.get("purchase_price")) or Decimal("0")) for _, d in dead)
        tip("warn", f"{len(dead)} device{'s have' if len(dead) != 1 else ' has'} been in stock for {DEAD_DAYS}+ days, "
                    f"with {brain._gbp(tied)} tied up. Consider a lower price or offering them to your shopkeepers: "
                    + brain._list((f"{_name(d)} ({a} days)" for a, d in dead[:4]), 4) + ".",
            [d["device_id"] for _, d in dead])
    elif slow:
        tip("warn", f"{len(slow)} device{'s have' if len(slow) != 1 else ' has'} been in stock for {SLOW_DAYS}+ days: "
                    + brain._list((f"{_name(d)} ({a} days)" for a, d in slow[:4]), 4) + ".",
            [d["device_id"] for _, d in slow])

    # Sell first: oldest first, then the most money tied up.
    if stock:
        ranked = sorted(stock, key=lambda d: (-(age(d) or 0), -float(_money(d.get("purchase_price")) or 0)))
        top = ranked[:3]
        tip("info", "Sell first: " + brain._list(
            (f"{_name(d)}" + (f" ({age(d)} days" if age(d) is not None else " (")
             + (f", {brain._gbp(d['purchase_price'])} tied up)" if d.get("purchase_price") is not None else ")")
             for d in top), 3) + ".",
            [d["device_id"] for d in top])

    below_cost = [d for d in stock if _money(d.get("asking_price")) is not None and _money(d.get("purchase_price")) is not None
                  and _money(d.get("asking_price")) < _money(d.get("purchase_price"))]
    if below_cost:
        tip("warn", "Asking price is below what you paid for: " + brain._list(
            (f"{_name(d)} (paid {brain._gbp(d['purchase_price'])}, asking {brain._gbp(d['asking_price'])})" for d in below_cost), 4)
            + ". Check these prices.", [d["device_id"] for d in below_cost])

    no_price = [d for d in stock if d.get("asking_price") is None]
    if no_price:
        tip("info", f"{len(no_price)} device{'s have' if len(no_price) != 1 else ' has'} no asking price yet. "
                    "Adding one makes the Assistant and stock value more useful: "
                    + brain._list((f"{_name(d)} (device {d['device_id']})" for d in no_price), 4) + ".",
            [d["device_id"] for d in no_price])

    no_loc = [d for d in stock if not brain._location_text(d)]
    if no_loc:
        tip("info", f"{len(no_loc)} device{'s have' if len(no_loc) != 1 else ' has'} no storage location, so {'they are' if len(no_loc) != 1 else 'it is'} harder to find: "
                    + brain._list((f"{_name(d)} (device {d['device_id']})" for d in no_loc), 4) + ".",
            [d["device_id"] for d in no_loc])

    no_cost = [d for d in b.devices if d.get("purchase_price") is None]
    if no_cost:
        tip("info", f"{len(no_cost)} device{'s have' if len(no_cost) != 1 else ' has'} no purchase price, so profit for "
                    f"{'them' if len(no_cost) != 1 else 'it'} can't be worked out.", [d["device_id"] for d in no_cost])

    if reserved:
        tip("info", f"{len(reserved)} device{'s are' if len(reserved) != 1 else ' is'} reserved for a customer: "
                    + brain._list((f"{_name(d)} (device {d['device_id']})" for d in reserved), 4)
                    + ". Record the sale or put it back in stock when you know.", [d["device_id"] for d in reserved])

    if periods["today"]["items"]:
        t = periods["today"]
        tip("good", f"Today so far: {t['items']} sold for {brain._gbp(t['revenue'])}, gross profit {brain._gbp(t['profit'])}.")
    elif b.sales:
        last = b.sales[0]
        days = (today - (brain._day(last.get("sold_at")) or today)).days
        if days >= 7:
            tip("warn", f"No sales for {days} days. Your last sale was {brain._device_name(b.by_id.get(last['device_id'], {}))} "
                        f"on {brain._date_text(last.get('sold_at'))}.")

    if not b.devices:
        tip("info", "No devices recorded yet. Add your first device with Add Product to get started.")

    return {
        "record_type": record_type,
        "date": today.isoformat(),
        "periods": periods,
        "stock": {
            "available": len(stock),
            "reserved": len(reserved),
            "cost": f"{stock_cost:.2f}",
            "cost_unknown_items": len(stock) - len(cost_known),
            "asking_total": f"{stock_asking:.2f}",
            "asking_unknown_items": len(stock) - len(asking_known),
            "slow_items": len(slow),
            "dead_items": len(dead),
        },
        "tips": tips,
    }


@router.get("/advisor")
def advisor(record_type: Literal["test", "real"] = "real"):
    try:
        return build_advice(record_type)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to prepare the business summary.") from exc
