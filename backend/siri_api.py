from invoice_voice import handle_invoice_question
from real_invoice_assistant_v5 import handle_real_invoice_question
from business_insights_v6 import answer_business_insight
from business_questions_v2 import answer_business_question
from conversation_v3 import resolve_followup, answer_inventory
from conversation_v4 import clarify_before_lookup, clarify_unhandled_question

import hmac
import assistant_brain
import assistant_voice
import re
from decimal import Decimal
from datetime import datetime
from pathlib import Path
from dotenv import dotenv_values
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field
from assistant_api import get_assistant_records
from financial_answers import answer_financial_question
from deal_check_api import answer_deal_question
from typing import Literal
from device_matching_safe import device_matches_search
from auth_api import limiter
from smart_search import build_vocabulary, tidy_question
from money_insights_v10 import answer_money_insight, stock_value_wording
from device_followups_v9 import (
    device_words_from,
    is_small_talk,
    needs_device,
    resolve_device_followup,
    route_device_sale_price,
    stock_list_request,
)



router = APIRouter(prefix="/siri", tags=["Siri Assistant"])


class SiriQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    record_type: Literal["test", "real"] = "test"
    previous_question: str | None = Field(default=None, max_length=300)


class SiriVoiceQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    # Siri is for the real business. "test" lets you try the Shortcut on
    # Demo data first.
    record_type: Literal["test", "real"] = "real"


def repair_spelling(question, previous_question, record_type):
    """Smart Assistant V1: fix spelling and spacing before any handler runs.

    "wheres my smasung s 24" -> "where is my samsung s24". Uses only the
    selected mode's own devices and customers as the dictionary. Runs
    locally. If anything goes wrong, the original question is used.
    """
    try:
        records = get_assistant_records(record_type=record_type)
        device_words = device_words_from(records.get("devices", []))
        names = [
            f"{s.get('customer_name') or ''} {s.get('shop_name') or ''}"
            for s in records.get("sales", [])
        ]
        vocabulary = build_vocabulary(records.get("devices", []), extra=names)
        clean = tidy_question(question, vocabulary) or question
        clean_previous = (
            tidy_question(previous_question, vocabulary) or previous_question
            if previous_question else previous_question
        )
        has_records = bool(records.get("devices") or records.get("sales"))
        return clean, clean_previous, device_words, has_records
    except Exception:
        return question, previous_question, set(), True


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
its it location locations located locate where's whereabouts stored kept
keep placed place position sitting storage shelf box drawer
tell give know want need ok okay thanks thank yes kindly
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



def answer_stock_list(request_info, record_type):
    """V9: list what is in stock, e.g. for a customer on the phone."""
    devices = get_assistant_records(record_type=record_type)["devices"]
    in_stock = [d for d in devices if d.get("status") == "in_stock"]
    if request_info["category"]:
        in_stock = [d for d in in_stock if str(d.get("category") or "").lower() == request_info["category"]]
    wanted = request_info["brand_or_model"].split()
    if wanted:
        in_stock = [d for d in in_stock if all(w in normalise(
            f"{d.get('brand')} {d.get('model')} {d.get('colour')} {d.get('storage_capacity')}").split()
            for w in wanted)]
    excluded = request_info["exclude"].split()
    if excluded:
        in_stock = [d for d in in_stock if not all(w in normalise(
            f"{d.get('brand')} {d.get('model')} {d.get('colour')} {d.get('storage_capacity')}").split()
            for w in excluded)]

    kind = request_info["category"] or "device"
    if not in_stock:
        other = " other" if excluded else ""
        return {"answer": f"There are no{other} {kind}s in stock right now."}

    groups = {}
    for d in in_stock:
        label = ", ".join(str(v) for v in [device_name(d), d.get("storage_capacity")] if v)
        group = groups.setdefault(label, {"count": 0, "prices": []})
        group["count"] += 1
        if d.get("asking_price") is not None:
            group["prices"].append(Decimal(str(d["asking_price"])))

    parts = []
    for label, group in list(groups.items())[:8]:
        text = f"{group['count']} x {label}" if group["count"] > 1 else label
        if group["prices"]:
            prices = group["prices"]
            word = "from" if len(set(prices)) > 1 else "asking"
            text += f" ({word} £{min(prices):,.2f})"
        parts.append(text)
    intro = "Other " if excluded else ""
    answer = f"{intro}{kind}s in stock ({len(in_stock)}): " + "; ".join(parts) + "."
    if len(groups) > 8:
        answer += f" Plus {len(groups) - 8} more models."
    return {"answer": answer[0].upper() + answer[1:]}


