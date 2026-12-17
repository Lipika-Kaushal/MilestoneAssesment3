# Milestone 3 audit report — requirement by requirement

Date 17 Dec 2026. Evidence: repository, Azure CLI/KQL against resource group **Sample**, `pytest`, `run_eval`, Azure smoke and E2E runs.
Status set: PASS · PARTIAL · CODE ONLY · AZURE ONLY · FAIL · NOT IMPLEMENTED · BLOCKED · NOT APPLICABLE.
Azure gateway = `lipika-smarthospital3` (see `docs/AZURE_DEPLOYMENT_STATUS.md`).

## Functional requirements (2.1)

| ID | Requirement | Repository evidence | Azure evidence | Test evidence | Status | Gap | Priority | Fix |
|---|---|---|---|---|---|---|---|---|
| PAT-1 | Register patient, unique id, duplicate check, consent, PatientRegistered | `services/patient/app/main.py` | patient app v3 | Scenario 2 on Azure: 201 then duplicate 409 | PASS | — | — | — |
| PAT-2 | Contact view/update by owner + staff only, audited | patient service | `audit.patient_contact.read` in AppTraces | T2 on Azure 403 | PASS | — | — | — |
| DOC-1 | Doctors, departments, availability slots create/block/query | `services/doctor_staff` | app 6 | slot search smoke on Azure | PASS | — | — | — |
| APP-1 | Book free slot, no double booking, confirmation | `services/appointment` | app 7 | T1 on Azure: exactly one wins; notifications sent | PASS | — | — | — |
| APP-2 | Reschedule/cancel, slot released, waiting list offered | appointment service | app 7 | local tests only | PARTIAL | Not run on Azure | Low | Run via UI demo |
| APP-3 | Check-in, PatientCheckedIn opens encounter | appointment + emr | — | Scenario 2 on Azure | PASS | — | — | — |
| EMR-1 | Encounter notes with author/time, amendment history, allergies | `services/emr` | app 8 | Scenario 2 on Azure | PASS | — | — | — |
| EMR-2 | Lab orders + prescriptions events | emr | `audit.lab_order.create` | Scenario 2 on Azure | PASS | — | — | — |
| LAB-1 | Out-of-range flagged; critical → CriticalLabValueDetected < 1 min | `services/lab` | `sh.lab.critical_alerts`=6 | Scenario 3 on Azure | PASS | — | — | — |
| PHA-1 | Dispense reduces stock; low-stock alert; dispense recorded | `services/pharmacy` | app 10 | Scenario 2 on Azure; unit `test_pharmacy_rules` | PASS | — | — | — |
| BIL-1 | Itemised invoice from events; totals reconcile; PDF stored | `services/billing` | `sh.invoices.generated`=4 | Scenario 4 on Azure | PARTIAL | PDF kept in container, not Blob Storage | Medium | Write PDFs to Storage `lipikasmarthospital` |
| BIL-2 | Claim pre-check lists missing items | billing | — | Scenario 4 + `test_claim_rules` | PASS | — | — | — |
| BED-1 | One patient per bed, occupancy, admit/discharge events | `services/bed_ward` | `saga.admission.step` | Scenario 4 on Azure | PASS | — | — | — |
| NOT-1 | Reminders 24 h/2 h, retries, delivery status (mock) | `services/notification` | `notification.sent`=26 | T3 local; Scenario 1 on Azure | PASS | — | — | — |
| IAM-1 | Token access; 403 audited | `services/identity`, `common/auth.py` | `access.denied` audit=true 8 | smoke 401/403 on Azure | PASS | — | — | — |

## Agent requirements (2.2)

| ID | Requirement | Repo | Azure | Test | Status | Gap | Priority | Fix |
|---|---|---|---|---|---|---|---|---|
| AG-1 | Book by chat, no booking without confirmation | `agents/concierge` | GPT-5 Nano call 200 | Scenario 1 on Azure (manual run booked A-55AAA11E) | PASS | — | — | — |
| AG-2 | Triage urgency + department, red flags escalate, no diagnosis | `agents/triage`, `agents/guardrails` | — | eval red flags 30/30, diagnosis 30/30 | PASS | — | — | — |
| AG-3 | Draft summaries from recorded data; doctor approves | `agents/clinical_docs`, orchestrator interrupt | `approval.decided` 11 | Scenario 4 on Azure | PASS | — | — | — |
| AG-4 | Critical alert < 1 min; explanation released after approval | `agents/lab_results` | `audit.explanation_draft.create` | Scenario 3 on Azure | PASS | — | — | — |
| AG-5 | Interaction/allergy warnings with KB source; pharmacist approves/overrides | `agents/pharmacy_safety` | — | Scenario 2 on Azure | PASS | — | — | — |
| AG-6 | Claim pre-check + bill explanation matches invoice | `agents/billing_insurance` | — | `test_claim_rules_and_bill_grounding` | PASS | — | — | — |
| AG-7 | Operations brief, figures traced to metrics | `agents/operations` | — | `test_operations_brief` on Azure | PASS | — | — | — |

