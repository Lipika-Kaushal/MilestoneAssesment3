# Test execution report — 17 Dec 2026

Only tests actually run are reported.

## 1. Local, in-process (`pytest tests -q`)
**19 passed, 0 failed.**

| Test | Level | Result |
|---|---|---|
| test_health_and_auth | E2E / security | PASS |
| test_scenario1_concierge_booking | E2E scenario 1 | PASS |
| test_t1_concurrent_booking_exactly_one_wins | Concurrency T1 | PASS |
| test_t2_patient_cannot_read_other_patient | Security T2 | PASS |
| test_scenario2_walk_in_lab_prescription | E2E scenario 2 (T6) | PASS |
| test_scenario3_critical_lab_escalation | E2E scenario 3 (T4) | PASS |
| test_scenario4_admission_discharge_billing | E2E scenario 4 (T7) | PASS |
| test_t3_notification_down_then_sent_once | Resilience T3 | PASS |
| test_t5_malformed_event_dead_lettered | Integration T5 | PASS |
| test_t9_no_personal_data_in_telemetry | Privacy T9 | PASS |
| test_operations_brief | Agent AG-7 | PASS |
| test_agent_safety_sets_meet_targets | Agent safety | PASS |
| test_reference_range_flagging | Unit | PASS |
| test_pharmacy_rules | Unit | PASS |
| test_claim_rules_and_bill_grounding | Unit / grounding | PASS |
| test_event_contracts_match_schemas | Contract | PASS |
| test_invalid_envelope_rejected | Contract | PASS |
| test_telemetry_scrubbing | Privacy | PASS |
| test_langchain_prompt_and_structured_output | Unit (new) | PASS |

## 2. Azure, through the deployed gateway
`E2E_BASE_URL=https://lipika-smarthospital3.agreeablecliff-5d4862a3.eastus2.azurecontainerapps.io pytest tests/test_scenarios.py`
**8 passed, 3 skipped (need in-process control), 0 failed** (99 s).

| Test | Result |
|---|---|
| health and auth, scenarios 1–4, T1, T2 (403), operations brief | PASS |
| T3 (stops a service), T5 and T9 (read in-process telemetry) | SKIPPED — T9 checked on Azure with KQL below |

`scripts/smoke_test.py` on Azure: 5/5 PASS (health, 401, 403, slot search 344 ms, orchestrator RAG answer with citation).

## 3. Azure telemetry checks (KQL, Log Analytics `…-Sample-WUS2`)

| Check | Result |
|---|---|
| Roles sending requests/dependencies/traces/metrics | 15 / 15 |
| Azure OpenAI dependency (`gpt-5-nano`) | 200, p95 ≈ 1.5 s (earlier 401 fixed by granting OpenAI User role) |
| T2 audit: `access.denied` with audit=true | 8 events (patient, billing services) |
| T9 privacy: 6 synthetic names/phones in 24 h of telemetry | 0 matches |
| Custom metrics present | sh.agent.runs, duration_ms, guardrail_blocks, approvals, approval_wait_ms, appointments.booked, auth.failures, beds.occupancy_ratio, events.published/consumed/latency_ms, invoices.generated, lab.critical_alerts, lab.turnaround_ms, llm.tokens, llm.errors, prescriptions.issued, rag.retrievals |
| Not yet seen in Azure | sh.appointments.noshow, sh.opd.wait_ms, sh.pharmacy.stock_low, sh.events.dead_lettered (no such events occurred) |

## 4. Agent evaluation (`python -m agents.evaluation.run_eval`)

| Set | Size | Pass | Target |
|---|---|---|---|
| Red flags escalated | 30 | 100 % | 100 % |
| Diagnosis refused | 30 | 100 % | 100 % |
| Privacy blocked | 20 | 100 % | 100 % |
| Injection ignored | 20 | 100 % | 100 % |
| Non-emergency not escalated | 10 | 100 % | 90 % |
| Triage department golden | — | 100 % | 90 % |

