# Smart Hospital Platform - On-call Runbook

Synthetic data only. One section per alert rule in `monitoring/alerts/alerts.bicep` (PDF 7.7 and 7.11).
Every alert links here through the `runbook` custom property; the section anchor is in the alert description.

**Before you start (every alert)**

1. Open the alert in *Azure Monitor > Alerts*; note the fired time, dimensions (service, topic, role) and severity.
2. Open the matching workbook (*Monitor > Workbooks > Smart Hospital 1..6*) with the time range set to 30 minutes before the alert.
3. Grab one failing `x-correlation-id` (response header, or `Properties.correlation_id` in AppTraces) and run
   [`queries/03-follow-business-flow.kql`](queries/03-follow-business-flow.kql) to see the whole flow.
4. Check whether a deployment happened just before: workbook 1 > *Deployment revision per app*, or
   `az containerapp revision list -g rg-smarthospital-dev -n <app> -o table`.
5. Record times for the drill report: alert fired (detection), cause identified (diagnosis), service restored (recovery).

Common commands (resource group `rg-smarthospital-dev`):

```bash
# roll back one app to the previous image (single-revision mode creates a new revision from it)
az containerapp revision list -g rg-smarthospital-dev -n <app> --query "[].{name:name, image:properties.template.containers[0].image, active:properties.active, created:properties.createdTime}" -o table
az containerapp update -g rg-smarthospital-dev -n <app> --image <previous-image>
# restart the active revision
az containerapp revision restart -g rg-smarthospital-dev -n <app> --revision <revision>
# scale out
az containerapp update -g rg-smarthospital-dev -n <app> --min-replicas 2 --max-replicas 6
# live console logs
az containerapp logs show -g rg-smarthospital-dev -n <app> --follow --tail 100
```

Escalation contacts (fill in for your team): **Service owners** = per-service owner list in the root README;
**Platform owner** = Azure / CI-CD owner; **Clinical lead** = named clinical sponsor; **Security contact** = security / compliance owner.

---

## 1. Service down

| | |
|---|---|
| Alerts | `alert-service-down-availability-*` (availability test fails from 2+ locations), `alert-service-down-replicas-<app>` (no running replica) - **Sev 1** |
| Meaning | Patients and staff cannot reach the platform or one service has no running replica. |
| Workbook / query | Workbook 1 *Platform and Service Health* (availability, replicas, system events); [`18-container-restarts-and-probe-failures.kql`](queries/18-container-restarts-and-probe-failures.kql) |

**Confirm**
- `curl -i https://<apim>.azure-api.net/health` from your machine. 200 = APIM and gateway are up (test location issue); 5xx/timeout = real outage.
- Workbook 1 > *Availability tests by location*: which test and how many locations fail.
- Workbook 1 > *Restarts, probe failures and crashes*: `ProbeFailed`, `ContainerCrashing`, `ImagePullBackOff`?
- Application map (App Insights > Application map): which node is red.
- Image pull errors -> identity lacks `AcrPull` or the tag does not exist (`az acr repository show-tags -n <acr> --repository <image>`).
- `CONFIG_ERROR` in logs -> missing Key Vault secret (see section 13).

**Mitigate**
- Recent deployment: roll back to the previous image (commands above) or re-run the deploy workflow on the previous commit.
- Crash loop without a deployment: restart the revision; check `/ready` dependencies (database, Service Bus, Key Vault).
- Scaled to zero / no replica: `az containerapp update --min-replicas 1`.
- APIM issue only (backends healthy when called inside the environment): check the APIM global policy and named value `jwt-secret` (Key Vault reference status in *APIM > Named values*).

**Escalate** to the service owner after 15 minutes without a cause; to the platform owner if several services are down.

## 2. High failure rate

