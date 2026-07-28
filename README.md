# Operational AI Workflow Studio

A compact, deterministic reference implementation for turning a non-engineering team's operating
problem into an assessed prototype, a safely routed workflow, and an owner-readable handoff. It runs
locally without API keys, hosted models, databases, or network services.

The included examples cover employee onboarding coordination, invoice exception triage, and customer
escalation handoffs. They are demonstrations, not policy or production automation.

## What It Demonstrates

- Structured discovery with quantified volume, effort, error rate, risk, and expected time savings.
- An eight-day thin-slice prototype plan with explicit scope, UAT, ownership, and exit criteria.
- Lightweight routing to grounded knowledge, a deterministic mock connector, or human review.
- Small RAG-style lexical retrieval over curated guidance, always returned with source IDs and excerpts.
- Recursive PII redaction before retrieval and connector boundaries.
- Concurrent, independent workflow records with guarded state transitions.
- Sequential audit entries and a business-owner-readable handoff artifact after every transition.
- UAT acceptance, satisfaction, validated time savings, and workflow adoption metrics.

## Architecture

```text
FastAPI / Pydantic contracts
          |
          v
WorkflowService --------> Rule-based assessment + rapid prototype plan
    |       |  |
    |       |  +--------> PrivacyGuard -> ConnectorRegistry -> deterministic mock
    |       +-----------> PrivacyGuard -> KnowledgeRetriever -> cited evidence
    +-------------------> locked in-memory records -> audit + handoff + UAT metrics
```

`WorkflowService` is the application boundary. It owns an `asyncio.Lock` so simultaneous API requests
cannot interleave updates, while each record can remain in its own state: `ready_for_action`,
`human_review`, `in_progress`, `completed`, or `blocked`. Retrieval and connectors are replaceable
through constructor injection; the default path is fully local.

## Quickstart

Requires Python 3.12.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn operational_ai_studio.api:app --reload
```

Open `http://127.0.0.1:8000/docs` for the generated API documentation. To submit the Finance example
from PowerShell:

```powershell
$examples = Get-Content .\examples\workflows.json | ConvertFrom-Json
$examples[1] | ConvertTo-Json -Depth 8 | Invoke-RestMethod `
  -Method Post -ContentType "application/json" -Uri http://127.0.0.1:8000/workflows
```

## API

| Method | Endpoint | Business purpose |
|---|---|---|
| `GET` | `/health` | Confirm deterministic local mode. |
| `POST` | `/assessments` | Quantify opportunity, risk, and an eight-day prototype plan. |
| `POST` | `/knowledge/search` | Retrieve a redacted, cited operating answer. |
| `GET` | `/connectors` | Discover supported local connector operations. |
| `POST` | `/workflows` | Assess, ground, route, audit, and create a workflow. |
| `GET` | `/workflows?state=...` | Review the portfolio or one active state. |
| `GET` | `/workflows/{id}` | Read the decision, evidence, audit, and current handoff. |
| `POST` | `/workflows/{id}/events` | Approve, reject, complete, or reopen through guarded transitions. |
| `POST` | `/workflows/{id}/uat` | Record sanitized acceptance and time-saved feedback. |
| `GET` | `/metrics` | Read adoption, acceptance, satisfaction, and validated savings. |

Approval never performs a live write. `DeterministicMockConnector` hashes the operation and sanitized
payload into a stable reference such as `mock-12ab34cd56ef`, making tests and demonstrations repeatable.

## Privacy And Audit

`PrivacyGuard` handles common email, phone, government-ID, and payment-card patterns plus explicitly
sensitive payload keys. The service sanitizes case text before retrieval and recursively sanitizes
connector payloads again at execution. Audit entries retain categories of redaction, not removed values.
Names in business-owner and actor fields are treated as organizational roles in this demo; production
identity handling should use authenticated subject IDs and retention controls.

Each handoff gives the owner a plain-language status, next action, acceptance criteria, evidence titles,
mock connector references, and an audit range. Decisions do not claim model-generated certainty: route
confidence is a transparent rule output.

## Tests And Verification

Run the same checks as CI:

```bash
ruff check src tests
python -m compileall -q src tests
pytest
```

The suite covers assessment calculations, retrieval relevance and determinism, nested PII redaction,
connector determinism, safe tool payloads, audit and handoff construction, valid and invalid state
transitions, concurrent workflow creation, UAT metrics, all endpoints, and all three example domains.

## Design Tradeoffs

- Lexical retrieval is inspectable and dependency-free, but semantic paraphrases may rank less well than
  an embedding index. Domain filtering and a curated fallback keep behavior useful for the demo.
- In-memory storage makes local operation immediate and deterministic, but records disappear on restart
  and one process is the safe deployment limit.
- A coarse service lock favors correctness and a compact state machine over maximum write throughput.
- Regex and key-based PII controls provide visible defense in depth, not complete entity recognition.
- Rules make routing explainable and testable; they do not learn from feedback automatically.
- The mock connector proves the abstraction and audit path without risking an external side effect.

## Production Evolution

1. Persist versioned workflow and outbox records in PostgreSQL; use optimistic concurrency per record.
2. Authenticate users, authorize by business area, and replace role strings with immutable subject IDs.
3. Add managed secrets, connector-specific scopes, idempotency keys, retries, and circuit breakers.
4. Put enterprise DLP at ingestion and egress, encrypt restricted fields, and enforce retention policies.
5. Move curated guidance into a versioned hybrid index; evaluate retrieval quality before model answers.
6. Add an LLM behind a typed gateway with prompt versions, grounded-output checks, cost limits, and traces.
7. Export audit events and service metrics to the organization's observability and governance systems.
8. Gate rollout on sampled UAT, accessibility, runbooks, rollback rehearsal, and named process ownership.

## Repository Layout

```text
src/operational_ai_studio/  API, models, privacy, retrieval, connectors, and service
tests/                      unit, integration, concurrency, and API tests
examples/workflows.json     HR, Finance, and Customer Success requests
.github/workflows/ci.yml    Python 3.12 lint, compile, and test job
```

This repository intentionally contains no live credentials, external calls, or employer-specific policy.