@router.post("/ask")
def ask_siri(request: SiriQuestion):
    return _answer_question(request, voice=False)


def _answer_question(request: SiriQuestion, voice: bool = False):
    context = {"voice": voice}
    result = _ask_siri_core(request, context)
    # Assistant Brain: turn a generic "not sure" reply into a useful one.
    try:
        result = assistant_brain.improve_fallback(
            result, request.question, request.record_type, request.previous_question
        )
    except Exception:
        pass
    # Assistant Voice: say the same answer in a natural, chatty way
    # (only when switched on; facts are checked and never changed).
    try:
        result = assistant_voice.make_natural(
            result, request.question, request.record_type, voice=voice
        )
    except Exception:
        pass
    # V9: return the fully resolved question ("who bought samsung s24") so the
    # chat can send it back as previous_question for the next follow-up.
    if isinstance(result, dict) and context.get("resolved_question"):
        result = {**result, "resolved_question": context["resolved_question"]}
    return result


def _ask_siri_core(request: SiriQuestion, context: dict):
    # Smart Assistant V1: repair spelling/spacing first, so every handler
    # below (V2-V8) receives a clean question.
    clean_question, clean_previous, device_words, has_records = repair_spelling(
        request.question, request.previous_question, request.record_type
    )

    # Assistant Brain: understands devices, customers, sales and invoices in
    # one place (spelling, "it/its/his", follow-ups). Returns None when the
    # question is for the handlers below (money totals, rankings, deals...).
    brain_answer = None
    for attempt in dict.fromkeys([request.question, clean_question]):
        try:
            brain_answer = assistant_brain.answer(
                attempt, request.record_type, request.previous_question,
                voice=bool(context.get("voice")),
            )
        except Exception:
            brain_answer = None
        if brain_answer is not None:
            break
    if brain_answer is not None:
        context["resolved_question"] = brain_answer.pop("resolved_question", None) or clean_question
        return brain_answer

    # Use question-only context to interpret narrow finance follow-ups.
    question = resolve_followup(clean_question, clean_previous)
    # V9: device follow-ups - "who bought it?", "what about the S23?"
    question = resolve_device_followup(question, clean_previous, device_words)
    question = route_device_sale_price(question, device_words)
    context["resolved_question"] = question

    # Empty mode (e.g. Real before any stock is added): say so plainly
    # instead of "couldn't match that product". Greetings still work.
    if not has_records and not re.search(
        r"^\s*(?:hi|hello|hey|salam|assalam|good (?:morning|afternoon|evening)|"
        r"thanks|thank you|ok|okay|bye|help|what can you do)\b",
        question, re.IGNORECASE,
    ):
        mode_name = "Real business" if request.record_type == "real" else "Demo"
        tip = " Add stock in Inventory first, or switch to Demo mode to try the assistant." \
            if request.record_type == "real" else " Add some Demo stock first."
        return {"answer": f"{mode_name} mode has no devices or sales recorded yet.{tip}"}

    if is_small_talk(question, device_words):
        # Keep talking about the same device after "ok" / "thanks".
        context["resolved_question"] = clean_previous or question
        return {"answer": "You're welcome! Ask me anything else about your stock, sales or customers."}
    stock_list = stock_list_request(question, clean_previous, device_words)
    if stock_list is not None:
        if stock_list["exclude"]:
            # Keep the device in context so "any other ..." can be asked again.
            context["resolved_question"] = clean_previous
        return answer_stock_list(stock_list, request.record_type)
    if needs_device(question, device_words):
        return {"answer": "Which device do you mean? For example: \"Who bought the Samsung S24?\""}
    # V10: profit per model, custom date ranges, profit/period rankings.
    # Returns None for everything V2/V6 already answer.
    question = stock_value_wording(question)
    money_insight = answer_money_insight(question, request.record_type, get_assistant_records)
    if money_insight is not None:
        return money_insight

    insight = answer_business_insight(question, request.record_type, get_assistant_records)
    if insight is not None:
        return insight

    clarification = clarify_before_lookup(question, clean_previous)
    if clarification is not None:
        return clarification
    deal_response = answer_deal_question(question, request.record_type)
    if deal_response is not None:
        return deal_response

    # Demo uses the original sample PDF workflow; Real can only retrieve
    # already-issued invoices. Both remain scoped to the selected mode.
    if request.record_type == "test":
        invoice_request = handle_invoice_question(question)
        if invoice_request is not None:
            return invoice_request
    else:
        invoice_request = handle_real_invoice_question(question)
        if invoice_request is not None:
            return invoice_request

    business_answer = answer_business_question(question, request.record_type)
    if business_answer is not None:
        return business_answer

    inventory_answer = answer_inventory(question, request.record_type, get_assistant_records)
    if inventory_answer is not None:
        return inventory_answer

    financial_answer = answer_financial_question(
        question,
        record_type=request.record_type,
    )
    if financial_answer is not None:
        return {"answer": financial_answer}

    # V7: OPTIONAL AI intent parsing of the question, Demo Mode only.
    # The model sees no database records or credentials and cannot execute SQL.
    # Approved local handlers compute every answer; errors fail closed to V6.
    from ai_intent_v7 import answer_via_ai_intent
    ai_answer = answer_via_ai_intent(
        question, request.record_type,
        answer_business_question=answer_business_question,
        answer_business_insight=answer_business_insight,
        answer_inventory=answer_inventory,
        get_assistant_records=get_assistant_records,
    )
    if ai_answer is not None:
        return ai_answer

    records = get_assistant_records(record_type=request.record_type)

    devices = records["devices"]
    sales = records["sales"]

    question = normalise(question)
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
            if device_matches_search(device, search_words)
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
        unhandled = clarify_unhandled_question(question, had_search_terms=False, had_matches=True)
        if unhandled is not None:
            return unhandled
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
        return clarify_unhandled_question(question, had_search_terms=bool(search_words), had_matches=False) or {
            "answer": "No matching product was found in the selected records. Try a brand, model, or device ID."
        }

    # V9: asking price / purchase price ("how much is it?", "how much did I
    # buy it for?"). Sale prices of sold devices stay with the block below.
    purchase_question = re.search(
        r"\bhow much\b.*\b(?:did|do)\s+(?:i|we)\s+(?:buy|pay|get)\b|"
        r"\b(?:purchase price|cost price|buying price|bought it for|what did (?:i|we) pay)\b",
        question,
    )
    asking_question = re.search(r"\b(?:price|how much|cost|selling for)\b", question) and not re.search(
        r"\b(?:who|buyer|bought|sold|paid|revenue|profit|sales)\b", question
    )
    if purchase_question or asking_question:
        priced = in_stock or matching
        sale_for = {sale["device_id"]: sale for sale in matching_sales}
        lines = []
        for d in priced[:3]:
            sale = sale_for.get(d["device_id"])
            if asking_question and not purchase_question and sale:
                # Sold already: the real sale price matters, not the old asking price.
                lines.append(
                    f"{device_name(d)} is sold. It sold for £{Decimal(str(sale['sale_price'])):,.2f}"
                    f" to {sale.get('shop_name') or sale.get('customer_name') or 'an unrecorded buyer'}"
                )
                continue
            field = "purchase_price" if purchase_question else "asking_price"
            value = d.get(field)
            label = ", ".join(str(v) for v in [device_name(d), d.get("storage_capacity"), d.get("colour")] if v)
            status = "in stock" if d.get("status") == "in_stock" else str(d.get("status") or "").replace("_", " ")
            if value is None:
                lines.append(f"{label} ({status}) has no {'purchase' if purchase_question else 'asking'} price recorded")
            else:
                verb = "You paid" if purchase_question else "Asking price"
                lines.append(f"{label} ({status}): {verb} £{Decimal(str(value)):,.2f}")
        if lines:
            return {"answer": ". ".join(lines) + "."}

    # Buyer and sale price questions
    if re.search(
        r"\b(who|buyer|bought|price|paid|sell|sold|sale)\b",
        question
    ):
        if not matching_sales:
            # V9: say plainly that it hasn't sold, and where it is.
            if in_stock:
                details = "; ".join(
                    ", ".join(str(v) for v in [device_name(d), d.get("storage_capacity"), d.get("colour")] if v)
                    + (f" in {d['storage_name']}" if d.get("storage_name") else "")
                    for d in in_stock[:3]
                )
                return {"answer": f"That hasn't been sold yet. It is still in stock: {details}."}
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
    if re.search(r"\b(where|wheres|location|locations|located|shelf|stored|kept)\b", question):
        descriptions = []
        # Devices still in stock first - that is what someone is looking for.
        ordered = sorted(matching, key=lambda d: d["status"] != "in_stock")

        for device in ordered[:5]:
            label = ", ".join(str(v) for v in [device_name(device), device.get("storage_capacity"), device.get("colour")] if v)
            location = device.get("storage_name")
            if device["status"] == "in_stock":
                if location:
                    descriptions.append(f"{label} (device {device['device_id']}) is in {location}")
                else:
                    descriptions.append(
                        f"{label} (device {device['device_id']}) is in stock, but no storage "
                        "location has been recorded for it yet. You can set one in Inventory"
                    )
            else:
                status = device["status"].replace("_", " ")
                where = f", last recorded in {location}" if location else ""
                descriptions.append(f"{label} (device {device['device_id']}) is {status}{where}")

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
            answer += f" Another {len(sold)} {'is' if len(sold) == 1 else 'are'} marked as sold."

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