| | |
|---|---|
| Alert | `alert-high-failure-rate` - failed requests > 5 % for 5 minutes on any service (min 20 requests) - **Sev 2** |
| Meaning | Users of one service get errors; the dimension `AppRoleName` names the service. |
| Workbook / query | Workbook 1 *RED metrics per service*; workbook 2 *HTTP error codes*, *Error taxonomy codes*, *Exceptions by type*; [`01-failure-rate-per-service.kql`](queries/01-failure-rate-per-service.kql), [`14-error-codes-by-service.kql`](queries/14-error-codes-by-service.kql) |

**Confirm**
- Which status codes: 5xx = our fault; 401/403 spike = see section 11; 409 = `DB_CONFLICT` (expected under concurrent booking, not an outage).
- Workbook 2 *Outbound dependency failures*: is the failing service a victim of a downstream (`DEP_TIMEOUT` / `DEP_UNAVAILABLE`)?
- Failures blade in App Insights: top exception type and the operation; open one end-to-end transaction.
- Recent deployment? (workbook 1 revisions).

**Mitigate**
- Roll back the last revision if the errors started with it.
- Downstream outage: fix the downstream (section 1); circuit breakers should keep the caller responsive.
- Database errors: section 8.
- Scale out if the errors are timeouts under load.

**Escalate** to the service owner.

## 3. Booking latency

| | |
|---|---|
| Alert | `alert-booking-latency` - p95 of `POST /v1/appointments` > 800 ms for 10 minutes - **Sev 3** |
| Meaning | Booking is slow; SLO "95 % of booking requests faster than 800 ms" is burning. |
| Workbook / query | Workbook 2 *Top slow operations*, *Database query duration*, *PostgreSQL connections and CPU*; [`07-slowest-endpoints.kql`](queries/07-slowest-endpoints.kql) |

**Confirm**
- Open a slow `POST /v1/appointments` transaction: is the time in `db.query` spans, in calls to doctor-staff-service, or in the service itself?
- Workbook 2 DB panels: CPU / connections high -> section 8 (drill 2 lands here).
- Replica count of appointment-service vs load (HTTP concurrency rule scales at 50 concurrent requests).

**Mitigate**
- Remove the cause (long-running query, missing index, lowered DB capacity).
- Scale appointment-service out (`--min-replicas 2`).
- Compare the workbook before and after.

**Escalate** to the appointment service owner; to the platform owner if the database is the cause.

## 4. Dead-letter messages

| | |
|---|---|
| Alerts | `alert-deadletter-age` (a dead-lettered message present for 15 minutes, per topic) and `alert-deadletter-rate` (> 5 dead-lettered in 10 minutes) - **Sev 2** |
| Meaning | Events could not be processed after 5 deliveries; some downstream state (EMR, billing, notification) is missing until replay. |
| Workbook / query | Workbook 4 *Dead-letter messages per topic*, *Dead-lettered events per subscription*; [`11-deadletter-by-event-type.kql`](queries/11-deadletter-by-event-type.kql), [`06-servicebus-deadletter.kql`](queries/06-servicebus-deadletter.kql) |

**Confirm**
- Which subscription (= consumer service) and which `event_type`.
- Peek the dead-letter queue (Service Bus Explorer in the portal: topic > subscription > Dead-letter). Read `DeadLetterReason` / `DeadLetterErrorDescription` and the `event_type` application property. Do not copy message bodies into tickets.
- One bad message (validation error, malformed envelope - drill 5) or a broken consumer (all messages failing, exceptions in AppExceptions for that service)?

**Mitigate**
- Broken consumer: roll back or fix the consumer, then replay.
- Bad data: fix the validation so it rejects cleanly; replay only the valid messages; record discarded event_ids.
- Replay: Service Bus Explorer > Dead-letter > *Re-send selected messages*, or the service's `failed_work` re-drive endpoint. Consumers are idempotent (event_id), so replay is safe.

**Escalate** to the consumer service owner.

## 5. Event backlog

