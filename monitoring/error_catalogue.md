# Error Catalogue (PDF 7.9)

Every service returns errors in one format and records the same code on the active span and in the
structured log (`Properties.error_code` in AppTraces / AppExceptions):

```json
{ "error_code": "DB_CONFLICT", "message": "Slot already booked", "correlation_id": "c-8841" }
```

HTTP statuses, retry counts and timeouts below are the platform's recommended defaults; keep them in
step with the shared `common/` error and retry code if it differs.

Messages never contain personal data. APIM uses the same format for gateway-level errors
(`infra/apim/policies/global-policy.xml`: `AUTH_INVALID`, `VALIDATION_ERROR` for oversize bodies,
`DEP_UNAVAILABLE`, `GATEWAY_ERROR`).

| Code | HTTP | Example cause | Retry? | Alert? | Alert rule / dashboard | Runbook |
|---|---|---|---|---|---|---|
| `DEP_TIMEOUT` | 504 | Downstream service slow | Yes: backoff (3 tries, jitter), circuit breaker opens after 5 consecutive failures | If sustained | `alert-high-failure-rate`; workbook 2 *Outbound dependency failures*, *Circuit-breaker events* | [2](runbook.md#2-high-failure-rate) |
| `DEP_UNAVAILABLE` | 503 | Downstream service down / circuit open | Yes: backoff, circuit breaker | If sustained | `alert-high-failure-rate`, `alert-service-down-*` | [1](runbook.md#1-service-down) |
| `DB_ERROR` | 503 | Connection failure, pool exhausted | Connection: yes (backoff) | If sustained | `alert-high-failure-rate`, `alert-db-*`; workbook 2 DB panels | [8](runbook.md#8-database-pressure) |
| `DB_CONFLICT` | 409 | Concurrent booking of the same slot (unique constraint / version check) | No - return 409 | No (expected); watch rate on workbook 2 | workbook 2 *HTTP error codes by operation* | - |
| `EVENT_PUBLISH_FAILED` | - (outbox keeps the row) | Service Bus unavailable; relay cannot publish | Yes: relay retries unsent outbox rows | Yes | `alert-event-backlog-*`; workbook 4 *Outbox relay* | [5](runbook.md#5-event-backlog) |
| `EVENT_DEAD_LETTER` | - | Poison message; consumer failed 5 deliveries (maxDeliveryCount 5) | Yes, then dead-letter; replay after fix | Yes | `alert-deadletter-age`, `alert-deadletter-rate`; workbook 4 | [4](runbook.md#4-dead-letter-messages) |
| `AUTH_INVALID` | 401 | Missing, expired or forged token (APIM `validate-jwt` or service) | No | On spike (security) | `alert-suspicious-access-forbidden`; workbook 6 *Token errors*, *Failed logins* | [11](runbook.md#11-suspicious-access) |
| `AUTH_FORBIDDEN` | 403 | Role or patient scope lacks permission; logged as event `access.denied` | No | On spike (security) | `alert-suspicious-access-forbidden`; workbook 6 *403 by role and service* | [11](runbook.md#11-suspicious-access) |
| `VALIDATION_ERROR` | 400 / 422 / 413 | Invalid input; body > 1 MiB at APIM | No | No | workbook 2 *Error taxonomy codes* | - |
| `LLM_RATE_LIMIT` | 429 -> friendly fallback | Azure OpenAI 429 (`sh.llm.errors{code=429}`) | Yes: backoff honouring `Retry-After` | If sustained | `alert-llm-throttling`; workbook 5 *LLM errors* | [9](runbook.md#9-llm-throttling) |
| `LLM_TIMEOUT` | 504 -> friendly fallback | Model response too slow (`sh.llm.errors{code=timeout}`) | Yes: backoff | If sustained | `alert-llm-throttling` (rate), workbook 5 *Model latency* | [9](runbook.md#9-llm-throttling) |
| `GUARDRAIL_BLOCKED` | 200 with safe refusal / 422 for actions | Safety rule stopped an output or action (`sh.agent.guardrail_blocks{rule}`) | No | On spike | `alert-guardrail-spike`; workbook 5 *Guardrail blocks by rule* | [10](runbook.md#10-guardrail-spike) |
| `APPROVAL_EXPIRED` | 410 on decide | Human did not approve within `APPROVAL_TIMEOUT_MIN` (`sh.agent.approvals{outcome=expired}`) | Escalate (re-queue) | If sustained | `alert-approvals-expired`; workbook 5 *Approvals* | [14](runbook.md#14-approvals-expiring) |
| `CONFIG_ERROR` | 500 / start-up failure | Missing configuration or Key Vault secret | No | Yes (critical, Sev 1) | `alert-config-error`; workbook 2 | [13](runbook.md#13-configuration-error) |

## Retry and alert policy summary

- Retries only for idempotent calls (GET, PUT with the same body, POST with `Idempotency-Key`); timeouts on every outbound call (default 5 s service-to-service, 30 s model calls).
- Consumers are idempotent on `event_id`, so Service Bus redelivery and dead-letter replay are safe.
- "If sustained" = covered by a rate-based alert (failure rate, throttle rate, backlog age), not a single occurrence.
- "On spike" = count-based alert over a short window (forbidden accesses, guardrail ratio).

## Failed work that needs follow-up

Dead-lettered events, failed notifications and expired approvals are persisted in each service's
`failed_work` table with a re-drive endpoint (PDF Phase 15 step 4). The runbook sections above say when to re-drive.

## Cost controls (PDF 7.9)

| Control | Where |
|---|---|
| Azure budget with 80 % / 100 % (actual) and 100 % (forecast) alerts | `infra/modules/budget.bicep` (`budgetAmount`, `budgetStartDate`) |
| Per-request token limit | `MAX_TOKENS_PER_REQUEST` (Bicep parameter `maxTokensPerRequest`) |
| Daily token budget per agent | `DAILY_TOKEN_BUDGET` (`dailyTokenBudget`) + `alert-token-budget` |
| Cost tracking | Workbook 5 *Tokens and estimated cost per agent per day*; query 12 |
| Log Analytics ingestion | 30-day retention, optional daily cap (`dailyQuotaGb` in `observability.bicep`); review *Usage and estimated costs* weekly |