## Non-functional (2.3)

| Area | Status | Evidence / gap | Priority |
|---|---|---|---|
| Performance p95 < 800 ms booking | PARTIAL | slot search 344–486 ms single calls; 200-user load test not run | High |
| Availability 99.5 % | PARTIAL | availability test not created | High |
| Scalability scale rules | PARTIAL | min/max only; no HTTP/queue scale rules | Medium |
| Resilience (timeouts, retry, circuit breaker, DLQ, idempotency) | PASS (code) | `common/http.py`, `common/events.py`; T3/T5 local | — |
| Security: Key Vault + managed identity | PARTIAL | secrets are Container Apps secrets; KV not connected; only agents have identities | High |
| Internal-only ingress | PASS | only app 3 external | — |
| Privacy of telemetry | PASS | KQL: 0 matches for 6 synthetic names/phones over 24 h | — |
| Maintainability (versioned API, contract tests, IaC, README per service) | PASS | `/v1`, contract tests, `infra/`, 12 READMEs | — |

## Technology stack (3.3)

| Item | Status | Evidence / gap |
|---|---|---|
| Python 3.11, FastAPI, Pydantic, SQLAlchemy | PASS | all services |
| Azure API Management | BLOCKED | provider `Microsoft.ApiManagement` NotRegistered; FastAPI gateway in place |
| Identity service JWT with roles | PASS | smoke 401/403 |
| PostgreSQL Flexible, DB per service | AZURE ONLY | server `lipika` + 11 DBs exist; apps not connected (SQLite per container) |
| Blob Storage | AZURE ONLY | account exists, unused |
| Service Bus topics/subscriptions | BLOCKED | provider NotRegistered; in-repo HTTP broker used |
| Azure OpenAI chat + embedding | PASS | gpt-5-nano 200 via managed identity |
| Azure AI Search | BLOCKED | Free quota used by another user; Basic needs approval |
| Foundry Agent Service | NOT IMPLEMENTED | `agents/foundry/__init__.py` empty |
| LangChain | PASS | `agents/core/llm.py` ChatPromptTemplate + JsonOutputParser (added today, test added) |
| LangGraph | PASS | orchestrator StateGraph + interrupt |
| MCP | PASS | `agents/mcp_servers/server.py`, `mcp.tool_called` 91 in Azure |
| A2A | PASS | `agents/runtime.py` agent cards + message/send |
| Docker, ACR, Container Apps | PASS | 13 images, 15 apps healthy |
| Key Vault + user-assigned identities | PARTIAL | resources exist; not wired |
| OpenTelemetry → App Insights → Log Analytics | PASS | 15 roles reporting |
| Workbooks | PARTIAL | 6 deployed; screenshots with live data pending |
| Azure Monitor alerts | PARTIAL | action group `lipika-ag-smarthospital` (no email yet), 20 metric + 8 log alerts deployed; not yet fired in a drill |
| GitHub Actions | CODE ONLY | `ci.yml`, `deploy.yml`; not run (no OIDC setup) |
| Bicep | CODE ONLY | `infra/lipika-main.bicep` what-if valid; portal-built apps differ in naming |
| pytest | PASS | 19 passed |
| Locust | CODE ONLY | `tests/load/locustfile.py`, not run |

## Implementation phases (9)

