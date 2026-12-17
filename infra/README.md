# Smart Hospital Platform - Azure Infrastructure

Bicep, deployment scripts and API Management configuration for PDF Phases 2, 10 and 16 (synthetic data only).

```
infra/
  main.bicep                 resource-group scope entry point (two passes, see below)
  main.parameters.json       non-secret parameters (USER-SUPPLIED: alertEmails)
  modules/                   observability, acr, identity, roles, keyvault, servicebus, postgres,
                             storage, openai, search, containerapps-env, containerapp, apim, budget
  apim/policies/global-policy.xml   APIM "All APIs" policy
  apim/api-routes.json       gateway route table (one APIM API per prefix)
  deploy.ps1 / deploy.sh     end-to-end deployment (az CLI)
  teardown.ps1               delete the resource group (optional purge of soft-deleted resources)
```

## Resources

| Resource | Name | Notes |
|---|---|---|
| Resource group | `rg-smarthospital-<env>` | default region `centralindia` |
| Container Registry | `acrsmarthosp<suffix>` | Basic, admin user disabled, pulled with managed identity |
| Log Analytics | `law-smarthospital` | 30-day retention |
| Application Insights | `appi-smarthospital` | workspace-based |
| Container Apps environment | `cae-smarthospital` | Consumption profile, console + system logs to Log Analytics |
| Service Bus | `sb-smarthosp<suffix>` | Standard; 7 topics, subscriptions named after consumers; maxDeliveryCount 5; dead-letter on expiration; duplicate detection (message_id = event_id) |
| PostgreSQL Flexible Server | `pg-smarthosp<suffix>` | Burstable B1ms, v16, one database per service: `identity patient doctor_staff appointment emr lab pharmacy billing bed_ward notification agents` |
| Key Vault | `kv-smarthosp<suffix>` | RBAC mode, soft delete 7 days |
| Managed identity | `id-smarthospital` | shared; `perServiceIdentities=true` creates `id-<app>` per app |
| API Management | `apim-smarthosp<suffix>` | Consumption; the only public entry point |
| Azure OpenAI | `aoai-smarthosp<suffix>` | deployments `chat` (gpt-4o-mini) and `embed` (text-embedding-3-small), parameters |
| AI Search | `srch-smarthosp<suffix>` | Basic, RBAC data plane; index `hospital-kb` is created by the app's indexing script |
| Storage | `st<suffix>` | containers `documents`, `reports`, `kb-sources`; shared-key access disabled |
| Budget | `budget-smarthospital` | monthly, 80 % / 100 % actual + 100 % forecast |
| Monitoring | action group, alert rules, availability tests, query pack, 6 workbooks | from `../monitoring/` |

`<suffix>` = first 6 characters of `uniqueString(resourceGroup().id)`, stable per resource group.

### Role assignments (per identity, least privilege)

AcrPull (ACR), Key Vault Secrets User (vault), Azure Service Bus Data Sender + Data Receiver (namespace),
Storage Blob Data Contributor (storage account), Cognitive Services OpenAI User (OpenAI) and Search Index Data
Reader (Search). With `perServiceIdentities=true` business services do not get the two AI roles.
APIM's system identity gets Key Vault Secrets User (for the `jwt-secret` named value).

### Container apps

| App | Image (`<acr>/<image>:<git sha>`) | Ingress | Replicas | Scale rules |
|---|---|---|---|---|
| identity-service, patient-service, bed-ward-service | identity, patient, bed-ward | internal | 1-3 | - |
| doctor-staff-service | doctor-staff | internal | 1-3 | Service Bus: appointment-events |
| appointment-service | appointment | internal | 1-5 | HTTP concurrency 50 |
| emr-service | emr | internal | 1-3 | Service Bus: patient, appointment, lab, pharmacy, bed events |
| lab-service, pharmacy-service | lab, pharmacy | internal | 1-3 | Service Bus: emr-events |
| billing-service | billing | internal | 1-3 | Service Bus: patient, emr, lab, pharmacy, bed events |
| notification-service | notification | internal | 1-3 | Service Bus: patient, appointment, lab, pharmacy, bed, billing events |
| agent-orchestrator | agents (`AGENT_ROLE=orchestrator`) | internal | 1-5 | HTTP 20 + Service Bus (`agents` subscription): appointment, emr, lab, pharmacy, bed events |
| mcp-tools | agents (`mcp`) | internal | 1-5 | HTTP 20 |
| agent-concierge, -triage, -clinical-docs, -lab-results, -pharmacy-safety, -billing-insurance, -operations | agents | internal | `agentMinReplicas` (0)-3 | HTTP 20 |
| gateway | gateway | **external** | 1-5 | HTTP 50 |

