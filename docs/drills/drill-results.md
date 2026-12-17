# Incident drill results (local Docker Compose, 17 Dec 2026)

Run with `python scripts/run_drills.py [n ...]`. Prometheus evaluates every 15 s; `for:` windows are 1–2 minutes
(shorter than Azure so drills finish quickly). Detection = fault injected → alert firing for that service.

| # | Start (UTC) | Fault | Alert | Time to detect | Time to recover | Outcome |
|---|---|---|---|---|---|---|
| 1 | 16:06:08 | Stop lab-service | ServiceDown (lab-service probe) | 86 s | 17 s | Service started; probe green again |
| 2 | 15:47:21 | Freeze the database (`docker pause postgres`) | HighFailureRate | 163 s | 121 s | Unpaused; circuit breaker closed and pool recovered. Review: `post-incident-review-drill-2.md` |
| 3 | 15:52:28 | Wrong Azure OpenAI deployment name for the agents | LlmThrottling (model errors) | 124 s | 14 s | Chat kept answering from the rule-based fallback (HTTP 200); setting restored |
| 4 | 15:56:25 | 20 forged tokens + 5 cross-patient reads | SuspiciousAccess | 36 s | n/a | No data returned (20 × 401, 5 × 403) |
| 5 | 16:08:19 | Publish 2 malformed LabResultReady events | DeadLetterMessages | 25 s | n/a | emr-service dead-lettered both (`event.dead_lettered` logs); other messages unaffected |

All five alerts fired within the 5-minute time-to-detect SLO.

Corrections from the first run (15:46–15:58):
- Drill 1 first showed 0 s because the script matched any ServiceDown alert. It now matches the drilled service and refuses to start while that alert is already firing.
- Drill 5 first did not fire: `increase()` ignores a counter series the first time it appears. The rule now compares with `offset 10m` and also catches a new series.
