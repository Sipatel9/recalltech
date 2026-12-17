"""Business Advisor on the dashboard."""
from decimal import Decimal

import advisor_api
from conftest import run_sql


def tips_text(advice):
    return " ".join(t["text"] for t in advice["tips"])


def test_summary_counts_today_and_stock():
    advice = advisor_api.build_advice("real")
    assert advice["periods"]["today"]["items"] == 1
    assert Decimal(advice["periods"]["today"]["revenue"]) == Decimal("600")
    assert Decimal(advice["periods"]["today"]["profit"]) == Decimal("150")
    assert advice["stock"]["available"] == 3
    assert Decimal(advice["stock"]["cost"]) == Decimal("1270")


def test_dead_stock_and_sell_first():
    text = tips_text(advisor_api.build_advice("real"))
    assert "60+ days" in text and "iPad Air 5" in text
    assert text.index("Sell first: Apple iPad Air 5") >= 0


def test_price_below_cost_and_missing_details_are_flagged():
    run_sql("UPDATE devices SET asking_price = 380 WHERE device_id = 21")
    text = tips_text(advisor_api.build_advice("real"))
    assert "below what you paid" in text and "Galaxy S24" in text
    assert "no storage location" in text and "iPhone 15 Pro" in text
    assert "no asking price" in text and "iPad Air 5" in text


def test_reserved_devices_are_listed_separately():
    run_sql("UPDATE devices SET status = 'reserved' WHERE device_id = 22")
    advice = advisor_api.build_advice("real")
    assert advice["stock"]["reserved"] == 1
    assert "reserved for a customer" in tips_text(advice)


def test_demo_advice_uses_only_demo_records():
    advice = advisor_api.build_advice("test")
    assert advice["stock"]["available"] == 1
    assert "Galaxy S24" not in tips_text(advice)
