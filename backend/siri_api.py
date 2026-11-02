from invoice_voice import handle_invoice_question

import re
from decimal import Decimal
from datetime import datetime
from fastapi import APIRouter
from pydantic import BaseModel, Field
from assistant_api import get_assistant_records
from financial_answers import answer_financial_question



router = APIRouter(prefix="/siri", tags=["Siri Assistant"])


class SiriQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=300)


def normalise(value):
    text = str(value or "").lower()
    text = re.sub(r"(\d+)\s+(gb|tb)\b", r"\1\2", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


STOP_WORDS = set("""
hey siri recalltech do does did i me my you we
have has had got can could please tell show check
find look up the a an any in on at with for there
are is was were what which how many much all still
currently already ever available stock inventory
record records history phone phones device devices
tablet tablets laptop laptops one ones model models
left now sell sold sale sales bought buy buyer who
where when price prices cost paid money make made
revenue total list details information registered
to of from about and
""".split())


def device_name(device):
    return " ".join(
        str(value) for value in
        [device.get("brand"), device.get("model")]
        if value
    )

def format_sale_date(value):
    if not value:
        return None

    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )
        except ValueError:
            return None

    return value.strftime("%d %B %Y").lstrip("0")



@router.post("/ask")
def ask_siri(request: SiriQuestion):
    invoice_request = handle_invoice_question(request.question)
    if invoice_request is not None:
        return invoice_request

    financial_answer = answer_financial_question(
        request.question
    )

    if financial_answer is not None:
        return {"answer": financial_answer}

    records = get_assistant_records()

    devices = records["devices"]
    sales = records["sales"]

    question = normalise(request.question)
    words = question.split()

    search_words = [
        "iphone" if word == "iphones" else word
        for word in words
        if word not in STOP_WORDS
    ]

    category = None

    if re.search(r"\bphones?\b", question):
        category = "phone"
    elif re.search(r"\btablets?\b", question):
        category = "tablet"
    elif re.search(r"\blaptops?\b", question):
        category = "laptop"

    matching = devices

    if category:
        matching = [
            d for d in matching
            if d["category"] == category
        ]

    if search_words:
        matching = [
            device for device in matching
            if all(
                word in normalise(" ".join(
                    str(device.get(field) or "")
                    for field in [
                        "device_id",
                        "brand",
                        "model",
                        "colour",
                        "storage_capacity"
                    ]
                )).split()
                for word in search_words
            )
        ]

    matching_ids = {
        device["device_id"] for device in matching
    }

    completed_sales = [
        sale for sale in sales
        if sale["sale_status"] == "completed"
    ]

    # Facebook and shopkeeper sales questions
    channel = None

    if "facebook" in words:
        channel = "facebook"
    elif "shopkeeper" in words or "shopkeepers" in words:
        channel = "shopkeeper"

    if channel:
        device_lookup = {
            d["device_id"]: d for d in devices
        }

        channel_sales = [
            sale for sale in completed_sales
            if sale.get("sale_channel") == channel
            and sale.get("device_id") in device_lookup
            and (
                category is None
                or device_lookup[
                    sale["device_id"]
                ]["category"] == category
            )
        ]

        count = len(channel_sales)

        if count == 0:
            return {
                "answer": (
                    f"No completed {channel} sales "
                    f"match your question."
                )
            }

        total = sum(
            Decimal(str(sale["sale_price"]))
            for sale in channel_sales
        )

        if "how much" in question or "revenue" in words:
            return {
                "answer": (
                    f"Your completed {channel} sales "
                    f"total £{total:,.2f} in recorded "
                    f"revenue. This is not profit."
                )
            }

        if "how many" in question:
            return {
                "answer": (
                    f"You sold {count} "
                    f"{'device' if count == 1 else 'devices'} "
                    f"through {channel}."
                )
            }

        names = [
            device_name(device_lookup[sale["device_id"]])
            for sale in channel_sales[:10]
        ]

        return {
            "answer": (
                f"You sold {count} "
                f"{'device' if count == 1 else 'devices'} "
                f"through {channel}. "
                f"They include: {'; '.join(names)}."
            )
        }


    matching_sales = [
        sale for sale in completed_sales
        if sale["device_id"] in matching_ids
    ]

    in_stock = [
        device for device in matching
        if device["status"] == "in_stock"
    ]

    sold = [
        device for device in matching
        if device["status"] == "sold"
    ]

    # Revenue questions
    if re.search(r"\b(revenue|earnings|money made)\b", question):
        total = sum(
            (Decimal(str(s["sale_price"]))
             for s in completed_sales),
            Decimal("0")
        )
        return {
            "answer": (
                f"Your completed recorded sales total "
                f"£{total:,.2f}. This is revenue, not profit."
            )
        }

    # General inventory questions
    if not search_words and not category:
        if re.search(r"\b(sold|sales|sell)\b", question):
            names = [
                device_name(device)
                for device in sold[:5]
            ]
            answer = (
                f"You have {len(sold)} devices recorded as sold."
            )
            if names:
                answer += " They include: " + "; ".join(names) + "."
            return {"answer": answer}

        return {
            "answer": (
                f"RecallTech has {len(devices)} registered devices. "
                f"{sum(d['status'] == 'in_stock' for d in devices)} "
                f"are in stock, and "
                f"{sum(d['status'] == 'sold' for d in devices)} "
                f"are sold."
            )
        }

    if not matching:
        return {
            "answer": (
                "I couldn't find a matching device "
                "in your RecallTech records."
            )
        }

    # Buyer and sale price questions
    if re.search(
        r"\b(who|buyer|bought|price|paid|sell|sold|sale)\b",
        question
    ):
        if not matching_sales:
            return {
                "answer": (
                    "I found matching devices, but no completed "
                    "sales are recorded for them."
                )
            }

        descriptions = []

        for sale in matching_sales[:5]:
            device = next(
                d for d in matching
                if d["device_id"] == sale["device_id"]
            )

            buyer = (
                sale.get("shop_name")
                or sale.get("customer_name")
                or "an unrecorded buyer"
            )


            sale_price = Decimal(str(sale["sale_price"]))

            sale_date = format_sale_date(
                sale.get("sold_at")
            )

            sale_channel = sale.get("sale_channel")

            description = (
                f"{device_name(device)} was sold to "
                f"{buyer}"
            )

            if sale_date:
                description += f" on {sale_date}"

            description += f" for £{sale_price:,.2f}"

            if sale_channel:
                channel_name = sale_channel.replace(
                    "_", " "
                ).title()

                description += f" via {channel_name}"

            descriptions.append(description)


        return {
            "answer": ". ".join(descriptions) + "."
        }

    # Storage location questions
    if re.search(r"\b(where|location|shelf|stored)\b", question):
        descriptions = []

        for device in matching[:5]:
            location = device.get("storage_name") or "unknown"
            status = device["status"].replace("_", " ")

            descriptions.append(
                f"{device_name(device)}, device "
                f"{device['device_id']}, status {status}, "
                f"last recorded location {location}"
            )

        return {"answer": ". ".join(descriptions) + "."}

    # Stock questions
    if in_stock:
        descriptions = [
            ", ".join(
                str(value) for value in [
                    device_name(d),
                    d.get("storage_capacity"),
                    d.get("colour")
                ] if value
            )
            for d in in_stock[:3]
        ]


        count = len(in_stock)

        noun = "device" if count == 1 else "devices"

        answer = (
            f"Yes, you have {count} matching "
            f"{noun} in stock. "
            + "; ".join(descriptions)
            + "."
        )


        if sold:
            answer += f" Another {len(sold)} are marked as sold."

        return {"answer": answer}

    if sold:
        return {
            "answer": (
                f"No matching devices are in stock, "
                f"but {len(sold)} {'is' if len(sold) == 1 else 'are'} recorded as sold."

            )
        }

    return {
        "answer": (
            "I found matching devices, but none are marked "
            "as in stock or sold. Check their status in Inventory."
        )
    }
