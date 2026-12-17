# Post-incident review (blameless): Drill 2, appointment database frozen

| | |
|---|---|
| Incident | Booking and slot search failing because the database stopped responding |
| Drill id | DRILL-2 (section 7.11, fault 2) |
| Date | 17 Dec 2026, local Docker Compose |
| Severity | Sev 2 (booking path degraded, no data loss) |
| Author | Lipika Kaushal |

## Timeline (UTC)
| Time | Event |
|---|---|
| 15:47:21 | Fault injected: `docker compose pause postgres` (all service databases stop responding) |
| 15:47–15:50 | Slot searches time out at the services; the gateway circuit breaker opens and returns fast 503s |
| 15:50:04 | **HighFailureRate** alert fires (5xx above 5 % for 2 minutes): detection 163 s |
| 15:50:04 | Runbook "Service down or high failure rate": Grafana dashboard 1 shows failures on gateway and appointment-service at the same time; dashboard 2 shows every route slow, not one endpoint, which points to a shared dependency; health probes still green (the processes are alive) |
| 15:50:05 | Mitigation: database restored (`docker compose unpause postgres`) |
| 15:52:06 | Slot search answers HTTP 200 again: recovery 121 s (circuit breaker half-open, then closed; `pool_pre_ping` replaced dead connections) |

## Root cause
The shared PostgreSQL container stopped answering. Services had no faster signal than request time-outs, so the
first alert came from the failure rate, 2 minutes and 43 seconds after the fault.

## What monitoring caught and missed
- **Caught:** HighFailureRate (Sev 2) within the 5-minute detect target; the dashboards located the shared dependency.
- **Missed:** no alert named the database. `/health` stays green because it is a liveness check, and the
  DatabasePressure rule (p95 above 2 s for 5 minutes) did not fire before recovery.
- **Recovery** took 2 minutes because of the circuit breaker's open interval and connection time-outs.

## Improvements
1. Add a readiness probe on `/ready` (checks the database) to the blackbox exporter, plus a `DatabaseUnavailable` rule.
2. Shorten the `DatabasePressure` window to 2 minutes for the booking path.
3. On Azure, enable PostgreSQL metrics alerts (CPU and connections, already in `infra/modules/lipika-alerts.bicep`).
4. Add this drill to the runbook as a worked example.
