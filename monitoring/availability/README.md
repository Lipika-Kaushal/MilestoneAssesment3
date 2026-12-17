# Availability tests

`webtests.bicep` creates two **standard** availability tests in `appi-smarthospital` (PDF Phase 11 step 6),
each running every 5 minutes from three locations (Southeast Asia, East Asia, West Europe) with one retry:

| Test | Request | Pass when |
|---|---|---|
| `wt-gateway-health` - *Gateway /health* | `GET {APIM gateway}/health` (anonymous in the APIM policy) | HTTP 200, valid TLS certificate (> 7 days) |
| `wt-synthetic-slot-search` - *Synthetic slot search* | `GET {APIM gateway}/v1/slots?department=dermatology&limit=1` with `Authorization: Bearer <synthetic token>` | HTTP 200 |

`monitoring/alerts/alerts.bicep` adds one availability alert per test (`alert-service-down-availability-<n>`,
Sev 1) that fires when **2 or more locations** fail within 5 minutes.

## Synthetic monitor token (USER-SUPPLIED)

The slot search goes through `validate-jwt`, so it needs a token. Create a dedicated synthetic user in the
identity service with a read-only role allowed to `GET /v1/slots`, and issue a long-lived token for it
(e.g. 30 days) signed with the same `JWT_SECRET` (issuer `smarthospital-identity`, audience `smarthospital`).
Then deploy with:

```powershell
$env:SYNTHETIC_MONITOR_TOKEN = "<token>"
./infra/deploy.ps1 -Env dev
```

When `SYNTHETIC_MONITOR_TOKEN` is empty the slot-search test is not created (only the health test).
Rotate the token before it expires and redeploy; an expired token makes the test (and the Sev 1 alert) fail.

## Standalone deployment

```bash
az deployment group create -g rg-smarthospital-dev -f monitoring/availability/webtests.bicep \
  -p location=centralindia \
     appInsightsId=$(az monitor app-insights component show -g rg-smarthospital-dev -a appi-smarthospital --query id -o tsv) \
     gatewayUrl=$(az apim list -g rg-smarthospital-dev --query "[0].gatewayUrl" -o tsv) \
     syntheticToken="$SYNTHETIC_MONITOR_TOKEN"
```

Results land in the `AppAvailabilityResults` table (workbook 1 *Availability tests by location*, SLO 1 in `slo.md`).
