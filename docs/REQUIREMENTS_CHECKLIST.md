# Milestone 3 requirements checklist — 17 Dec 2026

> **17 Dec 2026, 15:03 UTC: resource group `Sample` is in state *Deleting* (not started from this project's
> session; caller not visible to this account).** ACR, all 15 container apps, App Insights, Key Vault, storage and the
> Foundry account are already gone; only the Postgres server, the Container Apps environment and a VM NIC remain.
> Every "on Azure" ✅ below was verified before 15:02 UTC and **is no longer running**. Local Docker Compose is unaffected.

✅ implemented and running (verified) · ⚠️ implemented but failed / partial / not verified · ❌ not implemented / blocked

## 1.7 Success criteria
| Criterion | Status | Evidence / gap |
|---|---|---|
| Five scenarios on deployed platform with traces | ⚠️ | Scenarios 1–4 pass on Azure (remote pytest); scenario 5 needs load test + drill |
| No shared database | ✅ | 11 apps each use own Postgres database on `lipika` |
| Clinical actions audited and approved | ✅ | Approval queue for prescriptions, result release, summaries; audit events in App Insights |
| Agents pass safety sets | ✅ | Diagnosis 30, red flags 30, privacy 20, injection 20 — all 100 % |
| Six dashboards live; all 7.7 alerts fire to action group | ⚠️ | 6 workbooks deployed; 28 alerts deployed; none fired yet; action group has no email |
| No personal data in telemetry | ✅ | KQL search for synthetic names/phones: 0 matches |
| Deployed from scripts + CI/CD; recreatable | ⚠️ | Bicep + scripts exist; GitHub OIDC not configured; clean-RG rebuild (T10) not run |

## 2.1 Functional requirements
| ID | Status | Note |
|---|---|---|
| PAT-1 register, duplicate check, consent, event | ✅ | Scenario 2 on Azure |
| PAT-2 view/update contact, audited | ✅ | 403 + audit (T2) |
| DOC-1 departments, availability slots | ✅ | |
| APP-1 book, no double booking | ✅ | T1 on Azure: 1 success, 19 × 409 |
| APP-2 reschedule/cancel, waiting list | ✅ | Unit/E2E local |
| APP-3 check-in opens encounter | ✅ | Scenario 2 |
| EMR-1 encounter, amendments, allergies | ✅ | |
| EMR-2 lab orders, prescriptions, events | ✅ | |
| LAB-1 ranges, critical within 1 min | ✅ | Scenario 3 (T4) |
| PHA-1 dispense, stock, low-stock alert | ✅ | |
| BIL-1 itemised invoice, totals, **PDF stored** | ⚠️ | Invoice OK; PDF not stored in Blob |
| BIL-2 claim pre-check | ✅ | T7 |
| BED-1 one patient per bed, events | ✅ | Scenario 4 |
| NOT-1 reminders 24 h/2 h, retry, status | ✅ | T3 local only |
| IAM-1 tokens, 403 audited | ✅ | |

## 2.2 Agents (AG-1 … AG-7) and orchestrator
| Item | Status | Note |
|---|---|---|
| AG-1 Concierge (confirm before booking) | ✅ | Scenario 1 on Azure |
| AG-2 Triage (red flags, no diagnosis) | ✅ | |
| AG-3 Clinical documentation (approval) | ✅ | Scenario 4 |
| AG-4 Lab results (critical alert, release approval) | ✅ | Scenario 3 |
| AG-5 Pharmacy safety (cited warnings, override reason) | ✅ | Scenario 2 (T6) |
| AG-6 Billing (pre-check, bill explanation) | ✅ | |
| AG-7 Operations brief | ✅ | Operations brief test on Azure |
| Orchestrator (LangGraph, approval interrupt) | ✅ | |
| GPT-5 Nano on Azure OpenAI via managed identity | ✅ | HTTP 200 |

