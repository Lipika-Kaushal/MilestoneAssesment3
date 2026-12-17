# Demo evidence checklist

Save screenshots under `docs/screenshots/`. ✅ = can be captured now, ⏳ = needs a pending task first.

| # | Evidence | Where | Ready |
|---|---|---|---|
| 1 | Gateway UI login and patient portal | https://lipika-smarthospital3.agreeablecliff-5d4862a3.eastus2.azurecontainerapps.io | ✅ |
| 2 | Container Apps list, all Running, only gateway external | Portal → Container Apps (filter `lipika-smarthospital`) | ✅ |
| 3 | ACR repositories and tags | Portal → `lipikasmarthospital` → Repositories | ✅ |
| 4 | Application map | App Insights `lipika-smarthospital` → Application map | ✅ |
| 5 | End-to-end transaction (one booking trace) | App Insights → Transaction search → `POST /v1/chat` | ✅ |
| 6 | Live Metrics while running scenarios | App Insights → Live metrics | ✅ |
| 7–12 | Six dashboards with live data | Monitor → Workbooks → `Lipika Smart Hospital 1–6` | ✅ (run `pytest` in remote mode first to generate data) |
| 13 | Query pack | Log Analytics → Queries → `lipika-qp-smarthospital` | ✅ |
| 14 | Scenario 1: concierge chat, two slots, confirmation | UI chat as patient | ✅ |
| 15 | Scenario 2: walk-in, triage, lab, prescription warning, dispense, invoice | UI (reception, nurse, doctor, lab, pharmacist, billing) | ✅ |
| 16 | Scenario 3: critical lab alert + doctor release approval | UI lab tech → doctor | ✅ |
| 17 | Scenario 4: admission → discharge summary approval → invoice → claim pre-check | UI | ✅ |
| 18 | Scenario 5: surge + operations brief + fault drill | Locust + UI + alerts | ⏳ alerts |
| 19 | Red-flag triage escalation | UI chat "severe chest pain" | ✅ |
| 20 | Agent evaluation output | `python -m agents.evaluation.run_eval` | ✅ |
| 21 | Alert fired and email received (5 drills) | Monitor → Alerts | ⏳ alerts |
| 22 | Load test results vs SLO | Locust report | ⏳ |
| 23 | Telemetry privacy search (0 results) | Logs: search synthetic name | ✅ |
| 24 | GitHub Actions run (CI + deploy) | GitHub → Actions | ⏳ OIDC |
| 25 | Foundry-hosted agent call | Foundry project → Agents | ⏳ |
| 26 | Service Bus topics / dead-letter | Service Bus namespace | ⏳ provider registration |
| 27 | API Management JWT policy | APIM | ⏳ provider registration |
