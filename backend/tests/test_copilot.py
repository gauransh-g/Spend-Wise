import json

import httpx
import pytest

from app.core.config import settings, today
from app.services import copilot_service


def ask(api, query, **kw):
    return api("POST", "/copilot/query", json={"query": query, **kw})


@pytest.mark.parametrize("query,expected", [
    ("How much did I spend on food last month?", "on Food last month"),
    ("who owes me money?", "Goa Trip"),
    ("who owes me in Goa Trip", "Rahul"),
    ("What subscriptions do I have?", "Netflix"),
    ("Are there any unusual transactions?", "Croma"),
    ("What will my balance be next month?", "projected"),
    ("Am I over budget?", "Shopping"),
    ("how much have I spent at Swiggy this year", "Swiggy"),
    ("what's my savings rate last month", "savings rate"),
    ("top categories last month", "Bills"),
    ("how much did I earn last month", "₹80,000"),
    ("show recent transactions", "latest"),
    ("sing me a song", "Try:"),
])
def test_rules_answer_from_data(demo, query, expected):
    res = ask(demo, query)
    assert res["engine"] == "rules" and expected in res["answer"], res["answer"]


@pytest.mark.parametrize("query,merchant,amount,kind,category", [
    ("Log expense ₹450 for Swiggy", "Swiggy", 450, "expense", "Food"),
    ("spent 1,200.50 on uber yesterday", "Uber", 1200.5, "expense", "Transport"),
    ("received 5k from freelance", "Freelance", 5000, "income", "Income"),
])
def test_logging_proposes_but_never_saves(api, query, merchant, amount, kind, category):
    p = ask(api, query)["proposal"]
    assert (p["merchant"], p["amount"], p["transaction_type"], p["category"]) == (merchant, amount, kind, category)
    assert api("GET", "/transactions/")["total"] == 0


def test_question_about_spending_is_not_a_log_request(api):
    assert ask(api, "how much have I spent in the last 30 days")["proposal"] is None


@pytest.fixture
def gemini(monkeypatch):
    """Replace the network with scripted replies and record what was sent."""
    sent = []

    def install(*replies):
        queue = list(replies)

        def handler(request):
            sent.append(json.loads(request.content))
            reply = queue.pop(0)
            return httpx.Response(reply) if isinstance(reply, int) else httpx.Response(
                200, json={"candidates": [{"content": {"role": "model", "parts": reply}}]})
        real = httpx.Client
        monkeypatch.setattr(copilot_service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
        return sent
    return install


def test_gemini_tool_loop(demo, gemini):
    call = {"functionCall": {"name": "search_transactions", "id": "c1", "args": {"text": "netflix", "start_date": "2000-01-01"}}, "thoughtSignature": "sig"}
    sent = gemini([call], [{"text": "You spent **₹649** on Netflix."}])
    res = ask(demo, "netflix?", history=[{"role": "assistant", "text": "Hi"}, {"role": "user", "text": "hey"}])
    assert res["engine"] == "gemini" and "649" in res["answer"]
    assert sent[0]["contents"][0]["role"] == "user"
    model_turn, tool_turn = sent[1]["contents"][-2:]
    assert model_turn["parts"][0]["thoughtSignature"] == "sig"
    reply = tool_turn["parts"][0]["functionResponse"]
    assert reply["id"] == "c1" and reply["response"]["count"] >= 5


def test_gemini_cannot_call_arbitrary_methods_or_save(demo, gemini):
    before = demo("GET", "/transactions/")["total"]
    sent = gemini([{"functionCall": {"name": "__init__", "args": {}}},
                   {"functionCall": {"name": "get_forecast", "args": {"nonsense": 1}}},
                   {"functionCall": {"name": "propose_transaction", "args": {"merchant": "Uber", "amount": 90}}}], [{"text": "Please confirm."}])
    res = ask(demo, "log 90 uber")
    replies = [p["functionResponse"]["response"] for p in sent[1]["contents"][-1]["parts"]]
    assert "error" in replies[0] and "error" in replies[1]
    assert res["proposal"]["category"] == "Transport" and res["proposal"]["transaction_date"] == today().isoformat()
    assert demo("GET", "/transactions/")["total"] == before


@pytest.mark.parametrize("failure", [[429], [[]], [[{"functionCall": {"name": "get_budgets"}}]] * 5])
def test_gemini_failures_fall_back_to_rules(demo, gemini, failure):
    gemini(*failure)
    assert ask(demo, "am I over budget?")["engine"] == "rules"
