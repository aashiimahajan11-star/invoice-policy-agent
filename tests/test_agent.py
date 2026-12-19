"""Tests for the agent loop, using a fake OpenAI client so no API key or
network access is needed."""

import json
import logging
from types import SimpleNamespace

from agents import extract_invoice, parse_verdict, run_agent, run_tool


# ---------- a minimal fake of the OpenAI client ----------

def _tool_call(call_id, name, args):
    arguments = args if isinstance(args, str) else json.dumps(args)
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))


def _message(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls)


class FakeClient:
    """Returns scripted messages in order, and records each request."""

    def __init__(self, messages):
        self._messages = list(messages)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        msg = self._messages.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


INVOICE = {
    "invoice_number": "INV-001",
    "vendor_name": "Cork IT Services Ltd",
    "po_reference": None,
    "total_amount": 1450.00,
    "line_items": [{"description": "Laptop", "line_total": 1450.00}],
}


# ---------- run_agent ----------

def test_agent_runs_requested_tools_then_returns_report():
    client = FakeClient([
        _message(tool_calls=[
            _tool_call("c1", "check_vendor_approved", {"vendor_name": "Cork IT Services Ltd"}),
            _tool_call("c2", "check_po_required", {"total_amount": 1450.00, "po_reference": None}),
        ]),
        _message(content="Overall verdict: REJECT. PO missing."),
    ])

    report, tool_log = run_agent(INVOICE, client=client)

    assert "REJECT" in report
    assert [entry["name"] for entry in tool_log] == ["check_vendor_approved", "check_po_required"]
    assert tool_log[0]["result"]["passed"] is True
    assert tool_log[1]["result"]["passed"] is False
    # Tool results must be sent back to the model on the second call.
    tool_messages = [m for m in client.requests[1]["messages"] if isinstance(m, dict) and m.get("role") == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["c1", "c2"]


def test_agent_stops_after_max_steps():
    looping = [_message(tool_calls=[_tool_call(f"c{i}", "check_vendor_approved", {"vendor_name": "X"})]) for i in range(3)]
    report, tool_log = run_agent(INVOICE, client=FakeClient(looping), max_steps=3)

    assert report == "Agent exceeded max steps without finishing."
    assert len(tool_log) == 3


def test_agent_survives_unknown_tool():
    client = FakeClient([
        _message(tool_calls=[_tool_call("c1", "delete_all_invoices", {})]),
        _message(content="Overall verdict: FLAG_FOR_REVIEW"),
    ])
    report, tool_log = run_agent(INVOICE, client=client)

    assert tool_log[0]["result"]["passed"] is False
    assert "Unknown tool" in tool_log[0]["result"]["reason"]
    assert parse_verdict(report) == "FLAG_FOR_REVIEW"


# ---------- run_tool ----------

def test_run_tool_handles_malformed_json():
    args, result = run_tool("check_vendor_approved", "{not json")
    assert args == {}
    assert result["passed"] is False


def test_run_tool_handles_wrong_arguments():
    _, result = run_tool("check_vendor_approved", json.dumps({"vendor": "typo in arg name"}))
    assert result["passed"] is False
    assert "Wrong arguments" in result["reason"]


# ---------- extract_invoice ----------

def test_extract_invoice_parses_json_response():
    client = FakeClient([_message(content=json.dumps(INVOICE))])
    assert extract_invoice("raw invoice text", client=client) == INVOICE
    assert client.requests[0]["response_format"] == {"type": "json_object"}


# ---------- parse_verdict ----------

def test_parse_verdict():
    assert parse_verdict("**Overall verdict:** APPROVE") == "APPROVE"
    assert parse_verdict("Verdict: FLAG_FOR_REVIEW (vendor not approved)") == "FLAG_FOR_REVIEW"
    assert parse_verdict("no decision here") == "UNKNOWN"
    assert parse_verdict(None) == "UNKNOWN"


# ---------- structured logging ----------

def test_verdict_is_logged_as_json(capsys):
    client = FakeClient([_message(content="Overall verdict: APPROVE")])
    run_agent(INVOICE, client=client)

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    verdict_logs = [line for line in lines if line.get("event") == "verdict"]
    assert verdict_logs, "expected a verdict log line"
    assert verdict_logs[-1]["verdict"] == "APPROVE"
    assert verdict_logs[-1]["invoice_number"] == "INV-001"
    assert verdict_logs[-1]["level"] == logging.getLevelName(logging.INFO)