All apps listen on port 8000 with startup + liveness probes on `/health` and readiness on `/ready`, run in
single-revision mode (5 inactive revisions kept for rollback), and receive the environment variables listed in
the application conventions: `SERVICE_NAME` / `OTEL_SERVICE_NAME` (= app name), `LOG_LEVEL`, `EVENT_BUS=servicebus`,
`SERVICEBUS_NAMESPACE` (FQDN), `AZURE_CLIENT_ID`, `JWT_ISSUER`, `JWT_AUDIENCE`, all `*_URL` / `A2A_*_URL`
(`http://<app-name>`), `AOAI_ENDPOINT`, `CHAT_DEPLOYMENT`, `EMBED_DEPLOYMENT`, `SEARCH_ENDPOINT`,
`SEARCH_INDEX=hospital-kb`, `FOUNDRY_*`, `MAX_TOKENS_PER_REQUEST`, `DAILY_TOKEN_BUDGET`, `APPROVAL_TIMEOUT_MIN`,
plus `SUBSCRIPTION_NAME`, `TOPIC_NAMES`, `STORAGE_ACCOUNT_URL`, `ENVIRONMENT`. Secrets are Key Vault references
(`secretref`): `APPLICATIONINSIGHTS_CONNECTION_STRING`, `DATABASE_URL`, `JWT_SECRET`, `PATIENT_REF_HMAC_KEY`.

### Why the gateway container is external (design decision)

APIM **Consumption** has no VNet integration, so it cannot call Container Apps that have internal-only ingress.
Default `apimBackendMode=gateway`: APIM (JWT validation, rate limits, CORS, correlation id) forwards every route to
the `gateway` container app, which is the only app with external ingress and forwards by the same route table to the
internal services (`http://<app-name>`). All business services and agents stay internal.
Residual risk: the gateway's `*.azurecontainerapps.io` URL is reachable without APIM; the gateway must therefore also
validate the JWT (defence in depth, PDF 4.4). To close it fully use APIM Developer/Premium in a VNet (internal CAE),
or set `ipRestrictions` on the gateway once APIM has fixed outbound IPs.
`apimBackendMode=direct` routes APIM straight to each service's external FQDN (services get external ingress) and
skips the gateway container - simpler, but more public endpoints.

## Key Vault secrets

| Secret | Written by | Source |
|---|---|---|
| `appinsights-cs` | Bicep | App Insights connection string |
| `servicebus-listen-cs` | Bicep | listen-only SAS rule `keda-listen`, used only by the KEDA azure-servicebus scaler (apps use managed identity) |
| `jwt-secret` | deploy script | env `JWT_SECRET` |
| `jwt-secret-b64` | deploy script | base64(`JWT_SECRET`); APIM named value `jwt-secret` references it because `validate-jwt` needs base64 symmetric keys |
| `patient-ref-hmac-key` | deploy script | env `PATIENT_REF_HMAC_KEY` |
| `pg-admin-password` | deploy script | env `PG_ADMIN_PASSWORD` |
| `<db>-db-url` (e.g. `appointment-db-url`, `doctor-staff-db-url`, `agents-db-url`) | deploy script | `postgresql://pgadmin:<url-encoded password>@<server>:5432/<db>?sslmode=require` |

When an environment variable is not set, the script reuses the value already in Key Vault; on the very first
deployment it generates a random value that is stored only in Key Vault. Nothing secret is written to Git or to
the command line (secure parameters go through a temporary file that is deleted on exit).
If the app uses a specific SQLAlchemy driver URL (e.g. `postgresql+psycopg://`), convert the scheme in the shared
config loader or change the prefix in the scripts.

## Deploy

Prerequisites: Azure CLI 2.60+ with the Bicep CLI (`az bicep install`), `az login`, Owner or
Contributor + User Access Administrator on the subscription (role assignments), git, and quota for the chosen
OpenAI models in the region (change `aoaiLocation` / model parameters if `centralindia` lacks them).

```powershell
# PowerShell
$env:ALERT_EMAIL = "oncall@yourcompany.example"        # USER-SUPPLIED
$env:JWT_SECRET = "<at least 32 random bytes>"          # optional on first run (generated)
$env:PATIENT_REF_HMAC_KEY = "<random>"                  # optional on first run (generated)
$env:PG_ADMIN_PASSWORD = "<strong password>"            # optional on first run (generated)
./infra/deploy.ps1 -Env dev
```

```bash
# bash
export ALERT_EMAIL=oncall@yourcompany.example
bash infra/deploy.sh -e dev
```

