import json
import re
import time

from dotenv import load_dotenv
from openai import OpenAI

from logging_config import get_logger
from retrieval import known_section_ids
from tools import (
    check_line_amount_limit,
    check_po_required,
    check_vendor_approved,
    search_policy,
)

load_dotenv()
logger = get_logger()

MODEL = "gpt-4o-mini"
VERDICTS = ("FLAG_FOR_REVIEW", "APPROVE", "REJECT")
CITATION_RE = re.compile(r"\b(?:EXP|PRC|VAT)-\d+\b")

_client = None


def get_client() -> OpenAI:
    """Create the OpenAI client on first use, so importing this module
    (e.g. in tests) does not need an API key."""
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


# Tell GPT what tools exist, what they do, and what arguments they take.
# This is the agent's "menu" — GPT picks from this list.

TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "check_line_amount_limit",
            "description": "Check if a single line item on an invoice exceeds the per-line approval limit. Call this once for EACH line item on the invoice.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {
                        "type": "string",
                        "description": "The text description of the line item, e.g. 'Office chairs (ergonomic)'."
                    },
                    "line_total": {
                        "type": "number",
                        "description": "The line total in the invoice currency."
                    }
                },
                "required": ["description", "line_total"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "check_po_required",
            "description": "Check if a PO reference is required based on invoice total, and if so whether one is present.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_amount": {
                        "type": "number",
                        "description": "The total invoice amount."
                    },
                    "po_reference": {
                        "type": ["string", "null"],
                        "description": "The PO reference from the invoice, or null if not present."
                    }
                },
                "required": ["total_amount", "po_reference"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "check_vendor_approved",
            "description": "Check if the vendor is on the company's approved supplier list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "vendor_name": {
                        "type": "string",
                        "description": "The exact name of the vendor as it appears on the invoice."
                    }
                },
                "required": ["vendor_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_policy",
            "description": (
                "Search the company's written expense, procurement and VAT policies. "
                "Returns the most relevant policy sections with their IDs (e.g. EXP-3). "
                "Use it for anything the other tools do not check, such as catering, "
                "VAT, payment method, subscriptions or duplicates, and cite the IDs you rely on."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "A short question about policy, e.g. 'catering cost per person limit'."
                    },
                    "k": {
                        "type": "integer",
                        "description": "How many sections to return (1-5). Default 3."
                    }
                },
                "required": ["query"]
            }
        }
    }
]

# A simple lookup so we can call the right Python function by name.
TOOL_FUNCTIONS = {
    "check_line_amount_limit": check_line_amount_limit,
    "check_po_required": check_po_required,
    "check_vendor_approved": check_vendor_approved,
    "search_policy": search_policy,
}

def run_tool(name: str, raw_arguments: str) -> tuple[dict, dict]:
    """Run one tool call from the model. Returns (args, result).

    Unknown tools or malformed arguments become a failed result instead of
    crashing the agent, so the model can see the error and carry on.
    """
    try:
        args = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError as exc:
        logger.warning("Bad tool arguments", extra={"event": "tool_error", "tool": name, "error": str(exc)})
        return {}, {"passed": False, "rule": name, "reason": f"Could not parse tool arguments: {exc}"}

    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        logger.warning("Unknown tool requested", extra={"event": "tool_error", "tool": name})
        return args, {"passed": False, "rule": name, "reason": f"Unknown tool '{name}'."}

    try:
        result = func(**args)
    except TypeError as exc:
        logger.warning("Tool called with wrong arguments", extra={"event": "tool_error", "tool": name, "tool_args": args, "error": str(exc)})
        return args, {"passed": False, "rule": name, "reason": f"Wrong arguments for '{name}': {exc}"}

    logger.info("Tool call", extra={"event": "tool_call", "tool": name, "tool_args": args, "passed": result.get("passed")})
    return args, result


def parse_verdict(report: str) -> str:
    """Pull the overall verdict out of the agent's report text."""
    match = re.search(r"\b(" + "|".join(VERDICTS) + r")\b", report or "")
    return match.group(1) if match else "UNKNOWN"


def check_citations(report: str, tool_log: list) -> dict:
    """Compare the policy IDs cited in the report with what was actually retrieved.

    - unknown: IDs that do not exist in any policy document (hallucinated rules)
    - not_retrieved: real IDs the agent cited without retrieving them this run
    """
    cited = sorted(set(CITATION_RE.findall(report or "")))
    retrieved = {
        r["section_id"]
        for entry in tool_log
        if entry["name"] == "search_policy"
        for r in entry["result"].get("results", [])
    }
    known = known_section_ids()
    return {
        "cited": cited,
        "unknown": [c for c in cited if c not in known],
        "not_retrieved": [c for c in cited if c in known and c not in retrieved],
    }


