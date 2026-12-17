# Smart Hospital Platform — Azure deployment (Lipika)

Status as of 17 Dec 2026. Subscription "Azure subscription 1", resource group **Sample** (your only Owner scope).
Prices are Azure retail list prices for **East US 2** read from the Azure Retail Prices API on 17 Dec 2026 (USD, 730 h/month).

## 1. Audit

| Area | Status | Notes |
|---|---|---|
| Dockerfiles (13) | ✅ working (fixed) | slim base, non-root uid 10001, health checks, no secrets. **Fixed:** containers crashed as non-root (`PermissionError: '.data'`) — now `DATA_DIR=/app/.data` owned by the app user. Added graceful shutdown (20 s drain), fast start-interval health checks. |
| `.dockerignore` | ✅ fixed | now also excludes `.env*`, `.github`, caches, logs |
| `docker-compose.yml` | ✅ fixed + tested | health-gated start order, named network, persistent `pgdata` volume, required secrets (`:?`), only port 8100 published |
| `.env.example` | ✅ updated | GPT-5 Nano / Foundry / Search / telemetry variables |
| GPT-5 Nano support | ✅ fixed | `agents/core/llm.py` sends `max_completion_tokens` + `reasoning_effort`, no `temperature`, for gpt-5/o-series |
| Bicep | ✅ new `infra/lipika-main.bicep` | reuses your portal resources, creates only what is missing; what-if validated |
| Deploy automation | ✅ new `infra/lipika-deploy.ps1` | what-if → confirm → deploy → build/push → deploy apps → smoke test |
| CI (`ci.yml`) | ✅ already present, updated | lint, pytest, Bicep build, Docker build + **Trivy** scan of all 13 images |
| CD (`deploy.yml`) | ✅ updated | GitHub OIDC, rebuilds **only changed images**, tag = commit SHA, new revision, smoke test, automatic rollback |
| Monitoring | ✅ | App Insights via azure-monitor-opentelemetry (traces, dependencies, exceptions, correlation IDs), container + Postgres logs/metrics to Log Analytics, 19 metric alerts (new `modules/lipika-alerts.bicep`) |
| ACR | ⚠️ partial | `lipikasmarthospital` exists (**Standard**, $20/mo); `v1` images were built **before** the crash fix and 3 are missing — rebuild with the script |
| Container Apps environment | ✅ | `Lipika-SmartHospital` (East US 2, Consumption) — reused by Bicep |
| Container apps | ❌ missing | `lipika-smarthospital` is in **Failed** state (portal AcrPull "RoleAssignmentExists") — delete it, the script creates the 15 apps |
| PostgreSQL | ❌ missing | created by the script |
| Service Bus | ❌ not possible | provider not registered; needs subscription admin. Using the in-repo HTTP event broker instead ($0 extra) |
| AI Search | ➖ optional | not created; agents fall back to the built-in retriever. Free tier only if you want it |
| Foundry | ✅ | `lipika-smarthospital` (East US): `gpt-5-nano` (GlobalStandard, **5K TPM — raise to 50K**), `text-embedding-ada-002` (1536 dims = index size, works) |
| Key Vault / App Insights / Log Analytics / identity | ✅ | all named `lipika-smarthospital` |
| `Lipika-VM` | ⚠️ cost | D2als_v7 running ($58.69/mo + Premium SSD). Not needed by this architecture |

## 2. Resource inventory and monthly cost

| Resource | Name | SKU | $/month | Bills when idle? |
|---|---|---|---|---|
| Container Apps environment | Lipika-SmartHospital | Consumption only | 0 | no |
| Gateway + event broker (min 1) | lipika-ca-gateway, lipika-ca-event-broker | 0.25 vCPU / 0.5 GiB | ≈ 11.80 idle (vCPU idle $0.000003/s, memory $0.000003/GiB·s) | yes |
| 13 other apps (min 0) | lipika-ca-* | 0.25 vCPU / 0.5 GiB | 0 idle; ≈ $0.026/h each while running | no |
| PostgreSQL Flexible | lipika-pg-smarthospital | Burstable **B1ms**, 32 GiB, no HA | 12.41 + 3.68 = **16.09** | yes (stop server to pause compute) |
| Container Registry | lipikasmarthospital | Standard → **switch to Basic** | 20.00 → **5.00** | yes |
| Foundry models | gpt-5-nano / ada-002 | GlobalStandard | < 1 (nano $0.05 in / $0.40 out per 1M; ada $0.10 per 1M) | no |
| Log Analytics + App Insights | lipika-smarthospital | Pay-as-you-go | ≈ 0–3 (≈ $2.30/GB; set a 0.2 GB daily cap) | small |
| Key Vault | lipika-smarthospital | Standard | < 0.10 | no |
| Storage | lipikasmarthospital | Standard GRS → **LRS** | < 0.10 | no |
| Alerts | lipika-alert-* | 19 metric alerts | 1.90 | yes |
| **Total** (with Basic ACR) | | | **≈ $35–45** | idle floor ≈ $35 |

