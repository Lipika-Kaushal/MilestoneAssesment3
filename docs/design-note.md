# Design note

## Service boundaries

Each service owns one business capability and one database. No service reads another
service's tables. Calls between services go through the HTTP API with a service token,
or through events.

| Service | Owns | Main events published |
|---|---|---|
| identity | users, roles, login lockout | — |
| patient | demographics, consent, contacts, preferences | PatientRegistered |
| doctor_staff | doctors, schedules, slots | — (consumes booking events to mark slots) |
| appointment | bookings, slot locks, waitlist, check-in | AppointmentBooked / Rescheduled / Cancelled, PatientCheckedIn |
| emr | encounters, vitals, notes, allergies, orders, prescriptions, summaries | LabOrdered, PrescriptionCreated, EncounterClosed |
| lab | tests, results, critical alerts | LabResultAvailable, CriticalLabResult |
| pharmacy | stock, prescription queue, safety decisions, dispensing | MedicationDispensed, StockBelowReorderLevel |
| billing | charges, invoices, payments, claims | InvoiceCreated, ClaimSubmitted |
| bed_ward | wards, beds, admissions, transfers | PatientAdmitted / Transferred / Discharged |
| notification | templates, messages, reminders, delivery retries | NotificationSent / Failed |

## Consistency

* **Double booking.** A `SlotLock` row keyed by slot id is inserted in the same transaction
  as the appointment. The database primary key decides the winner; the others get 409.
  SQLite uses `BEGIN IMMEDIATE`, PostgreSQL the unique constraint.
* **Outbox.** Events are written to the service's `outbox` table in the same transaction as
  the business change, and a relay publishes them. No change is lost if the bus is down.
* **Idempotent consumers.** The event id is stored in `processed_events` in the same
  transaction as the handler's change, so a redelivered event does nothing.
* **Dead-lettering.** Malformed events, and events that fail 5 times, go to the
  dead-letter queue. `/v1/internal/failed-work` lists them and supports redrive.
* **Admission saga.** Bed allocation is a conditional update (only if the bed is free).
  If a later step fails, compensation releases the bed and cancels the admission. Each
  step is logged.
* **Discharge chain.** A LangGraph workflow: doctor approval → discharge → billing officer
  approval → invoice and claim pre-check. It is checkpointed, so it resumes after a pause.

## Agent design

* The orchestrator graph runs: input guard → (escalate | block | route) → agent → output
  guard → approval (`interrupt`) → execute → audit.
* Agents talk to each other over A2A (`message/send`) and to business data only through MCP
  tools. Each tool checks the caller's role, and each agent has a tool allow-list, so the
  concierge cannot read clinical notes.
* Answers are grounded in retrieved knowledge-base passages and cite them. Numbers in
  billing explanations are checked against the invoice before they are shown.
* Without Azure OpenAI the agents use deterministic, rule-based answers. Tests and the
  evaluation run that way, so they are repeatable.
* Session memory stores only preferences and recent intents, never clinical text.

## Safety controls

| Risk | Control |
|---|---|
| Missed emergency | Red-flag rules and critical vitals checked before routing; escalation to staff |
| Diagnosis or dose advice | Input and output guards; safe redirect to a clinician |
| Prompt injection | Pattern checks on input and on retrieved documents; tool allow-lists |
| Data leakage | Patient scope on every request; telemetry scrubbing; pseudonymous patient refs |
| Unapproved action | Approval node with role check, expiry, and audit record |
| Cost and runaway loops | Token and call budgets per run; circuit breakers |

## Azure AI Foundry Agent Service: comparison

| | This build (LangGraph + Container Apps) | Foundry Agent Service |
|---|---|---|
| Control of the flow | Full: explicit graph, our own approval node | Managed threads and runs; approval needs custom handling |
| Tools | MCP server with our role checks | Built-in tools plus OpenAPI/MCP tools |
| Hosting | Our containers, scaled with KEDA | Managed by Azure |
| Evaluation and tracing | Own evaluation set and OTel | Built-in evaluation and tracing |
| Lock-in | Low | Higher |

We chose LangGraph because the hospital needs deterministic human approval steps and
auditable routing. `agents/foundry/` is the place for a Foundry-hosted variant of the
concierge if the hospital later wants managed hosting.

## Trade-offs

* SQLite locally keeps setup to one command; Docker and Azure use PostgreSQL.
* The local event broker emulates Service Bus topics, subscriptions, peek-lock and the
  dead-letter queue; the Service Bus adapter is not exercised by the tests.
* HS256 JWTs from the identity service keep the demo self-contained. In production,
  Microsoft Entra ID should issue the tokens and APIM should validate them.
* Rule-based fallbacks make the agents testable without a model, at the cost of less
  natural answers.
