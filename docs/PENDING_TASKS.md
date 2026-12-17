# Pending tasks (17 Dec 2026)

## B. Claude can do (repository / non-destructive)

| # | Task | Requirement |
|---|---|---|
| 1 | Connect Postgres: per-service `DATABASE_URL` secrets on apps 4–13 and 16 (after you approve the Postgres changes below) | Database per service |
| 2 | Deploy action group + section 7.7 alerts + availability test (after approval, ≈$3–5/mo) | Phase 16, 11.6 |
| 3 | Diagnostic setting: environment `lipika` logs → Log Analytics (after approval, ingestion ≈$2.30/GB) | Phase 11.5 |
| 4 | Attach user-assigned identity, grant AcrPull/Key Vault Secrets User, switch secrets to Key Vault references (after you grant yourself Key Vault access) | 6.3 Secrets |
| 5 | Foundry Agent Service: host Billing agent in project `Sample-proj`, call it from orchestrator with fallback | Phase 14.4 |
| 6 | Golden sets 50 per agent + two prompt variants recorded | 10.3 |
| 7 | Run Locust 200 users / 10 min against Azure gateway; T8 replica kill | 10.1, T8 |
| 8 | Run 5 incident drills once alerts exist; record times | 7.11 |
| 9 | Store invoice PDFs in Blob Storage | BIL-1 |
| 10 | Ownership table + Definition of Done in README; Alembic migrations | Phase 1, 3 |
| 11 | AI Search ingestion (`python -m agents.rag.ingest`) once a search service exists | Phase 12.2 |

## C. You must do

1. **Downgrade PostgreSQL** (≈$600/mo now): Portal → `lipika` → Compute + storage → Burstable **Standard_B1ms**, High availability **Disabled** → Save. Then Networking → tick *Allow public access from any Azure service* → Save.
2. **Approve** in chat: Postgres wiring (new random admin password stored as app secret), alerts + availability test, Log Analytics diagnostic setting.
3. **Key Vault access**: Portal → Key Vault `lipika-smarthospital` → Access control (IAM) → Add role assignment → *Key Vault Secrets Officer* → your user.
4. **Subscription admin**:
   ```powershell
   az provider register -n Microsoft.ServiceBus
   ```
   ```powershell
   az provider register -n Microsoft.ApiManagement
   ```
5. **AI Search**: approve Basic (≈$74/mo) or keep built-in retriever (Free quota is taken by another user).
6. **Model quota**: Foundry → Deployments → `gpt-5-nano` → Edit → capacity 50K TPM.
7. **Budget**: Cost Management → Budgets → Add (scope: Sample, e.g. $100/mo, alerts 80 % / 100 %) — your account can't be checked by CLI.
8. **GitHub CD**: Entra ID → App registrations → New → Certificates & secrets → Federated credentials → GitHub (`repo:<owner>/<repo>:environment:dev`); give it AcrPush on `lipikasmarthospital` and Contributor on `Sample`; set repo variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
9. **Evidence**: screenshots and demo recording (see `docs/DEMO_EVIDENCE_CHECKLIST.md`).
10. Optional: stop `Lipika-VM` (not used), delete unused app `lipika-smarthospital`.