Alternatives considered: Service Bus Standard $9.81 (blocked anyway); AI Search Basic $73.73 (skipped); APIM (unnecessary — the gateway app has HTTPS); a VM (D2als_v7 $58.69, B2ats_v2 $6.86) or AKS (not needed — Container Apps runs everything, scales to zero).

## 3. What you run (PowerShell)

```powershell
cd "C:\Users\Administrator\Desktop\New folder\EY-AI-Training\MilestoneAssesment3"
.\infra\lipika-deploy.ps1 -WhatIfOnly                                   # preview, changes nothing
.\infra\lipika-deploy.ps1 -InitSecrets -AlertEmail <your e-mail>        # first real deployment
python scripts/smoke_test.py --base-url https://<gateway fqdn printed by the script>
```
Later: `.\infra\lipika-deploy.ps1` (new images + config), `-SkipImages` (config only), `-MinReplicas 1` before a live demo.
Rollback: `az containerapp revision list -g Sample -n lipika-ca-<app> -o table` then
`az containerapp ingress traffic set -g Sample -n lipika-ca-<app> --revision-weight <previous-revision>=100` (or re-run the script with the previous `-Tag`).

## 4. Portal actions only you can do

1. Delete the failed app `lipika-smarthospital` (Container Apps → lipika-smarthospital → Delete).
2. ACR `lipikasmarthospital` → Settings → **Pricing tier: Basic** (saves $15/month).
3. Storage `lipikasmarthospital` → Redundancy → **LRS**.
4. Foundry → Deployments → `gpt-5-nano` → Edit → **50K TPM** (no extra cost; avoids 429s).
5. Log Analytics `lipika-smarthospital` → Usage and estimated costs → Daily cap **0.2 GB**.
6. Stop `Lipika-VM` when not needed (Stop = deallocate; the disk still bills).
7. GitHub CD: create an App registration with a federated credential for your repo (`repo:<owner>/<repo>:environment:dev`), give it **AcrPush** on the ACR and **Contributor** on `Sample`, then set repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (no secrets needed).

## 5. Test report

| Check | Where | Result |
|---|---|---|
| Docker Desktop, compose config | local | ✅ engine 29.8, `docker compose config` valid |
| Build all 13 images | local | ✅ |
| Container health | local | ✅ 16/16 healthy (+ otel collector, no probe) |
| Startup order | local | ✅ gateway ready ~4 s after `up` with cached images |
| Smoke test (auth, RBAC 401/403, slot search, orchestrator RAG answer with citation) | local, via gateway | ✅ 5/5 |
| UI served | local | ✅ HTTP 200 |
| Database persistence | local | ✅ data in PostgreSQL volume survives `docker compose restart` |
| Unit tests | local | ✅ 18 passed |
| Bicep compile + **what-if** | Azure (read-only) | ✅ 15 apps, Postgres + 11 DBs, 3 roles, 12 secrets to create; reuses environment; 154 existing resources untouched |
| Deployment, ACR pull, managed identity, probes, logs in Azure | Azure | ⏳ not run yet — needs `lipika-deploy.ps1` (your action) |

## 6. Remaining blockers
- Service Bus cannot be enabled without a subscription administrator (provider registration). The HTTP broker is used instead; it is a single replica, so events are not durable across a broker restart.
- `lipika-smarthospital` (failed app) must be deleted by you.
- The `v1` images in ACR predate the crash fix — the script pushes a new tag; do not deploy `v1`.