# -----------------------------------
# Siri / Apple Shortcuts endpoint (Smart Assistant V1)
# -----------------------------------

@router.post("/voice")
@limiter.limit("30/minute")
def siri_voice(
    request: Request,
    body: SiriVoiceQuestion,
    x_recalltech_key: str | None = Header(default=None),
):
    """Read-only questions from an Apple Shortcut ("Hey Siri, Ask RecallTech").

    Shortcuts cannot log in with a browser cookie, so this one route is
    protected by a long secret key sent in the X-RecallTech-Key header.
    """
    expected = dotenv_values(
        Path(__file__).with_name(".env")
    ).get("RECALLTECH_SIRI_KEY")

    if not expected or len(expected) < 32:
        raise HTTPException(
            status_code=503,
            detail="Siri access is not set up on the RecallTech server."
        )

    if not x_recalltech_key or not hmac.compare_digest(
        x_recalltech_key.encode(), expected.encode()
    ):
        raise HTTPException(status_code=401, detail="Wrong Siri key.")

    result = _answer_question(
        SiriQuestion(question=body.question, record_type=body.record_type),
        voice=True,
    )

    answer = result.get("answer") if isinstance(result, dict) else None
    return {
        "answer": answer or "Sorry, I couldn't answer that. Please try asking another way."
    }