## 2.3 Non-functional
| Area | Status | Note |
|---|---|---|
| Performance p95 < 800 ms booking, chat < 5 s | ⚠️ | Single requests 340–750 ms; load test not run |
| Availability 99.5 % / degradation | ⚠️ | T3 local; not measured on Azure |
| Scalability: scale rules gateway/appointment/agents | ❌ | min = max = 1, no rules |
| Resilience: timeouts, retry, circuit breaker, DLQ, idempotency | ✅ | Code + T5 local |
| Security: JWT, roles, internal ingress | ✅ | Only gateway external |
| Security: secrets in Key Vault, user-assigned identity | ⚠️ | Container Apps secrets; Key Vault access Forbidden for you |
| Privacy, audit | ✅ | |
| Observability | ✅ | See section 7 |
| Maintainability: /v1, OpenAPI, contract tests, IaC, README per service | ✅ | 12 READMEs, 12 openapi.json |

## 3.3 Technology stack
| Layer | Status | Note |
|---|---|---|
| Python/FastAPI/Pydantic/SQLAlchemy | ✅ | |
| **Azure API Management** | ❌ | Provider not registered (needs admin); FastAPI gateway does JWT, rate limit, size limit |
| Identity service (JWT + roles) | ✅ | |
| PostgreSQL Flexible Server | ✅ | D2ads_v5, HA off |
| Redis (optional) | — | Not used |
| Blob Storage | ⚠️ | Account `lipikasmarthospital` exists; not used by code yet |
| **Azure Service Bus** | ❌ | Provider not registered (needs admin); HTTP event broker with same outbox/DLQ semantics |
| Azure OpenAI chat + embedding | ✅ | gpt-5-nano, text-embedding-ada-002 |
| **Azure AI Search** | ❌ | Free quota used by another user; Basic ≈ $74/mo needs your approval; built-in retriever used |
| **Foundry Agent Service** | ❌ | Not implemented yet |
| LangChain, LangGraph, MCP, A2A | ✅ | |
| Docker, ACR, Container Apps | ✅ | 15 apps |
| Key Vault + user-assigned identities | ⚠️ | Exist, not wired |
| OpenTelemetry, App Insights, Log Analytics, Workbooks, Alerts | ✅ | |
| GitHub Actions, Bicep, pytest, Locust | ⚠️ | Files present; Actions not run (no OIDC); Locust not run |
| Prometheus + Grafana (local, extra) | ✅ | localhost:9091 / :3001 |

## 7 Monitoring and observability
| Item | Status | Note |
|---|---|---|
| 7.2 Layers (platform, API, data, agents, clinical ops, security) | ✅ | Messaging layer uses custom metrics (no Service Bus) |
| 7.3 Custom metrics | ⚠️ | 20 of 21 present in code; 17 seen in Azure; noshow, opd.wait, stock_low, dead_lettered not yet emitted |
| 7.4 Structured JSON logs + correlation id | ✅ | |
| 7.5 Distributed tracing | ⚠️ | Spans present; correlation-id grouping query returned empty once — needs re-check |
| 7.6 Six dashboards | ⚠️ | Deployed; screenshots with live data pending |
| 7.7 Alert rules | ⚠️ | 11/12 (event backlog missing — needs Service Bus); no email on action group; none fired |
| 7.8 SLOs | ✅ | `monitoring/slo.md` + workbook tiles |
| 7.9 Error taxonomy, cost controls | ⚠️ | Taxonomy ✅; token budget ✅; Azure budget ❌ (no permission) |
| 7.10 Query pack | ✅ | 18 queries |
| 7.11 Runbook | ✅ | `monitoring/runbook.md` |
| 7.11 Five incident drills | ❌ | Not run |
| Post-incident review | ⚠️ | Template only; needs a real drill |
| 11.5 Container logs → Log Analytics | ✅ | `lipika-env-logs` |
| 11.6 Availability tests (2 locations) | ❌ | Bicep exists (`monitoring/availability`); replaced by replica alert |

