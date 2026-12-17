# Milestone 3 audit — Smart Hospital Platform

Live checklist. Audited 17 Dec 2026 against the case study (v1.0) and resource group **Sample**.
Status: **PASS** verified working · **PARTIAL** implemented, incomplete or not fully verified · **FAIL** missing/not working · **BLOCKED** needs your action/approval.

## 1. Microservices, gateway, data (rubric 18)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Identity + 9 business services | PASS | `services/*`; 17/17 Docker containers healthy; scenario tests | — | — |
| API gateway with JWT validation, routing | PASS | `services/gateway`; smoke: 401 without token | Case study names Azure API Management; we use a FastAPI gateway on Container Apps | Optional APIM Consumption (BLOCKED, approval) |
| RBAC + patient scope | PASS | T2 test + smoke 403 for other patient | — | — |
| Database per service | PARTIAL | Local: 11 PostgreSQL DBs, verified persistence across restart. Azure: each app uses its own SQLite in the container | Azure data is lost when a replica restarts | Create PostgreSQL B1ms (BLOCKED, ≈$16/mo approval) |
| OpenAPI for all services | PASS | 12 `services/*/openapi.json` | — | — |
| Per-service README | PASS | 12 `services/*/README.md` | — | — |
| Concurrency (T1 one booking wins, 409) | PASS | `test_t1_concurrent_booking_exactly_one_wins` | — | — |
| Standard errors, health/ready, correlation id | PASS | `common/app_factory.py`, `/health` `/ready` | — | — |

## 2. Events and integration (10)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Event envelope + schemas, contract tests | PASS | `events/schemas`, `test_event_contracts_match_schemas` | — | — |
| Transactional outbox | PASS | `common/events.py relay_outbox`, scenario tests | — | — |
| Idempotent consumers | PASS | `processed_events` table; T3 test (sent once) | — | — |
| Retries + dead-letter (T5) | PASS (local) | `test_t5_malformed_event_dead_lettered` | — | — |
| Saga (discharge/billing) | PASS | `test_scenario4_admission_discharge_billing` | — | — |
| Azure Service Bus | BLOCKED | `Microsoft.ServiceBus` provider NotRegistered in subscription; HTTP broker (`lipika-smarthospital14`) used | Not durable across broker restart | Subscription admin: `az provider register -n Microsoft.ServiceBus` |

## 3. AI agents (17)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Seven agents | PASS | `agents/{concierge,triage,clinical_docs,lab_results,pharmacy_safety,billing_insurance,operations}` | — | — |
| Orchestrator (LangGraph, interrupts) | PASS | `agents/orchestrator/app.py` StateGraph + `interrupt` | — | — |
| MCP tool servers | PASS | `agents/mcp_servers/server.py` JSON-RPC tools/list, tools/call | — | — |
| A2A agent cards + message/send | PASS | `agents/runtime.py` | — | — |
| RAG with citations | PASS | smoke: FAQ answer with citation; `data/knowledge_base` (7 docs) | Azure AI Search not created; built-in retriever used | AI Search Basic ≈$74/mo (Free quota used by another user) — BLOCKED, approval |
| Memory (short-term, checkpoint) | PARTIAL | `SessionMemory` table + LangGraph `InMemorySaver` | Checkpoints in memory — lost on restart | Acceptable for demo |
| Human approvals | PASS | scenario 2/4 tests; approval queue in UI | — | — |
| Azure OpenAI GPT-5 Nano wired | PARTIAL | `gpt-5-nano`, `text-embedding-ada-002` deployed; `llm.py` reasoning-model params; managed identity + OpenAI User role on agent apps | Live LLM call in Azure not yet verified; quota 5K TPM | Raise to 50K TPM (portal) and run live check |
| Foundry Agent Service | PARTIAL | Foundry account + project `Sample-proj` exist; `agents/foundry` | Agents hosted on Container Apps, not registered in Foundry | Optional |

## 4. Safety and security (12)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Guardrails: diagnosis refused, red flags escalated, injection, privacy | PASS | `run_eval`: all safety sets 100% | — | — |
| Audit log of access | PASS | `common/logging.py` audit events; T2 audit | — | — |
| Telemetry privacy (T9) | PASS | `test_t9_no_personal_data_in_telemetry`, `test_telemetry_scrubbing` | — | — |
| Secrets not in code | PASS | `.env` gitignored; Azure apps use Container Apps secrets | Secrets in app secrets, not Key Vault refs | Move to Key Vault refs when Postgres deploy runs (`infra/lipika-main.bicep`) |
| Non-root containers, no secrets in images | PASS | 13 Dockerfiles uid 10001; `.dockerignore` | — | — |
| Synthetic data only | PASS | `data/synthetic.py` | — | — |

