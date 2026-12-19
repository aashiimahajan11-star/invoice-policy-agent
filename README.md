## Invoice Policy Agent

![CI](https://github.com/aashiimahajan11-star/invoice-policy-agent/actions/workflows/ci.yml/badge.svg)

An agentic AI workflow that reviews supplier invoices against a company's expense policy by extracting structured data with GPT-4o-mini, then autonomously deciding which policy checks to run via OpenAI tool use.

🔗 Live demo:** [invoice-policy-agent-aashi.streamlit.app](https://invoice-policy-agent-aashi.streamlit.app/)

> Built as a small demonstration of the agentic AI pattern described by PwC, OpenAI and Anthropic — separating LLM reasoning from deterministic policy code.

---
## How it works (walkthrough)

1. Upload an invoice (text, .txt, or PDF):
![Upload step](screenshot1.png)

2. The agent extracts structured data:
![Extraction step](screenshot2.png)

3. The agent decides which policy checks to run:
![Tool calls](screenshot3.png)

4. The agent produces a final exception report:
![Final report](screenshot4.png)

## What it does

1. Accepts an invoice as pasted text, a `.txt` file, or a `.pdf`
2. Uses an LLM to extract structured fields (vendor, line items, totals, PO reference, VAT)
3. Hands the structured data to an agent which decides which policy checks are relevant
4. The agent calls deterministic Python tools — line amount limit, PO requirement, vendor approval — in whatever order it deems best
5. For anything those tools don't cover (catering limits, VAT, payment method, subscriptions, duplicates), the agent **retrieves the relevant sections of the written company policy** and reasons over them (RAG)
6. Produces a final exception report with a verdict ('APPROVE' / 'FLAG_FOR_REVIEW' / 'REJECT') and per-check reasoning, **citing the policy section ID** behind each point
7. Checks every citation against what was actually retrieved, and warns if the report cites a rule that doesn't exist or wasn't looked up

The order of tool calls is not hard-coded. The model plans the workflow itself based on what it sees in the invoice whic is a small but real example of agentic behaviour.

## Example output

When given a formal supplier invoice (Invoice 1), the agent runs the line amount checks first because the document is line item dominant.
When given a casual catering invoice (Invoice 2), the agent runs the vendor check first apparently because the informal tone made vendor identity the most uncertain element.

Same Python code, different reasoning path, because the input changed.

## Architecture
    ┌─────────────┐
    │   Invoice   │ (text or PDF)
    └──────┬──────┘
           ▼
    ┌─────────────┐
    │  Extraction │ ← GPT-4o-mini, JSON response format
    └──────┬──────┘
           ▼
┌──────────────────────┐

│  Structured invoice  │

└──────────┬───────────┘
           ▼

┌──────────────────────┐

│   Agent (GPT + tool  │

│      schema)         │ ← decides which tools to call

└──────────┬───────────┘
           ▼

┌──────────────────────┐

│  Deterministic tools │ ← Python functions, fully auditable

│  - line amount limit │

│  - PO requirement    │

│  - vendor approval   │

└──────────┬───────────┘
           ▼

┌──────────────────────┐

│  Exception report    │

└──────────────────────┘

## Retrieval-augmented generation (RAG)

The rules the Python tools enforce are only part of a real policy. The rest lives in documents. `policies/` holds three (fictional) policy documents (expense, procurement, VAT) with 15 numbered sections such as `EXP-3 Catering and staff events`.

- **Chunking:** `retrieval.py` splits each document into one chunk per numbered section, so every retrieved passage has a stable ID the agent can cite.
- **Retrieval:** sections are ranked with **BM25** keyword relevance. It runs locally, needs no API key or vector database, costs nothing per query and is deterministic, which keeps retrieval reproducible and testable. Section titles are weighted above body text.
- **Tool, not prompt stuffing:** retrieval is exposed as a `search_policy` tool. The agent decides when it needs policy and what to ask, instead of every document being pasted into the prompt.
- **Grounding rules:** the system prompt tells the agent to rely only on retrieved text, cite section IDs, and flag for human review when no section covers an issue. When nothing matches, the tool itself says *"Do not invent a rule"*.
- **Citation check:** `check_citations()` compares the IDs in the final report with what was retrieved in that run. Unknown IDs (hallucinated rules) and IDs cited without being retrieved are logged as `citation_warning` and shown as a warning in the UI.
- **Policy and code stay in sync:** a test checks that the thresholds and supplier list in the written policy match `policy.py`, so the document the agent reads can't drift from the rules the tools enforce.

### Retrieval evaluation

`eval/retrieval_eval.py` has 22 questions, each labelled with the section that answers it:

```bash
python -m eval.retrieval_eval
```

| Metric | Result |
|---|---|
| Hit rate @1 | 91% (20/22) |
| Hit rate @3 | 95% (21/22) |
| MRR | 0.92 |

The miss is instructive: *"invoice in US dollars or sterling"* doesn't find `VAT-4 Currency`, because the policy says "another currency" and keyword search has no idea that dollars are a currency. That is the case for adding **embeddings (hybrid search)** next. CI fails if hit rate @1 drops below 85% or @3 below 90%, so a change to the policies or the retriever can't quietly make retrieval worse.

## Key design choices

- LLM for reasoning, code for judgement. The model decides  which  checks to run; deterministic Python decides whether they pass. This keeps the policy logic auditable and testable — a constraint that matters under the EU AI Act.
- Schema as contract. Tools are described to the model in a JSON schema. The model never touches Python directly. The same pattern PwC's agent OS uses to connect agents across multiple platforms.
- Graceful degradation. Handles encoding edge cases on `.txt` uploads, falls back across UTF-8 / CP1252 / Latin-1, and warns the user when a scanned PDF can't be parsed instead of failing silently.

## Tech stack

- Python 3.12
- OpenAI Python SDK (GPT-4o-mini with tool use and structured outputs)
- Streamlit (UI + deployment)
- pypdf (PDF text extraction)
- BM25 retrieval over policy documents (pure Python, no vector database)
- python-dotenv (local secret management)
- pytest, ruff, GitHub Actions (testing and CI)
- Docker (containerised deployment)

## Running locally

```bash
git clone https://github.com/aashiimahajan11-star/invoice-policy-agent.git
cd invoice-policy-agent
pip install -r requirements.txt
echo "OPENAI_API_KEY=sk-your-key-here" > .env
streamlit run app.py
```

## Testing

```bash
pip install -r requirements-dev.txt
pytest -v
```

42 tests run without an API key or network access. The OpenAI client is replaced by a fake that returns scripted responses, so the agent loop itself is tested:

- **Policy checks** (`tests/test_tools.py`): limits, boundaries, missing POs, approved and unknown vendors
- **Agent loop** (`tests/test_agent.py`): tool results are fed back to the model, the step limit stops runaway loops, unknown tools and malformed arguments fail safely instead of crashing, and the verdict is logged
- **Retrieval (RAG)** (`tests/test_retrieval.py`): sectioning, ranking, empty results, the retrieval-quality gate, policy text matching the code, retrieved text reaching the model, and hallucinated or unretrieved citations being caught
- **Input handling** (`tests/test_io_utils.py`): UTF-8, UTF-8 with BOM, Windows-1252, and scanned PDFs with no text layer

## CI/CD

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:

1. **Lint** with ruff
2. **Test** with pytest
3. **Build** the Docker image and **smoke test** it: start the container and wait for Streamlit's health check to respond

## Running with Docker

```bash
docker build -t invoice-policy-agent .
docker run -p 8501:8501 -e OPENAI_API_KEY=sk-your-key-here invoice-policy-agent
```

The API key is passed at run time and never stored in the image. The container runs as a non-root user and reads its port from `PORT`, so it can be deployed to Google Cloud Run as-is.

## Structured logging

Every extraction, tool call and verdict is logged as one JSON line to stdout, for example:

```json
{"timestamp": "2026-12-19T15:02:11+00:00", "level": "INFO", "logger": "invoice_agent", "message": "Agent finished", "event": "verdict", "invoice_number": "INV-001", "verdict": "REJECT", "tool_calls": 3, "steps": 2, "duration_ms": 2140}
```

This makes it possible to search logs for every `REJECT`, spot slow runs, or find failed tool calls (`"event": "tool_error"`).

## What I'd build next

This is a deliberate demo, not a production system. To move it toward production I would add:

- Hybrid retrieval — add embeddings alongside BM25 to catch synonyms (the "US dollars" miss above), and re-run the retrieval evaluation to prove it helps
- Evaluation harness — a labelled dataset of ~50 invoices with expected verdicts, scoring real model accuracy (the CI tests above check the code paths, not the model's judgement)
- Persistence — Postgres for the audit log; every agent decision queryable by approver, vendor, date, verdict
- Authentication and role-based access — separating the submitter, the agent, and the approver
- Retry and fallback — handling OpenAI API errors and timeouts; degrading to a simpler heuristic when the model is unavailable
- Model routing — sending simple invoices to GPT-4o-mini and complex / high-value ones to GPT-4o or Claude
- OCR for scanned PDFs via pytesseract
- EU AI Act documentation — Article 50 transparency notices, plus the technical documentation required for limited-risk AI systems

These are the dimensions that turn a tool into a system.

## Why I built this

I wanted to understand the agentic AI pattern by building it, not by reading about it. The invoice exception use case is the one PwC describes in their published material as a leading edge application area; it lets me reason concretely about where the model adds value (extraction, orchestration, edge cases) vs. where deterministic code is needed (policy logic, reproducibility, audit).



**Built by [Aashi Mahajan](https://www.linkedin.com/in/aashimahajan11/)** — exploring agentic AI applications in finance, compliance, and operations.