def extract_invoice(invoice_text: str, client: OpenAI | None = None) -> dict:
    """Stage 1: turn raw invoice text into structured JSON."""
    client = client or get_client()
    start = time.perf_counter()
    response = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": "You extract structured data from invoices. Return JSON with: vendor_name, vendor_vat, invoice_number, invoice_date, due_date, po_reference, currency, subtotal, vat_amount, total_amount, line_items (list of {description, quantity, unit_price, line_total}). Use null for missing fields. Amounts as numbers."
            },
            {"role": "user", "content": invoice_text}
        ]
    )
    extracted = json.loads(response.choices[0].message.content)
    logger.info(
        "Invoice extracted",
        extra={
            "event": "extraction",
            "invoice_number": extracted.get("invoice_number"),
            "vendor_name": extracted.get("vendor_name"),
            "duration_ms": round((time.perf_counter() - start) * 1000),
        },
    )
    return extracted


def run_agent(invoice_json: dict, client: OpenAI | None = None, max_steps: int = 10) -> tuple[str, list]:
    """Stage 2: the agent loop. GPT decides which tools to call until it has enough info to give a verdict."""
    client = client or get_client()
    start = time.perf_counter()
    invoice_number = invoice_json.get("invoice_number")

    system_prompt = (
        "You are an AI compliance agent reviewing supplier invoices against company expense policy. "
        "You have tools to check individual line items, PO requirements, and vendor approval status, "
        "and a search_policy tool that retrieves sections of the written company policy. "
        "Decide which checks are needed for THIS invoice, call each tool with the right arguments, "
        "and use search_policy for anything else on the invoice that policy might cover. "
        "Only rely on policy text you have retrieved: if no section covers an issue, say so and flag it "
        "for human review rather than inventing a rule. Then produce a final structured exception report. "
        "The report should clearly state: overall verdict (APPROVE / FLAG_FOR_REVIEW / REJECT), "
        "and a bullet list of each check performed with pass/fail and reasoning, citing the policy "
        "section ID (e.g. EXP-3) behind each point."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Review this invoice:\n\n{json.dumps(invoice_json, indent=2)}"}
    ]

    # The loop: keep calling the model until it stops asking for tools.
    tool_log = []
    for step in range(max_steps):
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOL_SCHEMA,
        )
        msg = response.choices[0].message

        # If the model wants to call tools, run them and feed results back.
        if msg.tool_calls:
            messages.append(msg)  # the model's tool-call request
            for tool_call in msg.tool_calls:
                name = tool_call.function.name
                args, result = run_tool(name, tool_call.function.arguments)
                tool_log.append({
                    "name": name,
                    "args": args,
                    "result": result,
                })

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result),
                })
            continue  # back to the top: let GPT see results and decide what's next

        # No tool calls = model has finished and produced the final report.
        citations = check_citations(msg.content, tool_log)
        if citations["unknown"] or citations["not_retrieved"]:
            logger.warning(
                "Report cites policy it did not retrieve",
                extra={"event": "citation_warning", "invoice_number": invoice_number, **citations},
            )
        logger.info(
            "Agent finished",
            extra={
                "event": "verdict",
                "invoice_number": invoice_number,
                "verdict": parse_verdict(msg.content),
                "tool_calls": len(tool_log),
                "steps": step + 1,
                "citations": citations["cited"],
                "duration_ms": round((time.perf_counter() - start) * 1000),
            },
        )
        return msg.content, tool_log

    logger.error(
        "Agent exceeded max steps",
        extra={"event": "max_steps_exceeded", "invoice_number": invoice_number, "steps": max_steps, "tool_calls": len(tool_log)},
    )
    return "Agent exceeded max steps without finishing.", tool_log


# Entry point: run extraction + agent on a sample invoice.
if __name__ == "__main__":
    with open("sample_invoices/invoice_002.txt", "r") as f:
        invoice_text = f.read()

    print("📄 Extracting invoice...\n")
    extracted = extract_invoice(invoice_text)
    print(json.dumps(extracted, indent=2))

    print("\n🤖 Running compliance agent...\n")
    report, tool_log = run_agent(extracted)
    for entry in tool_log:
        print(f"  🔧 {entry['name']}({entry['args']}) → passed={entry['result'].get('passed')}")
    print("\n📋 Final report:\n")
    print(report)

