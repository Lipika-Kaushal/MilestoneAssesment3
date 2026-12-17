# Azure deployment status — 17 Dec 2026

Subscription "Azure subscription 1", resource group **Sample** (westus2). Read with Azure CLI; no secrets shown.

## Container Apps — environment `lipika` (East US 2, Consumption)

Gateway: `https://lipika-smarthospital3.agreeablecliff-5d4862a3.eastus2.azurecontainerapps.io`

| App | Role | Image | Ingress | CPU/Mem | Min/Max | Probes | Identity | State |
|---|---|---|---|---|---|---|---|---|
| lipika-smarthospital3 | gateway + UI | gateway:v3 | **external** :8000 | 0.25/0.5Gi | 1/2 | S/L/R | — | Running, 1 replica |
| lipika-smarthospital4 | identity | identity:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital5 | patient | patient:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital6 | doctor-staff | doctor-staff:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital7 | appointment | appointment:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running, revision Healthy |
| lipika-smarthospital8 | emr | emr:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital9 | lab | lab:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital10 | pharmacy | pharmacy:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital11 | billing | billing:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital12 | bed-ward | bed-ward:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital13 | notification | notification:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital14 | event broker (HTTP) | event-broker:v3 | internal | 0.25/0.5Gi | 1/1 | S/L/R | — | Running |
| lipika-smarthospital15 | MCP tools | agents:v4 | internal | 0.25/0.5Gi | 0/2 | S/L/R | System, OpenAI User | Running |
| lipika-smarthospital2 | 7 agents (A2A) | agents:v4 | internal | 0.5/1Gi | 1/1 | S/L/R | System, OpenAI User | Running |
| lipika-smarthospital16 | orchestrator | agents:v4 | internal | 0.25/0.5Gi | 1/1 | S/L/R | System, OpenAI User | Running |
| lipika-smarthospital | (not ours / unused) | agents:v3 | — | — | 1 | — | — | Running; not referenced by any app |

S/L/R = Startup and Liveness `/health`, Readiness `/ready`. **Healthy: 15/15 platform apps.** ACR pull: environment system identity with AcrPull. Scale rules: none defined (min/max only). Env var names per service app: APP_ENV, EVENT_BUS, LOG_LEVEL, SERVICE_NAME, 13 service URLs, 7 A2A URLs, JWT_SECRET, PATIENT_REF_HMAC_KEY, SEED_USER_PASSWORD, APPLICATIONINSIGHTS_CONNECTION_STRING (the last four as Container Apps **secrets**, not Key Vault references). No `DATABASE_URL` → each service uses SQLite inside its container.

## Other resources

| Resource | Created | Configured | Connected to app | Tested |
|---|---|---|---|---|
| ACR `lipikasmarthospital` (Standard) | Yes | Yes, 13 repos, tags v1–v4 | Yes (AcrPull via env identity) | Yes, images pulled |
| App Insights `lipika-smarthospital` (workspace `…-Sample-WUS2`) | Yes | Yes | Yes (v3 fix) | Yes — requests, dependencies, traces, metrics from 15 roles (KQL) |
| Log Analytics `lipika-smarthospital` | Yes | Diagnostic setting `lipika-env-logs` (console + system logs) | Yes | — |
| Foundry `lipika-smarthospital` (eastus): gpt-5-nano cap 5, ada-002 | Yes | Yes | Yes (managed identity, role granted today) | Yes — call returned 200 |
| PostgreSQL `lipika` (canadacentral) GP → **D2ads_v5, HA off (≈$145/mo + storage)**; Burstable impossible (Premium SSD v2 storage) | Yes, 11 DBs | No firewall rule | **No** | No |
| Key Vault `lipika-smarthospital` | Yes | Secrets unknown (no data access) | **No** | BLOCKED |
| User-assigned identity `lipika-smarthospital` | Yes | **No roles** | Not attached | — |
| Storage `lipikasmarthospital` (GRS) | Yes | — | Not used | — |
| Workbooks `Lipika Smart Hospital 1–6` | Yes | Yes | Live workspace | Opened via API; screenshots pending |
| Query pack `lipika-qp-smarthospital` (18 queries) | Yes | Yes | — | Yes |
| Action group `lipika-ag-smarthospital` + 20 metric alerts (restarts ×15, failed requests, exceptions, slow requests, Postgres CPU>85, service down) + 8 log alerts (failure rate, booking latency, dead-letter, critical lab late, LLM 429, guardrail spike, suspicious access, token budget) | Yes | No email receiver yet | Yes | Not fired yet |
| Budget | BLOCKED (no permission to read/create) | | | |
| Service Bus | **No** — provider NotRegistered | | | |
| API Management | **No** — provider NotRegistered | | | |
| AI Search | **No** — Free quota used by another user; Basic ≈$74/mo | | | |
| Foundry Agent Service agent | **No** | | | |
| Lipika-VM (D2als_v7) | Yes, running | Not used by project | — | — |
