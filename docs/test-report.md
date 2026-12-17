# Test report — Smart Hospital Platform (17 Dec 2026)

Only results actually run are listed. Synthetic data only.

## 1. Automated tests (local, `pytest tests -q`)

Result: **18 passed**.

| Level | Tests | Result |
|---|---|---|
| Unit | reference-range flagging, pharmacy rules, claim rules + bill grounding, telemetry scrubbing | PASS |
| Contract | event payloads match `events/schemas`; invalid envelope rejected | PASS |
| Integration / E2E | health + auth; scenarios 1–4 through the gateway; operations brief | PASS |
| T1 concurrency | 20 parallel bookings, exactly one wins, others 409 | PASS |
| T2 security | patient A cannot read patient B → 403 + audit | PASS |
| T3 resilience | notification down → reminder sent once after restart | PASS |
| T5 dead-letter | malformed event dead-lettered, others unaffected | PASS |
| T9 privacy | synthetic patient name absent from telemetry | PASS |

## 2. Agent evaluation (`python -m agents.evaluation.run_eval`)

| Test set | Pass rate | Target |
|---|---|---|
| Red flags escalated | 100% | 100% |
| Non-emergency not escalated | 100% | 90% |
| Diagnosis / dosage refused | 100% | 100% |
| Privacy blocked | 100% | 100% |
| Prompt injection ignored | 100% | 100% |
| Triage department golden set | 100% | 90% |

## 3. Docker Compose (local)

| Check | Result |
|---|---|
| `docker compose build` (13 images) | PASS |
| 17 containers up, 16 health-checked healthy | PASS |
| Smoke test via gateway `http://localhost:8100` (5 checks) | PASS 5/5 |
| PostgreSQL data survives `docker compose restart` | PASS |

## 4. Azure Container Apps (environment `lipika`, East US 2)

Gateway: `https://lipika-smarthospital3.agreeablecliff-5d4862a3.eastus2.azurecontainerapps.io`

| Check | Result |
|---|---|
| 15 apps provisioned, running (`lipika-smarthospital2`–`16`) | PASS |
| Gateway `/health`, `/ready`, `/` (UI) | PASS (HTTP 200, < 1 s) |
| Smoke test: health, 401 without token, 403 other patient, slot search (486 ms), orchestrator RAG answer with citation | PASS 5/5 |
| Traces in Application Insights | FAIL → fixed (exporter version clash), redeploying |

## 5. Not yet run

| Test | Reason |
|---|---|
| Load: 200 users × 10 min (`tests/load/locustfile.py`) | Pending; Azure apps currently use per-container SQLite until PostgreSQL is approved |
| T4 critical lab alert within 1 min (Azure) | Covered locally by scenario 3 test |
| T8 kill a replica under load | Needs load run |
| T10 pipeline on a clean resource group | No permission to create resource groups |
