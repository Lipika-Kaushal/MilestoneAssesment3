# Incident Drill Report (PDF 7.11)

| | |
|---|---|
| Environment | `rg-smarthospital-dev` (synthetic data only) |
| Date of drill | _yyyy-mm-dd_ |
| Drill lead | _name_ |
| On-call engineer (follows the runbook) | _name - ideally someone who did not build the failing service_ |
| Observers | _names_ |
| Image tag / commit under test | _git sha_ |

**How to measure.** Write down the injection time (T0) before injecting. Detection = first alert notification
received (e-mail / webhook timestamp) - T0. Diagnosis = root cause stated in the incident channel - T0.
Recovery = service verified healthy (alert resolved, dashboard back to baseline) - T0. Target: detection <= 5 minutes (SLO 8).

## Summary

| # | Fault injected | Expected alert(s) | Alert fired? (rule, sev) | T0 (inject) | Detection time (min) | Diagnosis time (min) | Recovery time (min) | Runbook section followed | Data lost? | Pass / fail |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Stop the Lab Service container app | `alert-event-backlog-depth`, `alert-event-backlog-age`, `alert-deadletter-*`, `alert-service-down-replicas-lab-service`, `alert-high-failure-rate` (emr-service) | | | | | | [5](runbook.md#5-event-backlog), [1](runbook.md#1-service-down) | | |
| 2 | Make the Appointment database slow | `alert-booking-latency`, `alert-db-cpu` / `alert-db-connections` | | | | | | [3](runbook.md#3-booking-latency), [8](runbook.md#8-database-pressure) | | |
| 3 | Wrong Azure OpenAI deployment name for the Concierge Agent | `alert-config-error` and/or `alert-high-failure-rate` (agent-concierge), exception spike, `sh.agent.runs{status=failed}` | | | | | | [13](runbook.md#13-configuration-error), [9](runbook.md#9-llm-throttling) | | |
| 4 | 20 requests with an expired or forged token | `alert-suspicious-access-forbidden` (and 401 spike on workbook 6) | | | | | | [11](runbook.md#11-suspicious-access) | | |
| 5 | Publish a malformed event to a topic | `alert-deadletter-age`, `alert-deadletter-rate` | | | | | | [4](runbook.md#4-dead-letter-messages) | | |

Averages: detection _x_ min, diagnosis _x_ min, recovery _x_ min. Drills meeting the 5-minute detection SLO: _n_ / 5.

---

## Drill 1 - Stop the Lab Service container app

**Inject**
```bash
az containerapp revision list -g rg-smarthospital-dev -n lab-service --query "[?properties.active].name" -o tsv
az containerapp revision deactivate -g rg-smarthospital-dev -n lab-service --revision <active-revision>
# alternative: Portal > Container Apps > lab-service > Overview > Stop (Start to recover)
# then place several lab orders (scenario 2) so LabOrdered events accumulate on emr-events/lab-service
```

**Expected signal**: lab order events accumulate (Active messages on `emr-events`), backlog and dead-letter alerts, lab turnaround rises, failure rate on EMR calls to lab.

**Recover**
```bash
az containerapp revision activate -g rg-smarthospital-dev -n lab-service --revision <revision>
```
Confirm the backlog drains to 0 and no events were lost (published = consumed + dead-lettered).

| Item | Value |
|---|---|
| T0 | |
| First alert (rule, time) | |
| Diagnosis (what pointed to the cause) | |
| Recovery action and time | |
| Backlog drained at | |
| Events lost (count, evidence) | |
| Screenshot: alert e-mail / Alerts blade | `![drill1-alert](screenshots/drill1-alert.png)` |
| Screenshot: workbook 4 (active messages, latency) | `![drill1-dashboard](screenshots/drill1-dashboard.png)` |
| Screenshot: end-to-end trace / application map | `![drill1-trace](screenshots/drill1-trace.png)` |

## Drill 2 - Make the Appointment database slow

**Inject** (choose one)
```sql
-- from an allowed client: hold a lock on the appointment table for 10 minutes
BEGIN; LOCK TABLE appointments IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep(600); ROLLBACK;
-- or a CPU-heavy query in the appointment database
SELECT count(*) FROM generate_series(1, 300000000);
```
Then run the booking load test (`k6`/`locust`) or repeated `POST /v1/appointments`.

**Expected signal**: booking p95 alert, database pressure alert, traces show slow `db.query` spans.

**Recover**: cancel the query (`SELECT pg_cancel_backend(<pid>)`); compare workbook 2 before and after.

| Item | Value |
|---|---|
| T0 | |
| First alert (rule, time) | |
| Slowest span in the trace (name, duration) | |
| Recovery action and time | |
| p95 before / during / after (ms) | |
| Screenshot: alert | `![drill2-alert](screenshots/drill2-alert.png)` |
| Screenshot: workbook 2 DB panels | `![drill2-dashboard](screenshots/drill2-dashboard.png)` |
| Screenshot: slow transaction (db.query span) | `![drill2-trace](screenshots/drill2-trace.png)` |

## Drill 3 - Wrong Azure OpenAI deployment name for the Concierge Agent

**Inject**
```bash
az containerapp update -g rg-smarthospital-dev -n agent-concierge --set-env-vars CHAT_DEPLOYMENT=does-not-exist
# then send chat requests: POST /v1/chat "I need a skin doctor tomorrow morning"
```

**Expected signal**: agent failures and LLM errors; chat falls back to a friendly error; exception spike.

**Recover**
```bash
az containerapp update -g rg-smarthospital-dev -n agent-concierge --set-env-vars CHAT_DEPLOYMENT=chat
```
(new revision). Confirm `sh.agent.runs{status=ok}` resumes.

| Item | Value |
|---|---|
| T0 | |
| First alert (rule, time) | |
| User-visible behaviour (fallback message shown?) | |
| Recovery action and time | |
| Screenshot: alert | `![drill3-alert](screenshots/drill3-alert.png)` |
| Screenshot: workbook 5 (runs by status, LLM errors) | `![drill3-dashboard](screenshots/drill3-dashboard.png)` |
| Screenshot: exception / failed llm.call span | `![drill3-trace](screenshots/drill3-trace.png)` |

## Drill 4 - 20 requests with an expired or forged token

**Inject**
```bash
GW=https://<apim>.azure-api.net
FORGED="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ4Iiwicm9sZSI6ImRvY3RvciJ9.invalidsignature"
for i in $(seq 1 20); do curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $FORGED" "$GW/v1/patients"; done
# plus: 20 requests with a valid patient token to a doctor-only endpoint (403 / access.denied)
```

**Expected signal**: failed-login and 403 metrics, suspicious-access alert, audit entries.

**Recover**: block the source (APIM `ip-filter` or disable the account); confirm no data was returned (all 401/403).

| Item | Value |
|---|---|
| T0 | |
| First alert (rule, time) | |
| Status codes returned (expect 401 / 403 only) | |
| Audit entries found (count) | |
| Recovery action and time | |
| Screenshot: alert | `![drill4-alert](screenshots/drill4-alert.png)` |
| Screenshot: workbook 6 | `![drill4-dashboard](screenshots/drill4-dashboard.png)` |
| Screenshot: AppRequests 401/403 query | `![drill4-trace](screenshots/drill4-trace.png)` |

## Drill 5 - Publish a malformed event to a topic

**Inject**: Service Bus Explorer (portal) > topic `lab-events` > *Send messages*: body `{"event_type":"LabResultReady","data":"not-an-object"}`, application property `event_type=LabResultReady`, no `event_id`.

**Expected signal**: consumer error; the message moves to the dead-letter queue after 5 deliveries; alert fires.

**Recover**: fix the consumer's validation (reject immediately to dead-letter with `EVENT_DEAD_LETTER`), replay valid messages, discard the malformed one (record its message id).

| Item | Value |
|---|---|
| T0 | |
| First alert (rule, time) | |
| Dead-letter reason shown | |
| Recovery action and time | |
| Screenshot: alert | `![drill5-alert](screenshots/drill5-alert.png)` |
| Screenshot: workbook 4 dead-letter panels | `![drill5-dashboard](screenshots/drill5-dashboard.png)` |
| Screenshot: dead-letter message properties | `![drill5-trace](screenshots/drill5-trace.png)` |

## Findings and follow-ups

| # | Finding (what monitoring caught or missed) | Action | Owner | Due |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |

The full post-incident review for one drill is in [`post-incident-review.md`](post-incident-review.md).
