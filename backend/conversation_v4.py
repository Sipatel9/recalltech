"""RecallTech V4: read-only conversation guardrails.

This module does NOT query or alter records. It clarifies ambiguous requests and
prevents the older device-search fallback from answering unrelated questions.
All authoritative answers continue to come from authenticated, mode-scoped APIs.
"""
import re

PERIOD = r'(?:today|yesterday|this week|last week|this month|last month|this year|last year|all time)'
CHANNEL = r'(?:facebook|shopkeeper|direct|other)'
DEVICE_WORDS = r'(?:iphone|ipad|samsung|apple|galaxy|pixel|macbook|phone|tablet|laptop|device|product|item|stock|inventory|model|imei|serial|shelf|box|storage|location|where|buyer|bought)'
FINANCE_WORDS = r'(?:sales?|sold|sell|profit|revenue|turnover|earnings|money|financial|transactions?|orders?|cost|expenses?|margin|report)'


def clarify_before_lookup(question: str, previous_question: str | None = None) -> dict | None:
    """Return clarification/help without consulting records, else None.

    Called before specialist handlers; never intercepts clear known questions.
    """
    q = ' '.join(question.strip().lower().split())
    q = re.sub(r'[?.!]+$', '', q).strip()
    prev = (previous_question or '').strip()
    if not q:
        return {'answer': 'What would you like to know about your inventory, sales, profit, customers, or stock movements?'}
    if re.fullmatch(r'(?:hi|hello|hey|good morning|good evening|thanks|thank you)', q):
        return {'answer': 'Hello! I can check your recorded stock, completed sales, revenue, gross profit, buyers, device locations and movement history. What would you like to know?'}
    if re.fullmatch(r'(?:help|what can you do|what can i ask|give me examples|how can you help)(?: me)?', q):
        return {'answer': 'You can ask: “How much revenue did I make this month?”, “How much gross profit came from Facebook sales?”, “How many devices are in stock?”, “Who bought Samsung S23?”, or “Show movement history for device 12”. I use your selected Demo or Real records and will ask when I need clarification.'}
    # The V3 resolver handles this with appropriate financial previous question.
    # Without a supported previous question, do not search devices.
    if re.fullmatch(r'(?:(?:and )?(?:what|how) about |and )?(?:' + PERIOD + r'|' + CHANNEL + r')', q) or re.fullmatch(r'(?:(?:and )?(?:what|how) about )' + PERIOD, q):
        if not prev:
            return {'answer': 'Do you want revenue, gross profit, number of sales, or inventory information for that period? For example, ask “How much revenue did I make last month?”'}
        # For nonfinancial context we cannot safely infer the user's intent.
        if not re.search(r'\b' + FINANCE_WORDS + r'\b', prev):
            return {'answer': 'What would you like to compare—revenue, gross profit, completed sales, or stock? Please include the subject in your question.'}
    if re.fullmatch(r'(?:show|tell|give)(?: me)? (?:my |the )?(?:report|records|data|details|summary|figures|numbers)', q):
        return {'answer': 'Which report would you like: inventory, sales, revenue, gross profit, or device movement history? You can also specify a period such as this month.'}
    if re.fullmatch(r'(?:what(?: is| are)?|show me|tell me)?\s*(?:my |the )?(?:financial|sales|inventory|stock)\s*(?:report|summary)?', q):
        return {'answer': 'Would you like revenue, gross profit, completed sales, or current stock? You can specify this week, this month, or last month.'}
    # Unsupported advanced requests should not silently become an all-time total.
    if re.search(r'\b(?:forecast|predict|prediction|next month|next year|future sales|net profit|taxes|vat|cash flow|balance sheet|operating expenses)\b', q):
        return {'answer': 'I can report recorded sales revenue and gross profit where costs are known, but I cannot reliably calculate forecasts, net profit, taxes or cash flow yet. Would you like revenue or gross profit for a recorded period?'}
    if re.search(r'\b(?:best selling|top selling|most profitable|least profitable|highest profit|lowest profit|rank|ranking)\b', q):
        return {'answer': 'Product rankings are not implemented reliably yet. I can give recorded revenue, gross profit, sales counts, or inventory totals. Which would help you?'}
    return None


def clarify_unhandled_question(question: str, *, had_search_terms: bool, had_matches: bool) -> dict | None:
    """Return an accurate response instead of treating unrelated prose as device names."""
    q = question.lower().strip()
    if not re.search(r'\b' + DEVICE_WORDS + r'\b', q) and not re.search(r'\b' + FINANCE_WORDS + r'\b', q):
        return {'answer': 'I’m not sure which RecallTech records you mean. I can answer questions about stock, sales, revenue, gross profit, buyers, locations and movements. Could you rephrase your question with one of those topics?'}
    if had_search_terms and not had_matches:
        return {'answer': 'I couldn’t match that product in the selected records. Please check its brand, model, device ID or spelling, or ask “How many devices are in stock?” If you are looking for a sale, make sure the correct Demo or Real mode is selected.'}
    return None