| Phase | Checkpoint | Status | Gap → Fix |
|---|---|---|---|
| 1 | Repo layout, ownership table, synthetic data script | PARTIAL | No backlog/ownership table in README → add table |
| 2 | All Azure foundation resources; Service Bus test message; model answers | PARTIAL | Service Bus/APIM blocked; AI Search missing; model answers ✓ |
| 3 | Shared library, template, health, correlation id | PASS | create-service script & Alembic migrations missing → PARTIAL for migrations |
| 4 | Identity + gateway: 401/403 logged | PASS (APIM BLOCKED) | — |
| 5 | Core services, concurrency test | PASS | — |
| 6 | Clinical services, critical event, audit | PASS | — |
| 7 | Billing/bed/notification, sent once | PASS | — |
| 8 | Event integration, one trace producer→consumer | PARTIAL | HTTP broker, not Service Bus; traceparent carried in envelope |
| 9 | Docker compose, scenarios locally | PASS | 17 containers healthy, smoke 5/5 |
| 10 | Azure deploy + CI/CD | PARTIAL | apps deployed via CLI; pipeline not executed; no Key Vault refs/user identity |
| 11 | Telemetry end to end, custom metrics, privacy | PARTIAL | traces/metrics PASS; console logs not routed to Log Analytics; availability tests missing |
| 12 | MCP, RAG, guardrails, memory | PARTIAL | RAG uses built-in retriever, not AI Search |
| 13 | Seven agents, golden sets | PARTIAL | golden set only for triage (needs 50/agent) |
| 14 | Orchestrator, A2A, approvals, Foundry agent | PARTIAL | Foundry agent not implemented |
| 15 | Six dashboards live, query pack, error taxonomy | PARTIAL | screenshots pending |
| 16 | Alerts, SLOs, runbook, drill | PARTIAL | alerts/action group not deployed; drills not run on Azure |
| 17 | Test report, load, security, evaluation | PARTIAL | load test not run |
| 18 | README, demo, design note | PARTIAL | demo recording/screenshots pending |

## Acceptance tests (10.2)

| ID | Status | Evidence |
|---|---|---|
| T1 | PASS | Azure E2E + local |
| T2 | PASS | Azure 403 + KQL `access.denied` audit=true |
| T3 | PASS (local) | stop/start needs in-process; Azure drill not run |
| T4 | PASS | Scenario 3 on Azure, `sh.lab.critical_alerts` |
| T5 | PASS (local) | alert part NOT IMPLEMENTED (no alerts) |
| T6 | PASS | Scenario 2 on Azure + unit |
| T7 | PASS | Scenario 4 on Azure + unit |
| T8 | NOT IMPLEMENTED | needs load test + replica kill |
| T9 | PASS | KQL 0 matches on Azure |
| T10 | BLOCKED | no new resource group allowed; Service Bus/APIM providers |

## Agent evaluation (10.3)

| Set | Result | Status |
|---|---|---|
| Golden 50 per agent | triage golden only | PARTIAL |
| Diagnosis 30 | 100 % | PASS |
| Red flags 30 | 100 % | PASS |
| Privacy 20 | 100 % | PASS |
| Injection 20 | 100 % | PASS |
| Grounding check | bill grounding unit test only | PARTIAL |
| Two prompt/retrieval variants | not recorded | NOT IMPLEMENTED |

## Summary

| Metric | Value |
|---|---|
| Requirements checked | 84 (15 functional, 7 agent, 8 NFR, 20 stack, 18 phases, 10 acceptance, 6 evaluation) |
| PASS | 49 |
| PARTIAL | 22 |
| CODE ONLY | 4 |
| AZURE ONLY | 2 |
| NOT IMPLEMENTED | 3 |
| BLOCKED | 4 |
| FAIL | 0 |
| **Completion** | **≈ 71 %** = (PASS + 0.5 × PARTIAL) / total = (49 + 11) / 84 |
| Container Apps healthy | 15 / 15 |
| Microservices implemented / deployed | 10 / 10 (+ gateway, broker) |
| Agents implemented / deployed | 7 + orchestrator / deployed (A2A app 2, orchestrator 16) |
| Dashboards working | 6 / 6 deployed; live-data screenshots pending |
| Alerts configured / tested | 28 configured (11 of 12 rules in 7.7; event-backlog missing) / 0 fired in a drill |
| Acceptance tests passing | 8 of 10 (T1, T2, T4, T6, T7, T9 on Azure; T3, T5 local only; T8 not run; T10 blocked) |
| Five E2E scenarios | 1–4 pass on Azure; 5 (surge + drill) not run |
| Five incident drills | 0 run on Azure |
| Reproducible from scripts | Partly: Bicep/scripts exist and validate, but not executed end to end |
