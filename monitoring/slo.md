# Service Level Objectives (PDF 7.8)

SLIs are computed from workspace-based Application Insights tables in `law-smarthospital`.
SLO tiles: workbook 1 (gateway availability, booking latency, booking success), workbook 4 (lab results,
critical alerts, events without dead-lettering) and workbook 5 (agent requests).

Error budget = (1 - target) x window. Example: gateway availability 99.5 % over 30 days = 3 h 36 min of failed checks.

| # | SLI | SLO target | Window | Error budget | Alert that protects it | Tile |
|---|---|---|---|---|---|---|
| 1 | Gateway availability (successful health checks) | 99.5 % | 30 days | 216 min | `alert-service-down-availability-*` | Workbook 1 |
| 2 | Booking API requests faster than 800 ms | 95 % | 30 days | 5 % of bookings | `alert-booking-latency` | Workbook 1 |
| 3 | Booking requests succeeding (non-5xx) | 99 % | 30 days | 1 % of bookings | `alert-high-failure-rate` | Workbook 1 |
| 4 | Lab results delivered to EMR within 60 s of entry | 95 % | 7 days | 5 % of results | `alert-event-backlog-*` | Workbook 4 |
| 5 | Critical lab alerts delivered to a doctor within 1 minute | 99 % | 7 days | 1 % of alerts | `alert-critical-lab-late`, `alert-event-backlog-age` | Workbook 4 |
| 6 | Events processed without dead-lettering | 99.9 % | 7 days | 0.1 % of events | `alert-deadletter-*` | Workbook 4 |
| 7 | Agent requests completed without system error | 97 % | 7 days | 3 % of runs | `alert-high-failure-rate` (orchestrator), `alert-llm-throttling` | Workbook 5 |
| 8 | Time to detect a simulated incident (drill) | <= 5 minutes | Per drill | - | All drill alerts | `incident-drill-report.md` |

## SLI queries

### 1. Gateway availability (30 days, target 99.5 %)

```kusto
AppAvailabilityResults
| where TimeGenerated > ago(30d)
| where Name == "Gateway /health"
| summarize checks = count(), ok = countif(Success == true)
| extend sli_pct = round(100.0 * ok / checks, 3), slo_pct = 99.5
| extend budget_used_pct = round(100.0 * (checks - ok) / (checks * (100 - slo_pct) / 100.0), 1)
```

### 2. Booking requests faster than 800 ms (30 days, target 95 %)

```kusto
AppRequests
| where TimeGenerated > ago(30d)
| where AppRoleName == "appointment-service" and Name in ("POST /v1/appointments", "POST /v1/appointments/")
| summarize total = count(), fast = countif(DurationMs < 800)
| extend sli_pct = round(100.0 * fast / total, 3), slo_pct = 95.0
```

### 3. Booking requests succeeding, non-5xx (30 days, target 99 %)

```kusto
AppRequests
| where TimeGenerated > ago(30d)
| where AppRoleName == "appointment-service" and Name in ("POST /v1/appointments", "POST /v1/appointments/")
| summarize total = count(), good = countif(toint(ResultCode) < 500)
| extend sli_pct = round(100.0 * good / total, 3), slo_pct = 99.0
```

### 4. Lab results delivered to EMR within 60 s (7 days, target 95 %)

From the `sh.events.latency_ms` histogram (publish to consume, dimension `event_type`). AppMetrics keeps
Sum / ItemCount / Max per export interval, so the query is conservative: an interval counts as good only if
its maximum is within 60 s.

```kusto
AppMetrics
| where TimeGenerated > ago(7d)
| where Name == "sh.events.latency_ms" and tostring(Properties.event_type) == "LabResultReady"
| summarize total = sum(ItemCount), within = sumif(ItemCount, Max <= 60000)
| extend sli_pct = round(100.0 * within / total, 3), slo_pct = 95.0
```

### 5. Critical lab alerts delivered to a doctor within 1 minute (7 days, target 99 %)

```kusto
AppMetrics
| where TimeGenerated > ago(7d)
| where Name == "sh.events.latency_ms" and tostring(Properties.event_type) == "CriticalLabValueDetected"
| summarize total = sum(ItemCount), within = sumif(ItemCount, Max <= 60000)
| extend sli_pct = round(100.0 * within / total, 3), slo_pct = 99.0
```

Cross-check that every detected critical value produced a `sent` alert:

```kusto
AppMetrics
| where TimeGenerated > ago(7d)
| where Name == "sh.lab.critical_alerts"
| summarize alerts = sum(Sum) by status = tostring(Properties.status)
```

### 6. Events processed without dead-lettering (7 days, target 99.9 %)

```kusto
AppMetrics
| where TimeGenerated > ago(7d)
| where Name in ("sh.events.consumed", "sh.events.dead_lettered")
| summarize consumed = sumif(Sum, Name == "sh.events.consumed"), dead = sumif(Sum, Name == "sh.events.dead_lettered")
| extend sli_pct = round(100.0 * (1 - dead / (consumed + dead)), 4), slo_pct = 99.9
```

### 7. Agent requests completed without system error (7 days, target 97 %)

Guardrail blocks (`status = blocked`) are a correct outcome, not a system error.

```kusto
AppMetrics
| where TimeGenerated > ago(7d)
| where Name == "sh.agent.runs"
| summarize total = sum(Sum), failed = sumif(Sum, tostring(Properties.status) == "failed")
| extend sli_pct = round(100.0 * (total - failed) / total, 3), slo_pct = 97.0
```

### 8. Time to detect a simulated incident (per drill, target <= 5 minutes)

Record the fault-injection time in the drill report, then:

```kusto
// Alert firing times (Azure Resource Graph, run in Resource Graph Explorer)
alertsmanagementresources
| where type =~ "microsoft.alertsmanagement/alerts"
| where properties.essentials.startDateTime > ago(1d)
| project fired = todatetime(properties.essentials.startDateTime), rule = tostring(properties.essentials.alertRule), severity = tostring(properties.essentials.severity), state = tostring(properties.essentials.monitorCondition)
| order by fired asc
```

Time to detect = first `fired` for the drill's expected alert minus the injection time.

## Burn-rate guidance

- Fast burn: more than 2 % of a 30-day budget in 1 hour -> already covered by the Sev 1/Sev 2 alerts above.
- Slow burn: review SLO tiles in the weekly operations review; open a reliability task when more than 50 % of a budget is consumed before mid-window.