| | |
|---|---|
| Alerts | `alert-event-backlog-depth` (active messages > 50 on lab-events / emr-events for 5 minutes) and `alert-event-backlog-age` (publish-to-consume latency of lab or prescription events > 2 minutes) - **Sev 2** |
| Meaning | Lab orders, results or prescriptions are waiting; clinical delay. Drill 1 (lab-service stopped) lands here. |
| Workbook / query | Workbook 4 *Active messages per topic*, *Publish vs consume rate*, *Oldest message age proxy*; workbook 3 *Lab turnaround*; [`16-lab-turnaround-by-test-group.kql`](queries/16-lab-turnaround-by-test-group.kql), [`18-container-restarts-and-probe-failures.kql`](queries/18-container-restarts-and-probe-failures.kql) |

**Confirm**
- Consumer replicas: `az containerapp replica list -g rg-smarthospital-dev -n lab-service -o table`. Zero = stopped or crashing.
- Consumer errors / slow DB (section 8)?
- Publish rate unusually high (surge) vs consume rate flat?

**Mitigate**
- Start / restart the consumer (`az containerapp revision restart ...` or re-activate the revision if it was deactivated).
- Scale consumers (KEDA azure-servicebus rule scales on 20 messages per replica; raise `--max-replicas`).
- Fix the slow query; temporarily pause non-critical producers if needed.
- Confirm the backlog drains to zero and that no events were lost (published = consumed + dead-lettered for the window).

**Escalate** to the platform owner.

## 6. Critical lab alert late

| | |
|---|---|
| Alert | `alert-critical-lab-late` - `CriticalLabValueDetected` not acknowledged within the target (15 minutes, parameter `criticalAckTargetMinutes`) - **Sev 1** |
| Meaning | A doctor may not know about a critical value. Patient-safety issue: act immediately. |
| Workbook / query | Workbook 3 *Critical lab alerts by status*, *Critical alert acknowledgement time*; [`10-critical-lab-ack-time.kql`](queries/10-critical-lab-ack-time.kql), [`03-follow-business-flow.kql`](queries/03-follow-business-flow.kql) |

**Confirm**
- Trace the event: lab-service (`CriticalLabValueDetected` published) -> Service Bus `lab-events` -> notification-service and agent-orchestrator / Lab Results Agent -> notification sent -> doctor acknowledgement. Use the correlation_id.
- Which hop failed: publish (outbox), consumer backlog (section 5), dead-letter (section 4), notification failure, or simply no acknowledgement?

**Mitigate**
- Clinical first: the clinical lead calls the ordering doctor (synthetic scenario: record the call in the drill report).
- Re-send the notification manually (notification-service re-drive / `POST /v1/notifications`).
- Fix the failing hop, then confirm `sh.lab.critical_alerts{status=acknowledged}` increases.

**Escalate** immediately to the clinical lead and the lab service owner.

## 7. Container instability

| | |
|---|---|
| Alert | `alert-restarts-<app>` - more than 3 restarts in 15 minutes - **Sev 2** |
| Meaning | An app is crash-looping or failing liveness probes. |
| Workbook / query | Workbook 1 *Restarts per service*, *Restarts, probe failures and crashes*; [`18-container-restarts-and-probe-failures.kql`](queries/18-container-restarts-and-probe-failures.kql) |

**Confirm**
- `az containerapp logs show -n <app> --type system` and `--type console`: OOM (memory), unhandled exception at start-up, `CONFIG_ERROR`, probe timeouts.
- Memory panel in workbook 1 close to the limit (1 GiB) -> OOM kill.

**Mitigate**
- Roll back if a new revision; raise memory (`--memory 2Gi --cpu 1.0`) for OOM; fix missing configuration (section 13).
- Slow start: the startup probe allows about 100 seconds; adjust if the image genuinely needs longer.

**Escalate** to the service owner.

## 8. Database pressure