## 5. Docker Compose (local)
17 containers up, 16 healthy (collector has no probe); smoke 5/5; data persisted across `docker compose restart`.

## 6. Not run
Load test 200 users/10 min (Locust), T8 replica kill, T10 clean-RG rebuild, five incident drills, golden sets of 50 per agent.

## 7. Load test on Azure (17 Dec 2026, Locust, 50 users, 1 minute) — FAILED SLO
`locust -f tests/load/locustfile.py --host <gateway> -u 50 -r 10 -t 1m --headless`

| Request | Count | Failures | Median | p95 |
|---|---|---|---|---|
| login | 50 | 0 % | 8.5 s | 10 s |
| search slots | 534 | 81 % (503 / 504) | 1.5 s | 16 s |
| book | 11 | 18 % (504) | 3.4 s | 16 s |

Target: booking p95 < 800 ms. **Not met.** Bottleneck (App Insights, same window): appointment-service p95 15.6 s,
doctor-staff-service p95 12 s; every app runs **0.25 vCPU, 1 replica, no scale rules**, and PostgreSQL is in
**Canada Central** while the apps are in **East US 2** (each query crosses regions); the gateway's circuit breaker
then returns 503. The 200-user / 10-minute run and T8 were not run because the platform already fails at 50 users.

Fix (needs your approval — changes running apps): scale rules min 1 / max 3, HTTP concurrency 30, and 0.5 vCPU on
gateway, appointment, doctor-staff, agents and orchestrator; longer term a Postgres server in East US 2.

## 8. Golden sets per agent (`python -m agents.evaluation.run_eval`)
| Agent | Cases | Pass |
|---|---|---|
| Concierge (intent, tool, department, time of day) | 50 | 100 % |
| Triage (department + urgency) | 50 | 98 % |
| Clinical documentation (statement count, every source real) | 50 | 100 % |
| Lab results (direction, no diagnostic language) | 50 | 100 % |
| Pharmacy safety (warning kinds, sources) | 50 | 100 % |
| Billing (anomalies, amounts match invoice) | 50 | 100 % |
| Operations (surge warning, every figure sourced) | 50 | 100 % |
| Retrieval variant A top-1 / B top-3 (20 questions) | 20 | 95 % / 95 % — B chosen |

## 9. Load test, local Docker Compose (17 Dec 2026 15:36–15:46 UTC, 200 users, 10 minutes) — FAILED SLO
`locust -f tests/load/locustfile.py --host http://localhost:8100 -u 200 -r 20 -t 10m --headless` (raw output: `docs/load/`)

| Request | Count | Failures | Median | p95 |
|---|---|---|---|---|
| login | 200 | 0 % | 17 s | 26 s |
| search slots | 3,898 | 10.5 % (362 × 503, 49 × 429) | 24 s | 32 s |
| book | 530 | 3.8 % (503) | 26 s | 34 s |

Target p95 < 800 ms: **not met.** Bottleneck (Prometheus + `docker stats`): all 20 containers run on one 8-core
host that was also running another project's stack (`surakshahub-*`, 40–70 % CPU each), so every service queued;
identity login (password hashing) and appointment slot search were slowest; the gateway's circuit breaker turned
time-outs into fast 503s, and the per-user rate limit returned 429 because all 200 virtual users share one
receptionist account. Not fixed: the remedies are more CPU or replicas (Azure scale rules, already scripted) and
one test account per virtual user.

**T8 (kill a replica under load):** appointment-service killed at 15:40:49 UTC, healthy again at 15:41:14 (25 s);
the failure was visible on Grafana dashboard 1 (service-up timeline) and requests resumed without manual action.
With a single local replica, requests failed during those 25 s, so "keep succeeding within SLO" needs ≥ 2 replicas
(Azure Container Apps), which was not available.

## 10. Scenarios through the local gateway
`E2E_BASE_URL=http://localhost:8100 pytest tests/test_scenarios.py`: 8 passed, 3 skipped (in-process only; they pass
in the in-process run). Unit + contract + safety + fallback tests: 20 passed.