What the script does:

1. `az group create rg-smarthospital-<env>`.
2. **Pass 1** `deployApps=false`: foundation + RBAC + action group + budget.
3. Grants the signed-in user *Key Vault Secrets Officer* on the vault and seeds the secrets above.
4. `az acr build` for every image (repo root as context, `-f <Dockerfile>`), tagged with `git rev-parse HEAD` and `latest`.
   Missing Dockerfiles are skipped with a warning.
5. **Pass 2** `deployApps=true imageTag=<sha>`: container apps (a new revision each), gateway, APIM (APIs, global policy,
   named values, App Insights logger), availability tests, alert rules, query pack and workbooks.
6. Prints the APIM gateway URL; then run `python scripts/smoke_test.py --base-url <url>`.

Fast path after code changes (no Bicep): `./infra/deploy.ps1 -SkipInfra [-Images appointment,agents]` builds
the images and runs `az containerapp update --image ...` for each affected app (new revision).

Optional environment variables: `ALERT_WEBHOOK_URL` (Teams/Slack), `SYNTHETIC_MONITOR_TOKEN` (slot-search
availability test, see `monitoring/availability/README.md`), `PG_CLIENT_IP` (your IP on the PostgreSQL firewall
for migrations and seeding).

Database migrations are not run by these scripts: run each service's migrations once (from a machine allowed by
`PG_CLIENT_IP`, or as a Container Apps job) before the smoke test.

## APIM

- `apim/api-routes.json` is loaded by `modules/apim.bicep`: one API per path prefix (`v1/patients`, `v1/slots`, ...)
  with operations `GET/POST/PUT/PATCH/DELETE` on `/` and `/*`, plus an anonymous `health` API.
- The global policy rewrites the backend URI to the original path, so `/v1/patients/123?x=1` reaches the backend
  as `/v1/patients/123?x=1` (paths forwarded unchanged).
- Policy: CORS (named value `cors-allowed-origin`), `x-correlation-id` accept-or-create and echo, 1 MiB request
  limit (413), `validate-jwt` HS256 with `{{jwt-secret}}` (issuer `smarthospital-identity`, audience `smarthospital`;
  skipped for `/health` and `/v1/auth/login`), `rate-limit-by-key` (300/min per token subject, 10/min per IP on login),
  JSON error bodies with `error_code` and `correlation_id`.
- Requests are logged to Application Insights with W3C trace context, so the gateway span starts the end-to-end trace.
- If your tenant's Consumption gateway rejects `rate-limit-by-key`, switch to the Developer tier or replace it with `rate-limit`.

## CI/CD

`.github/workflows/ci.yml` (PR / push): Python 3.11, `pip install -r requirements-dev.txt`, ruff (non-blocking),
`pytest -q`, Bicep build + workbook JSON parse, `docker build` of all 12 images and a Trivy scan (report HIGH/CRITICAL,
fail on fixable CRITICAL).

`.github/workflows/deploy.yml` (push to `main`): OIDC `azure/login` with repository **variables** `AZURE_CLIENT_ID`,
`AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (optional `AZURE_RESOURCE_GROUP`, `ACR_NAME`, `GATEWAY_URL`); detects
changed images (`common/` or `events/` rebuilds all), `az acr build` tagged `${{ github.sha }}`, records the current
image per app, `az containerapp update` (new revision, suffix `g<sha7>-<run>-<attempt>`), waits for healthy revisions,
runs `python scripts/smoke_test.py --base-url $GATEWAY_URL`, and on failure rolls every updated app back to its
previous image.

Federated credential setup (once):

```bash
APP_ID=$(az ad app create --display-name gh-smarthospital-deploy --query appId -o tsv)
az ad sp create --id $APP_ID
az ad app federated-credential create --id $APP_ID --parameters '{"name":"main","issuer":"https://token.actions.githubusercontent.com","subject":"repo:<org>/<repo>:environment:dev","audiences":["api://AzureADTokenExchange"]}'
az role assignment create --assignee $APP_ID --role Contributor --scope $(az group show -n rg-smarthospital-dev --query id -o tsv)
```

(The deploy job uses the GitHub environment `dev`, so the subject is `...:environment:dev`.)

## Teardown

```powershell
./infra/teardown.ps1 -Env dev            # asks you to type the resource group name
./infra/teardown.ps1 -Env dev -Purge     # also purges soft-deleted Key Vault, APIM and OpenAI (irreversible)
```

## Validation status

The Bicep files were written for API versions current in 2024-2025. The CI job `validate-infra` runs
`az bicep build`; run `az bicep build --file infra/main.bicep` locally before the first deployment.