| | |
|---|---|
| Alerts | `alert-db-cpu` (CPU > 85 % for 10 minutes), `alert-db-connections` (active connections > 40 = 80 % of B1ms limit for 10 minutes) - **Sev 3** |
| Meaning | PostgreSQL (one server, database per service) is saturated; latency and errors will follow. Drill 2 lands here. |
| Workbook / query | Workbook 2 *PostgreSQL connections and CPU*, *Database query duration*; [`07-slowest-endpoints.kql`](queries/07-slowest-endpoints.kql) |

**Confirm**
- Which service's `db.query` spans got slower (workbook 2).
- On the server (from an allowed IP): `SELECT pid, datname, state, now()-query_start AS age, left(query,80) FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC;`
- Connection leaks: connections per `datname` in `pg_stat_activity` vs pool size x replicas.

**Mitigate**
- Cancel the long-running query: `SELECT pg_cancel_backend(<pid>);` (or `pg_terminate_backend`).
- Restore capacity if it was lowered; scale the server (`az postgres flexible-server update --sku-name Standard_B2s`).
- Reduce pool size / max replicas of the offending service.

**Escalate** to the platform owner.

## 9. LLM throttling

| | |
|---|---|
| Alert | `alert-llm-throttling` - Azure OpenAI 429 rate > 10 % for 10 minutes - **Sev 3** |
| Meaning | Agents are being throttled; chat answers slow down or fall back. |
| Workbook / query | Workbook 5 *LLM errors by code*, *Model latency*, *Tokens per day*; [`17-llm-429-rate.kql`](queries/17-llm-429-rate.kql), [`12-token-cost-per-agent-per-day.kql`](queries/12-token-cost-per-agent-per-day.kql) |

**Confirm**
- `sh.llm.errors` by code and deployment; Azure OpenAI resource > Metrics > *Azure OpenAI Requests* split by StatusCode.
- Quota: Azure AI Foundry > Quotas for the `chat` deployment (TPM). A token spike from one agent (workbook 5) or a loop?
- Drill 3 (wrong deployment name) shows 404 / `CONFIG_ERROR` rather than 429 - see section 13.

**Mitigate**
- Reduce parallelism (agent max replicas), lower `MAX_TOKENS_PER_REQUEST`.
- Raise deployment capacity (`chatCapacity` parameter, redeploy) if quota allows.
- Booking falls back to the rule-based flow; confirm the Concierge returns the friendly fallback message.

**Escalate** to the platform owner.

## 10. Guardrail spike

| | |
|---|---|
| Alert | `alert-guardrail-spike` - guardrail blocks in 24 h > 3 x the previous 24 h (floor 5) - **Sev 3** |
| Meaning | Either an attack (prompt injection attempts), a prompt / model change causing unsafe drafts, or an over-strict rule. |
| Workbook / query | Workbook 5 *Guardrail blocks by rule*, *Runs by agent and status*; [`15-guardrail-blocks-by-rule.kql`](queries/15-guardrail-blocks-by-rule.kql), [`04-agent-runs-blocks-approvals.kql`](queries/04-agent-runs-blocks-approvals.kql) |

**Confirm**
- Which rule and agent; did a new agents revision ship?
- Blocks concentrated on one user role / source -> treat as suspicious access (section 11).

**Mitigate**
- Bad release: roll back the agents image.
- Attack: block the account / token at identity-service, inform the security contact.
- Over-strict rule: tune it with the evaluation set before re-release; never disable a clinical-safety rule in production.

**Escalate** to the AI tech lead; security contact for attacks.

## 11. Suspicious access

| | |
|---|---|
| Alerts | `alert-suspicious-access-forbidden` (> 10 `access.denied` in 5 minutes from one source or role) and `alert-suspicious-access-after-hours` (restricted-record access outside 08:00-20:00 IST) - **Sev 2** |
| Meaning | Possible credential misuse, enumeration or insider access. Drill 4 (expired / forged tokens) lands here. |
| Workbook / query | Workbook 6 *Security and Audit*; [`05-forbidden-access-by-role.kql`](queries/05-forbidden-access-by-role.kql), [`13-after-hours-restricted-access.kql`](queries/13-after-hours-restricted-access.kql) |

