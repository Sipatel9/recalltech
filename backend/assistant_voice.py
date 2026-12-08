"""RecallTech Assistant Voice - makes replies sound like a natural chat.

RecallTech always works the answer out from your own records first (the
Assistant Brain and the older handlers). This module then asks Claude to
say that same answer the way a friendly person would.

Facts can't change:
* Claude only sees the question and the finished answer, nothing else
  from the database.
* Every number and £ amount in the answer must still be there afterwards,
  and no new numbers may appear. If anything is off, the original answer
  is used instead.
* If it is switched off, has no key, is slow (over 8 seconds) or fails,
  the original answer is used. RecallTech never stops working because of it.

Settings (Render > Environment, or backend/.env on your laptop):
    RECALLTECH_AI_STYLE = off | demo | on   (default off)
        demo = only Demo mode answers are reworded
        on   = Demo and Real answers are reworded (Real business details
               such as device names, buyers and prices are sent to Anthropic)
    ANTHROPIC_API_KEY  = your key from console.anthropic.com
    RECALLTECH_AI_MODEL = optional, default claude-haiku-5-5
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-5-5"
TIMEOUT_SECONDS = 8

STYLE = """You are RecallTech, the friendly assistant inside a small UK phone and electronics business's \
inventory app. You talk with the owner like a helpful colleague: warm, natural, relaxed, and to the point.

You will get the owner's question and the FACTS: an answer the app has already worked out from their records.
Rewrite the FACTS as your reply.

Rules:
- Use only the FACTS. Never add, guess, round or change any detail, name, date, number or £ amount.
- Keep every number and £ amount exactly as written (for example "£600.00", "device 21", "sale #31").
- If the FACTS ask the owner to reply "yes" or "no", keep that request clearly.
- If the FACTS say something is missing or can't be done, say so kindly and keep the suggested next step.
- Short: usually 1-3 sentences. For lists, a short intro and then the items, one per line with "- ".
- Plain British English, contractions are fine, no emojis, no markdown headings or bold.
- Don't start with "Sure", "Certainly" or "Great question". Don't say you are an AI or mention "the FACTS".
- Vary your wording naturally.{voice}"""

VOICE_EXTRA = """
- This will be read aloud by Siri to someone who may be driving: one or two short spoken sentences, \
no lists, no symbols other than £."""

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _setting(name, default=""):
    value = os.environ.get(name)
    if value is None:
        try:
            from dotenv import dotenv_values
            value = dotenv_values(Path(__file__).with_name(".env")).get(name)
        except Exception:
            value = None
    return (value or default).strip()


def enabled_for(record_type):
    style = _setting("RECALLTECH_AI_STYLE", "off").lower()
    if not _setting("ANTHROPIC_API_KEY"):
        return False
    if style in ("on", "all", "true", "yes", "1"):
        return True
    return style == "demo" and record_type == "test"


def _numbers(text):
    return sorted(n.replace(",", "") for n in _NUMBER.findall(text or ""))


def facts_kept(original, reworded):
    """Safe if: every £ amount is still there, no number was added or changed,
    and a yes/no question is still asked. Leaving out a minor detail
    (like the year) is allowed."""
    if not reworded or len(reworded) > max(700, len(original) * 2):
        return False
    from collections import Counter
    before, after = Counter(_numbers(original)), Counter(_numbers(reworded))
    if after - before:
        return False                      # a new or changed number
    money = lambda t: Counter(m.replace(",", "") for m in re.findall(r"£\s?\d[\d,]*(?:\.\d+)?", t or ""))
    if money(original) - money(reworded):
        return False                      # a £ amount went missing
    if re.search(r'\byes\b', original, re.I) and not re.search(r'\byes\b', reworded, re.I):
        return False                      # the "reply yes" question was lost
    return True


def _ask_claude(question, answer, voice):
    body = {
        "model": _setting("RECALLTECH_AI_MODEL", DEFAULT_MODEL),
        "max_tokens": 400,
        "system": STYLE.format(voice=VOICE_EXTRA if voice else ""),
        "messages": [{
            "role": "user",
            "content": f"Owner's question: {question}\n\nFACTS:\n{answer}",
        }],
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "x-api-key": _setting("ANTHROPIC_API_KEY"),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        data = json.loads(response.read().decode("utf-8"))
    parts = [p.get("text", "") for p in data.get("content", []) if p.get("type") == "text"]
    return "".join(parts).strip()


def make_natural(result, question, record_type, voice=False, ask=None):
    """Return the result with a natural-sounding answer, or unchanged."""
    if not isinstance(result, dict) or not result.get("answer"):
        return result
    if not enabled_for(record_type):
        return result
    original = str(result["answer"])
    try:
        reworded = (ask or _ask_claude)(question, original, voice)
    except Exception:
        return result
    reworded = re.sub(r"\*\*(.+?)\*\*", r"\1", reworded or "").strip()
    if not facts_kept(original, reworded):
        return result
    return {**result, "answer": reworded, "answer_facts": original}
