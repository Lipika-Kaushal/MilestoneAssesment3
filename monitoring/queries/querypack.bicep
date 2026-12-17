// Log Analytics query pack with the Smart Hospital KQL queries (PDF 7.10 and
// Phase 15 step 2). Queries appear in the Logs blade under "Query packs".

param location string
param name string = 'qp-smarthospital'
param tags object = {}

var queries = [
  {
    file: '01-failure-rate-per-service.kql'
    displayName: 'Failure rate per service (PDF 7.10 reference query 1)'
    body: loadTextContent('01-failure-rate-per-service.kql')
  }
  {
    file: '02-p95-latency-by-operation.kql'
    displayName: 'p95 latency by operation (PDF 7.10 reference query 2)'
    body: loadTextContent('02-p95-latency-by-operation.kql')
  }
  {
    file: '03-follow-business-flow.kql'
    displayName: 'Follow one business flow across services (PDF 7.10 reference query 3)'
    body: loadTextContent('03-follow-business-flow.kql')
  }
  {
    file: '04-agent-runs-blocks-approvals.kql'
    displayName: 'Agent runs, blocks and approvals (PDF 7.10 reference query 4)'
    body: loadTextContent('04-agent-runs-blocks-approvals.kql')
  }
  {
    file: '05-forbidden-access-by-role.kql'
    displayName: 'Forbidden access attempts by role (PDF 7.10 reference query 5)'
    body: loadTextContent('05-forbidden-access-by-role.kql')
  }
  {
    file: '06-servicebus-deadletter.kql'
    displayName: 'Service Bus dead-letter messages (PDF 7.10 reference query 6)'
    body: loadTextContent('06-servicebus-deadletter.kql')
  }
  {
    file: '07-slowest-endpoints.kql'
    displayName: 'Slowest endpoints with error share (own query)'
    body: loadTextContent('07-slowest-endpoints.kql')
  }
  {
    file: '08-saga-progress-by-correlation.kql'
    displayName: 'Admission saga progress by correlation_id (own query)'
    body: loadTextContent('08-saga-progress-by-correlation.kql')
  }
  {
    file: '09-approvals-waiting.kql'
    displayName: 'Human approvals waiting and decided (own query)'
    body: loadTextContent('09-approvals-waiting.kql')
  }
  {
    file: '10-critical-lab-ack-time.kql'
    displayName: 'Critical lab value acknowledgement time (own query)'
    body: loadTextContent('10-critical-lab-ack-time.kql')
  }
  {
    file: '11-deadletter-by-event-type.kql'
    displayName: 'Dead-lettered events by event_type and consuming service (own query)'
    body: loadTextContent('11-deadletter-by-event-type.kql')
  }
  {
    file: '12-token-cost-per-agent-per-day.kql'
    displayName: 'Tokens and estimated cost per agent per day (own query)'
    body: loadTextContent('12-token-cost-per-agent-per-day.kql')
  }
  {
    file: '13-after-hours-restricted-access.kql'
    displayName: 'After-hours access to restricted records (own query)'
    body: loadTextContent('13-after-hours-restricted-access.kql')
  }
  {
    file: '14-error-codes-by-service.kql'
    displayName: 'Error taxonomy codes by service (own query, PDF 7.9)'
    body: loadTextContent('14-error-codes-by-service.kql')
  }
  {
    file: '15-guardrail-blocks-by-rule.kql'
    displayName: 'Guardrail blocks by agent and rule, with daily baseline (own query)'
    body: loadTextContent('15-guardrail-blocks-by-rule.kql')
  }
  {
    file: '16-lab-turnaround-by-test-group.kql'
    displayName: 'Lab turnaround by test group (own query)'
    body: loadTextContent('16-lab-turnaround-by-test-group.kql')
  }
  {
    file: '17-llm-429-rate.kql'
    displayName: 'LLM call volume, latency and 429 rate per deployment (own query)'
    body: loadTextContent('17-llm-429-rate.kql')
  }
  {
    file: '18-container-restarts-and-probe-failures.kql'
    displayName: 'Container restarts, probe failures and revision changes (own query)'
    body: loadTextContent('18-container-restarts-and-probe-failures.kql')
  }
]

resource pack 'Microsoft.OperationalInsights/queryPacks@2019-09-01' = {
  name: name
  location: location
  tags: tags
  properties: {}
}

resource packQueries 'Microsoft.OperationalInsights/queryPacks/queries@2019-09-01' = [for q in queries: {
  parent: pack
  name: guid(pack.id, q.file)
  properties: {
    displayName: q.displayName
    body: q.body
    description: 'Smart Hospital query pack: ${q.file}'
    related: {
      categories: [
        'monitor'
      ]
      resourceTypes: [
        'microsoft.operationalinsights/workspaces'
      ]
    }
    tags: {
      project: [
        'smart-hospital'
      ]
    }
  }
}]

output id string = pack.id