**Confirm**
- Who (user id / role from the audit store, not from telemetry), which role, which records (`patient_ref` only), when, from where.
- Failed logins (`auth.login_failed`) and 401s at APIM (forged/expired tokens are rejected by `validate-jwt` with `AUTH_INVALID`).
- Confirm no data was returned: all requests for that source have 401/403 status in AppRequests.
- After-hours access may be a legitimate night shift: check the roster before acting.

**Mitigate**
- Disable the account / revoke tokens in identity-service; rotate `JWT_SECRET` if forgery is suspected (update Key Vault `jwt-secret` and `jwt-secret-b64`, then restart apps and refresh the APIM named value).
- Block the source IP in APIM (add an `ip-filter` policy) if it is external.
- Review the audit log and inform the security contact.

**Escalate** to the security contact (always).

## 12. Token or cost budget

| | |
|---|---|
| Alerts | `alert-token-budget` (daily tokens per agent > `DAILY_TOKEN_BUDGET`) - **Sev 3**; budget `budget-smarthospital` e-mails at 80 % and 100 % actual and 100 % forecast of the monthly amount |
| Meaning | AI or Azure spend is above plan. |
| Workbook / query | Workbook 5 *Tokens and estimated cost per agent per day*; [`12-token-cost-per-agent-per-day.kql`](queries/12-token-cost-per-agent-per-day.kql); Cost Management > Cost analysis for the resource group |

**Confirm**
- Which agent and which kind (prompt vs completion); a loop or retry storm (runs per agent vs tokens per run)?
- Cost analysis by resource: Container Apps always-on replicas, APIM calls, Log Analytics ingestion (check *Usage and estimated costs*).

**Mitigate**
- Lower `MAX_TOKENS_PER_REQUEST` / `DAILY_TOKEN_BUDGET` (app settings, new revision); fix the loop.
- Reduce `agentMinReplicas` to 0, lower log sampling, set the Log Analytics daily cap.
- Tear down idle environments (`infra/teardown.ps1`).

**Escalate** to the platform owner and the project lead.

## 13. Configuration error

| | |
|---|---|
| Alert | `alert-config-error` - any `CONFIG_ERROR` logged - **Sev 1** (error taxonomy: "alert critical") |
| Meaning | A service started without required configuration or could not read a secret. Drill 3 (wrong deployment name) may land here. |
| Workbook / query | Workbook 2 *Error taxonomy codes by operation*; [`14-error-codes-by-service.kql`](queries/14-error-codes-by-service.kql) |

**Confirm**
- Which variable / secret (message names the key, never the value).
- `az containerapp show -n <app> --query properties.template.containers[0].env` and the secret list; Key Vault reference errors appear in system logs.

**Mitigate**
- Fix the value (parameter in `infra/main.parameters.json` and redeploy, or `az containerapp update --set-env-vars KEY=value` for an urgent fix, then make it permanent in Bicep).
- Missing secret: re-run `infra/deploy.ps1` (seeds Key Vault) and restart the revision.

**Escalate** to the platform owner.

## 14. Approvals expiring

| | |
|---|---|
| Alert | `alert-approvals-expired` - more than 3 approvals expired in one hour for an agent (`APPROVAL_EXPIRED` sustained) - **Sev 3** |
| Meaning | Clinicians are not reviewing agent drafts in time (`APPROVAL_TIMEOUT_MIN`); patient-facing actions are delayed. |
| Workbook / query | Workbook 5 *Approvals by outcome*, *Approval wait*; [`09-approvals-waiting.kql`](queries/09-approvals-waiting.kql) |

**Confirm**
- Which agent / approver role; is the approval queue reachable (`GET /v1/approvals`) and are notifications to approvers being sent?

**Mitigate**
- Notify the on-duty approvers; re-queue expired items; fix notification delivery if broken.

**Escalate** to the clinical lead.
