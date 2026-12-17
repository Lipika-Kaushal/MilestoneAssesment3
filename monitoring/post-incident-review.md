# Post-Incident Review (blameless)

Template for one drill scenario (PDF Phase 16 step 6). Synthetic data only; refer to patients by `patient_ref`, never by name.

| | |
|---|---|
| Incident title | _e.g. Lab orders not processed (Drill 1: lab-service stopped)_ |
| Drill / incident id | _DRILL-1_ |
| Date | _yyyy-mm-dd_ |
| Severity | _Sev 1 / 2 / 3_ |
| Author | _name_ |
| Reviewers | _names_ |
| Status | _Draft / Reviewed / Actions closed_ |

## 1. Summary

_Two or three sentences: what happened, who was affected (which personas and flows), how long, how it was fixed._

## 2. Impact

| Measure | Value |
|---|---|
| Start (fault injected / first bad event) | |
| Detected (first alert) | |
| Mitigated | |
| Resolved | |
| Time to detect / diagnose / recover (min) | / / |
| Requests failed (count, % of total) | |
| Events delayed / dead-lettered / lost | / / |
| SLOs affected and error budget consumed | _e.g. Lab results < 60 s: 12 % of 7-day budget_ |
| Clinical impact (synthetic) | _e.g. 3 lab results delayed > 10 min, 0 critical values_ |

## 3. Timeline (UTC and IST)

| Time (UTC) | Time (IST) | Event | Source (alert, dashboard, person) |
|---|---|---|---|
| | | Fault injected | Drill lead |
| | | Alert `...` fired | Azure Monitor |
| | | On-call acknowledged | |
| | | Cause identified | Workbook 4 / trace `c-...` |
| | | Mitigation applied | |
| | | Alert resolved, backlog drained | |

## 4. Root cause

_What failed and why (technical cause), and the contributing factors (process, configuration, missing test).
Use "5 whys" if useful._

## 5. Detection and diagnosis - what monitoring caught or missed

| Signal | Worked? | Notes |
|---|---|---|
| Alert rule(s) fired within 5 minutes | | |
| Dashboard showed the problem clearly (which panel) | | |
| Trace followed the flow across the queue (traceparent in envelope) | | |
| Logs had correlation_id and error_code | | |
| Runbook steps were correct and sufficient | | |
| Anything noisy or misleading | | |

## 6. Resolution and recovery

_Steps taken (commands, revisions, replays) and how recovery was verified (no lost events, SLI back to target)._

## 7. What went well / what went badly / where we got lucky

- Went well:
- Went badly:
- Lucky:

## 8. Action items

| # | Action | Type (prevent / detect / mitigate / process) | Owner | Due | Ticket |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |

## 9. Evidence

- Alert screenshot: `screenshots/pir-alert.png`
- Dashboard screenshot (before / during / after): `screenshots/pir-dashboard.png`
- Trace screenshot: `screenshots/pir-trace.png`
- Queries used: links to `monitoring/queries/*.kql`
