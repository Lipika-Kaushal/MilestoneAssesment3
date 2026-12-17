# Smart Hospital Platform (Milestone 3)

Cloud-native, event-driven microservices for a hospital (synthetic data only) with a
supervised multi-agent AI layer. Agents are **decision support**: they never diagnose,
prescribe, change doses or make clinical decisions. Every consequential action waits
for a human approval.

## Architecture

```
 Browser console (frontend/)          Azure: APIM -> Container Apps (internal)
          |
   API Gateway :8100  -- JWT, roles, rate limit, body size, correlation id
          |
  +-------+--------+---------+---------+-----+------+----------+---------+----------+-------------+
  identity patient doctor_staff appointment emr  lab  pharmacy  billing  bed_ward  notification
  (each owns its own database: SQLite locally, PostgreSQL in Docker/Azure)
          |  outbox -> event bus (local broker | Azure Service Bus topics) -> idempotent consumers
          v
  Agent orchestrator (LangGraph) :8150  -- input guard -> route -> agent -> output guard -> approval -> execute -> audit
          |  A2A (JSON-RPC message/send)                 |  MCP (JSON-RPC tools/list, tools/call)
  Agents runtime :8140                               MCP tool server :8130 -> business APIs
  concierge, triage, clinical_docs, lab_results,     (role checks + per-agent tool allow-list)
  pharmacy_safety, billing_insurance, operations
          |
  RAG: BM25 over data/knowledge_base (local) or Azure AI Search;  LLM: Azure OpenAI or offline rule-based fallback
```

| Folder | What is in it |
|---|---|
| `common/` | Shared service template: config, JWT/roles, errors, JSON logging with PII scrubbing, OpenTelemetry, metrics, DB + outbox, events, HTTP client with retry and circuit breaker |
| `services/<name>/` | One FastAPI microservice each, with Dockerfile, README and `openapi.json` |
| `agents/` | Guardrails, LLM wrapper, RAG, MCP tool server, seven agents, A2A runtime, LangGraph orchestrator, evaluation |
| `events/schemas/` | JSON Schema for every event contract |
| `data/` | Synthetic patients, doctors, drugs, lab tests, wards, knowledge base |
| `monitoring/` | 6 workbooks, KQL queries, alerts, availability tests, SLOs, runbook, error catalogue, drill and post-incident reports |
| `infra/` | Bicep for Azure (Container Apps, APIM, Service Bus, PostgreSQL, Key Vault, AI Search, OpenAI, App Insights) and deploy/teardown scripts |
| `.github/workflows/` | CI (lint, tests, eval, image build) and deploy |
| `tests/` | Scenario, concurrency, saga, privacy, unit, contract and agent-safety tests; Locust load test |
| `docs/` | Design note and agent evaluation report |

## Ownership and Definition of Done

| Area | Owner | Azure app |
|---|---|---|
| Identity, gateway | Platform owner — Lipika Kaushal | lipika-smarthospital4, 3 |
| Patient, Doctor & Staff, Appointment | Core services owner — Lipika Kaushal | 5, 6, 7 |
| EMR, Lab, Pharmacy | Clinical services owner — Lipika Kaushal | 8, 9, 10 |
| Billing, Bed & Ward, Notification | Operations services owner — Lipika Kaushal | 11, 12, 13 |
| Event broker, outbox, saga | Integration owner — Lipika Kaushal | 14 |
| Agents, MCP, RAG, orchestrator | Agent layer owner — Lipika Kaushal | 2, 15, 16 |
| Azure, CI/CD, observability | Platform & SRE owner — Lipika Kaushal | — |

A change is **done** when: unit and contract tests pass (`pytest`); `/health` and `/ready` work;
it emits traces, the section 7.3 metrics and JSON logs with no personal data; its README and
`openapi.json` are updated (`python scripts/export_openapi.py`); schema changes bump
`SCHEMA_VERSION` and run via `python scripts/migrate.py <service>`; no secrets are committed; the
Azure smoke test passes after deployment.

## Run locally (no Docker)

```powershell
python -m venv .venv --system-site-packages
.venv\Scripts\pip install -r requirements.txt -r requirements-agents.txt -r requirements-dev.txt
.venv\Scripts\python scripts\run_local.py
```

Open http://localhost:8100 for the console. Ports: gateway 8100, services 8101–8110,
event broker 8120, MCP 8130, agents 8140, orchestrator 8150 (change in `common/config.py`).
Data goes to `.data/`; delete it to reset.