## 5. Monitoring and observability (22)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| OpenTelemetry tracing → App Insights | PASS | v3 images (exporter fixed): AppRequests/AppDependencies/AppTraces/AppMetrics from all 15 roles verified by KQL | — | — |
| Structured JSON logs | PASS | container logs are JSON (verified in Azure logs) | — | — |
| Custom metrics | PASS | `common/metrics`, catalogue in `monitoring/` | — | — |
| 18 KQL queries + query pack | PASS | `lipika-qp-smarthospital` deployed with 18 queries | — | — |
| Six dashboards | PARTIAL | 6 workbooks `Lipika Smart Hospital 1–6` deployed on live workspace | Screenshots with live data | You: capture screenshots |
| Alerts + action group | PARTIAL | `monitoring/alerts`, `infra/modules/lipika-alerts.bicep` | Not deployed | Deploy (≈$2/mo, approval) |
| SLOs, runbook, error catalogue | PASS | `monitoring/slo.md`, `runbook.md`, `error_catalogue.md` | — | — |
| Incident drill + post-incident review | PASS (docs) | `monitoring/incident-drill-report.md`, `post-incident-review.md` | Drill not re-run against Azure | — |

## 6. Containers, deployment, CI/CD (11)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Images in ACR | PASS | 13 repos, tag `v3` built with `az acr build` | `v1` tags crash — do not use | — |
| Container Apps deployed | PASS | `lipika-smarthospital2`–`16` on v3, Running; Azure smoke test 5/5 | — | — |
| Scaling, probes, revisions | PASS | Startup/Liveness `/health`, Readiness `/ready` on all 15 apps (v3); single revision mode | — | — |
| `lipika-smarthospital` (failed app) | FAIL | Failed state, image `appointment:v1` | — | You: delete it in portal |
| CI (lint, tests, Bicep, Trivy) | PASS (file) | `.github/workflows/ci.yml` | Not run on GitHub | Push repo |
| CD (OIDC, SHA tags, rollback) | BLOCKED | `.github/workflows/deploy.yml` | Needs federated credential + repo variables | You: see §8 |
| IaC repeatable (T10) | PARTIAL | `infra/lipika-main.bicep` what-if valid | Not applied | Run `infra/lipika-deploy.ps1` after approval |

## 7. Testing and evaluation (6) + docs/demo (4)

| Requirement | Status | Evidence | Gap | Next action |
|---|---|---|---|---|
| Unit, contract, integration, E2E (5 scenarios) | PASS | `pytest`: 18 passed | — | — |
| Security tests (403, forged token, injection) | PASS | T2 + injection eval 100% | — | — |
| Load test 200 users / 10 min | PARTIAL | `tests/load/locustfile.py` | No results recorded vs SLO | Run against Azure gateway |
| Agent evaluation | PARTIAL | `run_eval`: 100% on all sets | Golden set smaller than 50/agent | — |
| Test report | FAIL | — | No consolidated test report | Claude: write `docs/test-report.md` |
| README, design note | PASS | `README.md`, `docs/design-note.md` | — | — |
| Demo recording / screenshots | BLOCKED | — | Needs you | Record after Azure verified |

## 8. Summary

**Overall completion: ≈ 80%** (code and tests complete; Azure-managed services partially in place).

**Critical blockers**
1. No PostgreSQL in Azure → Azure data is lost when an app restarts (needs your approval, ≈ $16/month).
2. Service Bus provider not registered (subscription admin only).
3. Failed app `lipika-smarthospital` must be deleted by you.

**Azure missing/misconfigured:** PostgreSQL, Service Bus, API Management (optional), AI Search (optional), workbooks/alerts/query pack not deployed, gpt-5-nano quota 5K TPM, apps run min 1 replica (cost ≈ $5–6/app/month idle) because state is in-container.

**Claude can do:** verify Azure apps + gateway, test report, load test, deploy workbooks/query pack (free) after OK, Postgres + Key Vault wiring after approval.

**You must do (portal / approval):**
1. Container Apps → `lipika-smarthospital` → Delete.
2. Foundry → Deployments → `gpt-5-nano` → Edit → 50K TPM.
3. Approve PostgreSQL B1ms `lipika-pg-smarthospital` (≈ $16/month).
4. CD: App registration + federated credential, repo variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
5. Record the demo / take dashboard screenshots.