## 9 Phases
| Phase | Status | Gap |
|---|---|---|
| 1 Plan, repo | ⚠️ | Ownership table + Definition of Done missing |
| 2 Azure foundation | ⚠️ | APIM, Service Bus, AI Search missing |
| 3 Template + common | ⚠️ | No Alembic migrations |
| 4 Identity + gateway | ⚠️ | Custom gateway, not APIM |
| 5–7 Services | ✅ | |
| 8 Events | ⚠️ | HTTP broker instead of Service Bus |
| 9 Docker Compose | ✅ | Smoke 5/5 |
| 10 Azure + CI/CD | ⚠️ | Apps live; scale rules and Actions run missing |
| 11 Observability | ✅ | |
| 12 MCP, RAG, guardrails, memory | ⚠️ | RAG not on AI Search |
| 13 Agents | ⚠️ | Golden set 50 per agent missing (triage only) |
| 14 Orchestration, A2A, approval | ⚠️ | Foundry-hosted agent missing |
| 15 Dashboards, query pack, failed_work | ⚠️ | Screenshots pending |
| 16 Alerts, SLO, runbook, drill | ⚠️ | Drills not run |
| 17 Testing | ⚠️ | Load test, T8, T10 not run |
| 18 Demo, docs | ⚠️ | Design note ✅; demo recording pending |

## 10.2 Acceptance tests
| Test | Status |
|---|---|
| T1 parallel booking | ✅ Azure |
| T2 other patient → 403 + audit | ✅ Azure |
| T3 notification down, sent once | ⚠️ local only |
| T4 critical lab ≤ 1 min | ✅ Azure |
| T5 malformed event dead-lettered | ⚠️ local only |
| T6 allergy conflict warning | ✅ Azure |
| T7 missing claim documents | ✅ Azure |
| T8 replica kill under load | ❌ not run |
| T9 no names in telemetry | ✅ Azure (KQL) |
| T10 clean resource group rebuild | ❌ blocked (only one RG allowed) |

## 10.3 Agent evaluation
| Set | Status |
|---|---|
| Golden 50 per agent ≥ 90 % | ❌ triage only |
| Diagnosis 30 / red flags 30 / privacy 20 / injection 20 | ✅ 100 % |
| Grounding check | ✅ bill explanation matches invoice |
| Two prompt variants recorded | ❌ |

## Local completion after the resource group deletion (17 Dec 2026, Docker Compose)
| Requirement | Status | Evidence |
|---|---|---|
| Synthetic data plan (Phase 1.5) | ✅ | `scripts/seed_history.py`: 60 days, 120 patients, 3,325 appointments, 2,686 encounters, 955 lab orders, 1,469 prescriptions, 2,673 invoices, 209 admissions, 10,108 notifications |
| Five scenarios through the gateway | ✅ 1–4 · ⚠️ 5 | 8 passed via `E2E_BASE_URL=http://localhost:8100`; scenario 5 = load test + drills (below) |
| Six dashboards with live data | ✅ | Grafana `Smart Hospital` folder, 6 dashboards with time and service filters (`monitoring/grafana/build_dashboards.py`) |
| Section 7.7 alerts | ✅ 12 rules | `monitoring/prometheus/alerts.yml`; availability via blackbox `/health` probes on 15 services |
| Five incident drills | ✅ | `docs/drills/drill-results.md` (+ reruns), post-incident review `docs/drills/post-incident-review-drill-2.md` |
| Load test 200 users / 10 min | ⚠️ run, SLO failed | `docs/load/`; shared 8-core host saturated by another project's stack |
| T3, T5 | ✅ | in-process tests; drill 5 dead-lettered malformed events |
| T8 replica kill | ⚠️ | service back in 25 s; single replica, so requests failed meanwhile |
| T10 clean rebuild | ⚠️ local only | `docker compose up` rebuilds from scratch; Azure scripts not re-runnable without a resource group |
| LLM unavailable → rule-based fallback | ✅ | `agents/core/llm.py` breaker; drill 3 kept chat working (HTTP 200) |