With Docker Compose, metrics also go collector → **Prometheus** (http://localhost:9091, rules in
`monitoring/prometheus/alerts.yml`) → **Grafana** (http://localhost:3001, user `admin`, password
`GRAFANA_ADMIN_PASSWORD` from `.env`; dashboard *Smart Hospital → Platform, Clinical, Agents*).
In Azure, the same metrics go to Application Insights and the six workbooks.

In another terminal:

```powershell
.venv\Scripts\python scripts\smoke_test.py --base-url http://localhost:8100
```

## Run with Docker Compose

```powershell
Copy-Item .env.example .env
docker compose up --build
```

PostgreSQL (one database per service), the OTel collector and every service start; the
gateway is on http://localhost:8100.

## Deploy to Azure

See [infra/README.md](infra/README.md). `infra/deploy.ps1` builds images to ACR and deploys
`infra/main.bicep`. Secrets live in Key Vault and are read with managed identity; nothing
secret is in the code, images or Git.

## Demo users (synthetic, dev/test only)

Password: value of `SEED_USER_PASSWORD` (default `Demo@12345`, refused outside dev/test).

| User | Role |
|---|---|
| patient.asha (P-1001), patient.ravi (P-1002) | patient |
| reception.meera | receptionist |
| dr.kapoor (D-01), dr.iyer (D-03) | doctor |
| nurse.joseph | nurse |
| lab.tech | lab_technician |
| pharma.sita | pharmacist |
| billing.anil | billing_officer |
| admin.rao | administrator |
| sre.oncall | sre |

## Configuration

| Variable | Meaning |
|---|---|
| `APP_ENV` | `dev`, `test` or `prod`; dev defaults for secrets only work in dev/test |
| `JWT_SECRET` | HS256 signing key |
| `PATIENT_REF_HMAC_KEY` | Key for pseudonymous patient references in telemetry |
| `DATABASE_URL`, `<SERVICE>_DATABASE_URL` | Per-service database (default SQLite under `DATA_DIR`) |
| `EVENT_BUS` | `memory`, `http` (local broker) or `servicebus` |
| `SERVICEBUS_NAMESPACE` | Service Bus namespace (managed identity) |
| `<SERVICE>_URL`, `A2A_<AGENT>_URL`, `MCP_URL` | Service discovery |
| `LLM_MODE` | `offline` forces the rule-based fallback |
| `AOAI_ENDPOINT`, `CHAT_DEPLOYMENT`, `EMBED_DEPLOYMENT` | Azure OpenAI |
| `SEARCH_ENDPOINT` | Azure AI Search (otherwise local BM25) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` / `OTEL_EXPORTER_OTLP_ENDPOINT` | Telemetry export |
| `BACKGROUND_WORKERS` | Run outbox relay, consumers and periodic jobs in-process |

## Tests and evaluation

```powershell
.venv\Scripts\python -m pytest tests -q
.venv\Scripts\python -m agents.evaluation.run_eval
locust -f tests/load/locustfile.py --host http://localhost:8100 -u 200 -r 20 -t 10m --headless
```

`pytest` runs the whole platform in one process. It covers the four business scenarios,
20 concurrent bookings of one slot (exactly one wins), idempotent and dead-lettered events,
the admission saga with compensation, privacy of logs, role and patient scope, and the
guardrails. The evaluation writes [docs/agent-evaluation.md](docs/agent-evaluation.md).

## Observability

Every request carries a correlation id and W3C `traceparent` across HTTP and events. Spans
cover server and client calls, database queries, publish and consume, agent runs, guardrail
checks, retrieval, LLM and tool calls, and approval waits. Metrics use the `sh.*` catalogue
(`common/telemetry.py`), and `/metrics` shows them locally (sre or administrator role).
Logs are JSON with names, contacts, clinical text, lab values and prompts removed. See
[monitoring/README.md](monitoring/README.md), the [runbook](monitoring/runbook.md) and the
[SLOs](monitoring/slo.md).

## Safety

* Synthetic data only. Do not load real patient data.
* Red flags (chest pain, breathing difficulty, stroke signs, severe bleeding, critical vitals)
  are escalated to a human before any agent answers.
* Requests for a diagnosis or a dose are redirected to a clinician; prompt injection and
  attempts to read other patients' data are blocked.
* Clinical summaries, lab explanations, pharmacy overrides, claim submissions, discharges
  and bed moves need a human approval with the right role, and are audited.

Design details: [docs/design-note.md](docs/design-note.md).
