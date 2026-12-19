"""Tests for policy retrieval (RAG) and citation checking."""

import json
from types import SimpleNamespace

import pytest

from agents import check_citations, run_agent
from eval.retrieval_eval import evaluate
from policy import APPROVED_VENDORS, MAX_LINE_AMOUNT, PO_REQUIRED_OVER
from retrieval import PolicyIndex, Section, get_index, load_sections, tokenize
from tools import search_policy


# ---------- loading and indexing ----------

def test_policy_documents_split_into_sections():
    ids = [s.section_id for s in load_sections()]
    assert {"EXP-1", "EXP-2", "PRC-1", "VAT-2"} <= set(ids)
    assert len(ids) == len(set(ids))
    assert all(s.text for s in load_sections())


def test_duplicate_section_ids_are_rejected(tmp_path):
    (tmp_path / "a.md").write_text("## X-1 One\nfirst\n")
    (tmp_path / "b.md").write_text("## X-1 Two\nsecond\n")
    with pytest.raises(ValueError, match="X-1"):
        load_sections(tmp_path)


def test_written_policy_matches_the_rules_in_code():
    """The text the agent retrieves must agree with the thresholds the tools enforce."""
    text = {s.section_id: s.text for s in load_sections()}
    assert f"€{MAX_LINE_AMOUNT:,.2f}" in text["EXP-1"]
    assert f"€{PO_REQUIRED_OVER:,.2f}" in text["EXP-2"]
    for vendor in APPROVED_VENDORS:
        assert vendor in text["PRC-1"]


def test_tokenize_drops_stopwords_and_plurals():
    assert tokenize("The invoices for the Lunches") == ["invoice", "lunche"]


# ---------- search ----------

def test_search_ranks_the_relevant_section_first():
    results = get_index().search("alcohol on a catering invoice")
    assert results[0]["section_id"] == "EXP-3"
    assert {"section_id", "title", "source", "text", "score"} <= results[0].keys()


def test_search_returns_nothing_for_unrelated_query():
    assert get_index().search("zebra photosynthesis") == []


def test_search_respects_k():
    assert len(get_index().search("invoice supplier policy", k=2)) <= 2


def test_index_requires_sections():
    with pytest.raises(ValueError):
        PolicyIndex([])


def test_title_match_beats_passing_mention():
    index = PolicyIndex([
        Section("A-1", "Travel", "a.md", "Hotels and flights. Catering is covered elsewhere."),
        Section("A-2", "Catering", "a.md", "Lunches for staff events."),
    ])
    assert index.search("catering")[0]["section_id"] == "A-2"


# ---------- retrieval quality gate ----------

def test_retrieval_quality_does_not_regress():
    """A labelled set of 22 questions; CI fails if retrieval gets worse."""
    result = evaluate(k=3)
    assert result["hit_rate_at_1"] >= 0.85
    assert result["hit_rate_at_3"] >= 0.90


# ---------- the search_policy tool ----------

def test_search_policy_tool_returns_citable_results():
    result = search_policy("supplier asks to be paid in cash")
    assert result["passed"] is None
    assert "PRC-5" in [r["section_id"] for r in result["results"]]


def test_search_policy_tool_says_when_nothing_matches():
    result = search_policy("zebra photosynthesis")
    assert result["results"] == []
    assert "Do not invent a rule" in result["reason"]


def test_search_policy_clamps_k():
    assert len(search_policy("invoice", k=50)["results"]) <= 5


# ---------- citation checking ----------

def _search_entry(*ids):
    return {"name": "search_policy", "args": {}, "result": {"results": [{"section_id": i} for i in ids]}}


def test_citations_that_were_retrieved_are_clean():
    report = "FLAG_FOR_REVIEW. Catering over the per-person limit (EXP-3)."
    assert check_citations(report, [_search_entry("EXP-3")]) == {
        "cited": ["EXP-3"], "unknown": [], "not_retrieved": []
    }


def test_hallucinated_and_unretrieved_citations_are_caught():
    report = "REJECT under EXP-99. Also see PRC-5."
    result = check_citations(report, [_search_entry("EXP-3")])
    assert result["unknown"] == ["EXP-99"]
    assert result["not_retrieved"] == ["PRC-5"]


# ---------- end to end with a fake model ----------

def _tool_call(call_id, name, args):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class FakeClient:
    def __init__(self, messages):
        self._messages = list(messages)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=self._messages.pop(0))])


def test_agent_retrieves_policy_and_sends_it_back_to_the_model():
    client = FakeClient([
        SimpleNamespace(content=None, tool_calls=[
            _tool_call("c1", "search_policy", {"query": "catering cost per person"}),
        ]),
        SimpleNamespace(content="FLAG_FOR_REVIEW: headcount not stated (EXP-3).", tool_calls=None),
    ])
    invoice = {"invoice_number": "INV-9", "vendor_name": "Joe's Coffee & Catering", "total_amount": 462}

    report, tool_log = run_agent(invoice, client=client)

    assert tool_log[0]["name"] == "search_policy"
    assert tool_log[0]["result"]["results"][0]["section_id"] == "EXP-3"
    tool_msg = next(m for m in client.requests[1]["messages"] if isinstance(m, dict) and m.get("role") == "tool")
    assert "per person" in tool_msg["content"]
    assert check_citations(report, tool_log)["not_retrieved"] == []
    # The tool is offered to the model on every call.
    assert "search_policy" in [t["function"]["name"] for t in client.requests[0]["tools"]]
