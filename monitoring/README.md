# Smart Hospital Platform - Monitoring Pack

Implements PDF section 7 (Monitoring and Observability) and Phases 11, 15 and 16 for the services and agents
deployed by `infra/`. Synthetic data only.

```
monitoring/
  workbooks/        6 Azure Workbook templates (Notebook/1.0) + workbooks.bicep
  queries/          18 KQL queries (6 reference queries of 7.10 + 12 own) + querypack.bicep
  alerts/           alerts.bicep (every 7.7 alert) + action-group.bicep
  availability/     standard web tests: gateway /health and synthetic slot search
  runbook.md        one section per alert: meaning, confirm, mitigate, escalate, links
  error_catalogue.md  error taxonomy (7.9) and cost controls
  slo.md            SLOs (7.8) with a KQL SLI query each
  incident-drill-report.md  template for the 5 drills of 7.11
  post-incident-review.md   blameless PIR template
```

## Telemetry contract (what the queries expect)

| Source | Table | Fields used |
|---|---|---|
| OpenTelemetry (azure-monitor-opentelemetry), cloud role = `SERVICE_NAME` | `AppRequests`, `AppDependencies`, `AppExceptions` | `AppRoleName`, `Name` (`POST /v1/appointments`), `DurationMs`, `Success`, `ResultCode`, `Target`; custom spans `agent.run`, `llm.call`, `rag.retrieve` (`Properties.hits`), `approval.wait` |
| Structured JSON logs (7.4) | `AppTraces` | `Properties.event` (`access.denied`, `auth.login_failed`, `lab.critical_acknowledged` + `ack_ms`, `approval.decided` + `wait_ms`, `saga.admission.*`), `correlation_id`, `patient_ref`, `user_role`, `operation`, `duration_ms`, `status`, `error_code`, `audit` (`"true"`/`"false"`) |
| Custom metrics (7.3) | `AppMetrics` | `Name` = `sh.*`, `Sum`, `ItemCount`, `Max`, `Properties.<dimension>` |
| Availability tests | `AppAvailabilityResults` | `Name`, `Location`, `Success` |
| Container Apps environment | `ContainerAppSystemLogs_CL`, `ContainerAppConsoleLogs_CL` | `ContainerAppName_s`, `RevisionName_s`, `Reason_s`, `Log_s` |
| Diagnostic settings (Service Bus, PostgreSQL, OpenAI, Key Vault, Container Apps) | `AzureMetrics`, `AzureDiagnostics` | `ResourceProvider`, `MetricName`, `Maximum`, `Total`, `Average` |

Table and column names are those of a **workspace-based** Application Insights resource; queries run in
the Log Analytics workspace `law-smarthospital`. If a panel is empty, check the name in the Logs blade first
(PDF 7.10 note).

## Deploy

Everything here is deployed by `infra/deploy.ps1` / `deploy.sh` in pass 2 (`deployApps=true`):
`alerts.bicep`, `action-group.bicep` (pass 1), `webtests.bicep`, `querypack.bicep`, `workbooks.bicep`.

Standalone (resources already exist in `rg-smarthospital-dev`):

```bash
RG=rg-smarthospital-dev
LAW_ID=$(az monitor log-analytics workspace show -g $RG -n law-smarthospital --query id -o tsv)
APPI_ID=$(az monitor app-insights component show -g $RG -a appi-smarthospital --query id -o tsv)

# action group (USER-SUPPLIED e-mail)
az deployment group create -g $RG -f monitoring/alerts/action-group.bicep -p alertEmails='["oncall@example.com"]'
AG_ID=$(az monitor action-group show -g $RG -n ag-smarthospital --query id -o tsv)

# workbooks and query pack
az deployment group create -g $RG -f monitoring/workbooks/workbooks.bicep -p location=centralindia workspaceId=$LAW_ID
az deployment group create -g $RG -f monitoring/queries/querypack.bicep -p location=centralindia

# alerts (needs the web test ids, Service Bus and PostgreSQL names, and the container app names)
az deployment group create -g $RG -f monitoring/alerts/alerts.bicep -p @alerts.parameters.json
```

Example `alerts.parameters.json` values: `workspaceId=$LAW_ID`, `appInsightsId=$APPI_ID`, `actionGroupId=$AG_ID`,
`serviceBusName=sb-smarthosp<suffix>`, `postgresName=pg-smarthosp<suffix>`,
`containerAppNames` = all 20 apps, `alwaysOnAppNames` = apps with min replicas >= 1,
`webTestIds` = output of `webtests.bicep`.

