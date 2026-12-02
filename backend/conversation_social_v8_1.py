"""Safe, strictly conversational acknowledgements; never accesses business records."""
import re

def answer_social_message(question):
    text = re.sub(r"[^a-z0-9]+", " ", str(question or "").lower()).strip()
    if not text:
        return None
    # Whole-message matches only: never swallow real business queries.
    if re.fullmatch(r"(?:(?:alright|ok|okay|right|great|perfect|cool|fine) )?(?:thank you|thanks|thank u|thx)(?: so much| very much| a lot)?", text):
        return {"answer": "You're welcome! I'm here whenever you need help with stock, sales, reports or invoices."}
    if text in {"hello", "hi", "hey", "good morning", "good afternoon", "good evening", "hey recalltech", "hi recalltech"}:
        return {"answer": "Hello! How can I help with your business today?"}
    if text in {"bye", "goodbye", "see you", "see you later", "good night"}:
        return {"answer": "Goodbye! Come back whenever you need help with RecallTech."}
    return None
