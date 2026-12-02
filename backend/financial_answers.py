"""Read-only, database-backed monthly financial answers for RecallTech assistants.

Requires backend/financial_reports.py with monthly_financial_report(record_type=...).
Mode is supplied by the caller. Defaults to Demo for legacy calls.
"""

import re
from typing import Literal
from decimal import Decimal

from financial_reports import monthly_financial_report


def _gbp(value):
    return f"£{Decimal(str(value)):,.2f}"


def answer_financial_question(
    question: str,
    record_type: Literal["test", "real"] = "test"
) -> str | None:
    """Return a financial answer, or None for non-financial questions.

    Currently supports current/previous monthly totals, not custom date or
    product/channel filters. Never mixes demo and real business sales.
    """
    q = re.sub(r"\s+", " ", question.lower()).strip()
    financial = bool(re.search(
        r"\b(revenue|turnover|profit|earnings|sales growth)\b|"
        r"\b(how much (?:money )?(?:did|have) (?:i|we) (?:make|made|earn|earned))\b|"
        r"\b(how many (?:sales|devices|items|phones) (?:did (?:i|we) )?(?:sell|sold|were sold))\b|"
        r"\b(?:sales|devices sold|money made) (?:this|last|previous) month\b",
        q,
    ))
    if not financial and ("this month" in q or "last month" in q or "previous month" in q):
        financial = ("how many" in q and any(term in q for term in (
            "sell", "sold", "sale", "device", "item"
        )))
    if not financial:
        return None

    mode = record_type
    label = "demonstration" if mode == "test" else "real business"

    if re.search(r"\b(today|yesterday|this week|last week|this year|last year|all time|all-time)\b", q):
        return ("RecallTech currently supports this month and last month in its "
                "financial reports. Other date ranges are not available yet.")

    if re.search(r"\b(facebook|shopkeepers?|direct|iphone|ipad|samsung|apple|tablet|laptop)\b", q):
        return ("The monthly financial report currently combines all devices and "
                "sales channels. Filtered financial figures are not available yet.")

    report = monthly_financial_report(record_type=mode)

    if re.search(r"\b(growth|compare|comparison|compared|increase|decrease)\b", q):
        growth = report["revenue_growth_percent"]
        if growth is None:
            return (f"Revenue growth for {label} sales is not available because "
                    "the previous month had no recorded revenue.")
        return (f"{label.capitalize()} revenue changed by "
                f"{Decimal(growth):+,.2f}% compared with last month.")

    last_month = bool(re.search(r"\b(last|previous) month\b", q))
    data = report["previous_month"] if last_month else report["current_month"]
    period = "last month" if last_month else "this month"
    transactions = int(data["transactions"])
    units = int(data["devices_sold"])
    missing = int(data["missing_purchase_costs"])
    revenue = _gbp(data["revenue"])

    if "profit" in q:
        if missing:
            known_profit = _gbp(data["profit_on_known_costs"])
            return (f"For {label} sales {period}, profit on devices with known "
                    f"purchase costs is {known_profit}. {missing} sold "
                    f"{'device has' if missing == 1 else 'devices have'} no purchase "
                    "cost recorded, so full gross profit cannot be calculated. "
                    "These figures are before other expenses and taxes.")
        return (f"Gross profit for {label} sales {period} was "
                f"{_gbp(data['gross_profit'])}, before other expenses and taxes.")

    if re.search(r"\b(how many|number of|count)\b", q) or re.search(r"\bdevices sold\b", q):
        return (f"{units} devices were sold across {transactions} completed "
                f"{label} transactions {period}.")

    return (f"{label.capitalize()} revenue {period} was {revenue} "
            f"from {transactions} completed transactions covering {units} devices. "
            "Revenue is not profit.")