## Import a workbook manually

1. Azure portal > Monitor > Workbooks > **+ New** > **Advanced Editor** (`</>`).
2. Template type **Gallery Template**; paste the content of `workbooks/0X-*.json`; **Apply**; **Save** to `rg-smarthospital-dev`.
3. Parameters: *Workspace* auto-selects `law-smarthospital`; *Time range*; *Service* (cloud roles, multi-select, default All).
   Workbook 1 adds *Container apps*, workbook 4 *Service Bus namespace*, workbook 5 token prices.

| Workbook | Audience | Panels (PDF 7.6) |
|---|---|---|
| 01 Platform and Service Health | SRE, on-call | SLO tiles; replicas and restarts (metrics + AzureMetrics); CPU, memory; system events; RED table; rate, failure rate, p95 per service; availability tests; deployment revision; link to application map |
| 02 API and Dependency Performance | Engineers | Top slow operations; HTTP and taxonomy error codes by operation; DB query duration; PostgreSQL connections/CPU; Redis hit rate; dependency failures; circuit-breaker events; exceptions |
| 03 Clinical Operations | Administrator, managers | Bookings by channel; no-show rate; OPD wait by department; lab turnaround; critical alerts by status and ack time; bed occupancy by ward; stock alerts; prescriptions and invoices |
| 04 Messaging and Workflow | Engineers, SRE | SLO tiles; active and dead-letter messages per topic; dead letters per subscription and event type; publish vs consume; event latency / age proxy; outbox; admission saga progress |
| 05 Agents and LLM | Tech lead, AI engineers | SLO tile; runs by agent and status; duration p50/p95; guardrail blocks by rule; approvals and wait; tokens and estimated cost per agent per day; model latency; LLM errors and 429 rate; RAG latency and empty-result rate |
| 06 Security and Audit | Security, compliance | Failed logins; auth failures by reason; 401s; 403 by role and service; restricted-record access by role; after-hours access; unusual access volume; audit-event volume |

Restrict workbook 6 to security / compliance roles (share it into a resource group they own, or use
Azure RBAC on the workbook resource). SRE and engineers get **Monitoring Reader** (PDF 7.12).

## Alerts (PDF 7.7)

| Alert (7.7) | Rule(s) | Type | Sev |
|---|---|---|---|
| Service down | `alert-service-down-availability-*`, `alert-service-down-replicas-<app>` | availability, metric | 1 |
| High failure rate | `alert-high-failure-rate` | scheduled query | 2 |
| Booking latency | `alert-booking-latency` | scheduled query | 3 |
| Dead-letter messages | `alert-deadletter-age`, `alert-deadletter-rate` | metric, scheduled query | 2 |
| Event backlog | `alert-event-backlog-depth`, `alert-event-backlog-age` | metric, scheduled query | 2 |
| Critical lab alert late | `alert-critical-lab-late` | scheduled query | 1 |
| Container instability | `alert-restarts-<app>` | metric | 2 |
| Database pressure | `alert-db-cpu`, `alert-db-connections` | metric | 3 |
| LLM throttling | `alert-llm-throttling` | scheduled query | 3 |
| Guardrail spike | `alert-guardrail-spike` | scheduled query | 3 |
| Suspicious access | `alert-suspicious-access-forbidden`, `alert-suspicious-access-after-hours` | scheduled query | 2 |
| Token or cost budget | `alert-token-budget` + budget `budget-smarthospital` (80 / 100 %) | scheduled query, budget | 3 |
| (error taxonomy) CONFIG_ERROR | `alert-config-error` | scheduled query | 1 |
| (error taxonomy) APPROVAL_EXPIRED sustained | `alert-approvals-expired` | scheduled query | 3 |

All rules use the action group `ag-smarthospital` (e-mail + optional webhook) and carry a `runbook` link.
Set `runbookBaseUrl` (e.g. `https://github.com/<org>/<repo>/blob/main/monitoring/runbook.md`) so the link is clickable.

Known approximations:
- Service Bus has no "oldest message age" metric: the age alert uses `sh.events.latency_ms` (publish to consume) for lab
  and prescription events, plus an active-message depth alert on `lab-events` / `emr-events`.
- "Dead-letter older than 15 minutes" = `DeadletteredMessages` minimum over 15 minutes > 0 (never empty for 15 minutes).
- Container App metric alerts are one rule per app (multi-resource metric alerts are not used).
- The guardrail baseline is the previous 24 h (log alert windows are limited to 2 days); query 15 shows the 7-day baseline.
