"""The RecallTech Assistant: real answers from the records, typos, follow-ups."""
import pytest

import siri_api
from conftest import sql_value


def ask(question, mode="real", previous=None):
    reply = siri_api.ask_siri(siri_api.SiriQuestion(question=question, record_type=mode, previous_question=previous))
    return reply


def conversation(*questions, mode="real"):
    """Ask several questions in a row, like the chat screen does."""
    previous, answers = None, []
    for question in questions:
        reply = ask(question, mode, previous)
        answers.append(reply)
        previous = reply.get("resolved_question") or question
    return answers


@pytest.mark.parametrize("question, expected", [
    # finding devices, with typos and odd spacing
    ("where is the samsung s24", "Shelf A"),
    ("wher is samsng galaxy s 24", "Shelf A"),
    ("do u hav iphne 15 pro", "iPhone 15 Pro"),
    ("whats the imei of the s24", "351234567890123"),
    ("find serial F2LXK9QWERTY", "iPhone 15 Pro"),
    # who bought what
    ("who bought the iphone 14", "Test Buyer"),
    ("who took the pixle", "Bilal Example"),
    ("what did ali buy", "Galaxy A54"),
    # stock questions
    ("how many phones are left?", "2 phones available to sell"),
    ("what's in shelf a", "Galaxy S24"),
    ("phones under £700", "Galaxy S24"),
    ("whats been in stock the longest", "iPad Air 5"),
    # money
    ("how much did i make today", "£600.00"),
    ("profit on the pixel 8", "£110.00"),
    # things that don't exist are said clearly, with suggestions
    ("do i have an iphone 17", 'can\'t find "iphone 17"'),
])
def test_single_questions(question, expected):
    assert expected.lower() in ask(question)["answer"].lower()


def test_follow_up_questions_remember_the_device():
    answers = conversation("to whom did i sell the iphone 14", "how much did i pay for it", "where was it kept")
    assert "Test Buyer" in answers[0]["answer"]
    assert "£450.00" in answers[1]["answer"]
    assert "iPhone 14" in answers[2]["answer"]


def test_follow_up_can_switch_device():
    answers = conversation("where is the s24", "and the ipad")
    assert "Box 3" in answers[1]["answer"]


def test_what_did_i_sell_last_needs_no_model_name():
    answer = ask("what did I sell last?")["answer"]
    assert "iPhone 14" in answer and "Test Buyer" in answer and "sale #31" in answer


def test_invoice_is_offered_then_issued_only_after_yes():
    answers = conversation("who bought the iphone 14", "can you issue its invoice")
    assert "no invoice yet" in answers[1]["answer"]
    assert "yes" in answers[1]["answer"].lower()
    assert sql_value("SELECT count(*) FROM real_invoices WHERE sale_id = 31") == 0   # nothing issued yet

    answers = conversation("who bought the iphone 14", "can you issue its invoice", "yes")
    assert "has been issued" in answers[2]["answer"]
    assert answers[2]["download_invoice"]["invoice_number"]
    assert sql_value("SELECT count(*) FROM real_invoices WHERE sale_id = 31") == 1


def test_existing_invoice_is_given_straight_away():
    reply = ask("invoice for the samsung a54")
    assert reply["download_invoice"]["invoice_number"].startswith("RT-TEST-")


def test_siri_never_issues_invoices():
    reply = siri_api._answer_question(siri_api.SiriQuestion(question="issue invoice for the iphone 14", record_type="real"), voice=True)
    assert "Open RecallTech" in reply["answer"]
    assert sql_value("SELECT count(*) FROM real_invoices WHERE sale_id = 31") == 0


def test_real_and_demo_answers_never_mix():
    assert "iPhone 16 Pro" not in ask("what's in stock")["answer"]
    assert "Galaxy S24" not in ask("how many phones are left?", mode="test")["answer"]
    assert "Galaxy S23" in ask("how many phones are left?", mode="test")["answer"]


def test_cancelled_sale_is_forgotten_by_the_assistant():
    import records_api as records
    records.cancel_sale(31, records.SaleCancel(record_type="real"))
    answer = ask("is the iphone 14 sold")["answer"]
    assert answer.startswith("No")
