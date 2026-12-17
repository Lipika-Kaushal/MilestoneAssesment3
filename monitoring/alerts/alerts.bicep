// Smart Hospital alert rules - every alert of PDF section 7.7, wired to the
// action group. Metric alerts (platform metrics), scheduled-query (KQL) alerts
// against the Log Analytics workspace (workspace-based App Insights tables) and
// availability (web test) alerts. Each rule carries a runbook link in its
// custom properties (monitoring/runbook.md).
//
// Deployed from infra/main.bicep (deployApps = true), or standalone:
//   az deployment group create -g rg-smarthospital-dev -f monitoring/alerts/alerts.bicep -p @alerts.parameters.json

param location string = resourceGroup().location
param workspaceId string
param appInsightsId string
param actionGroupId string
param serviceBusName string
param postgresName string
@description('All container apps (restart alert per app).')
param containerAppNames array
@description('Apps with minReplicas >= 1 (no-healthy-replica alert per app).')
param alwaysOnAppNames array
@description('Resource ids of the standard availability tests.')
param webTestIds array
@description('Base URL of the runbook, e.g. https://github.com/<org>/<repo>/blob/main/monitoring/runbook.md')
param runbookBaseUrl string = 'monitoring/runbook.md'
@description('Target time for a doctor to acknowledge a critical lab value.')
param criticalAckTargetMinutes int = 15
@description('Daily token budget per agent (same value as DAILY_TOKEN_BUDGET).')
param dailyTokenBudgetPerAgent int = 200000
@description('Active PostgreSQL connections treated as 80 % of capacity (B1ms max_connections = 50 -> 40).')
param pgConnectionThreshold int = 40
@description('Active messages on a critical topic that indicate a stuck consumer.')
param backlogMessageThreshold int = 50
param criticalTopics array = [
  'lab-events'
  'emr-events'
]
@description('Working hours in hospital local time (IST = UTC+330 min).')
param workingHourStart int = 8
param workingHourEnd int = 20
param utcOffsetMinutes int = 330
param tags object = {}

var actions = {
  actionGroups: [
    actionGroupId
  ]
}

// ---------------------------------------------------------------------------
// 1. Availability: service down (availability test fails from 2 locations) - Sev 1
// ---------------------------------------------------------------------------
resource availabilityAlerts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for (wt, i) in webTestIds: {
  name: 'alert-service-down-availability-${i}'
  location: 'global'
  tags: union(tags, {
    'hidden-link:${wt}': 'Resource'
    'hidden-link:${appInsightsId}': 'Resource'
  })
  properties: {
    description: 'Service down: availability test ${last(split(wt, '/'))} failed from 2 or more locations. Runbook: ${runbookBaseUrl}#1-service-down'
    severity: 1
    enabled: true
    scopes: [
      wt
      appInsightsId
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.WebtestLocationAvailabilityCriteria'
      webTestId: wt
      componentId: appInsightsId
      failedLocationCount: 2
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}]

// ---------------------------------------------------------------------------
// 1b. Service down: no healthy replica (always-on apps) - Sev 1
// ---------------------------------------------------------------------------
resource noReplicaAlerts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for app in alwaysOnAppNames: {
  name: 'alert-service-down-replicas-${app}'
  location: 'global'
  tags: tags
  properties: {
    description: 'Service down: ${app} has no running replica. Runbook: ${runbookBaseUrl}#1-service-down'
    severity: 1
    enabled: true
    scopes: [
      resourceId('Microsoft.App/containerApps', app)
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'replicas'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'Replicas'
          operator: 'LessThan'
          threshold: 1
          timeAggregation: 'Maximum'
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}]

// ---------------------------------------------------------------------------
// 7. Container instability: more than 3 restarts in 15 minutes - Sev 2
// ---------------------------------------------------------------------------
resource restartAlerts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for app in containerAppNames: {
  name: 'alert-restarts-${app}'
  location: 'global'
  tags: tags
  properties: {
    description: 'Container instability: ${app} restarted more than 3 times in 15 minutes. Runbook: ${runbookBaseUrl}#7-container-instability'
    severity: 2
    enabled: true
    scopes: [
      resourceId('Microsoft.App/containerApps', app)
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'restarts'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'RestartCount'
          operator: 'GreaterThan'
          threshold: 3
          timeAggregation: 'Total'
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}]

// ---------------------------------------------------------------------------
// 4a. Dead-letter messages: any dead-lettered message present for 15 minutes - Sev 2
//     (Minimum over the 15-minute window > 0 means the DLQ was never empty, i.e. the
//     oldest dead-letter message is older than 15 minutes.)
// ---------------------------------------------------------------------------
resource sb 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' existing = {
  name: serviceBusName
}

resource dlqAgeAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-deadletter-age'
  location: 'global'
  tags: tags
  properties: {
    description: 'Dead-letter messages: a dead-lettered message has been waiting for more than 15 minutes (per topic). Runbook: ${runbookBaseUrl}#4-dead-letter-messages'
    severity: 2
    enabled: true
    scopes: [
      sb.id
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'dlq'
          metricNamespace: 'Microsoft.ServiceBus/namespaces'
          metricName: 'DeadletteredMessages'
          operator: 'GreaterThan'
          threshold: 0
          timeAggregation: 'Minimum'
          dimensions: [
            {
              name: 'EntityName'
              operator: 'Include'
              values: [
                '*'
              ]
            }
          ]
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}

// ---------------------------------------------------------------------------
// 5a. Event backlog on critical topics (lab, prescriptions) - Sev 2
// ---------------------------------------------------------------------------
resource backlogAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-event-backlog-depth'
  location: 'global'
  tags: tags
  properties: {
    description: 'Event backlog: active messages on a critical topic stayed above ${backlogMessageThreshold} for 5 minutes. Runbook: ${runbookBaseUrl}#5-event-backlog'
    severity: 2
    enabled: true
    scopes: [
      sb.id
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'active'
          metricNamespace: 'Microsoft.ServiceBus/namespaces'
          metricName: 'ActiveMessages'
          operator: 'GreaterThan'
          threshold: backlogMessageThreshold
          timeAggregation: 'Minimum'
          dimensions: [
            {
              name: 'EntityName'
              operator: 'Include'
              values: criticalTopics
            }
          ]
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}

// ---------------------------------------------------------------------------
// 8. Database pressure: CPU > 85 % or connections > 80 % for 10 minutes - Sev 3
// ---------------------------------------------------------------------------
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-06-01-preview' existing = {
  name: postgresName
}

resource pgCpuAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-db-cpu'
  location: 'global'
  tags: tags
  properties: {
    description: 'Database pressure: PostgreSQL CPU above 85 % for 10 minutes. Runbook: ${runbookBaseUrl}#8-database-pressure'
    severity: 3
    enabled: true
    scopes: [
      pg.id
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT10M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'cpu'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'cpu_percent'
          operator: 'GreaterThan'
          threshold: 85
          timeAggregation: 'Average'
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}

resource pgConnAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-db-connections'
  location: 'global'
  tags: tags
  properties: {
    description: 'Database pressure: PostgreSQL active connections above ${pgConnectionThreshold} (80 % of max_connections) for 10 minutes. Runbook: ${runbookBaseUrl}#8-database-pressure'
    severity: 3
    enabled: true
    scopes: [
      pg.id
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT10M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'connections'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'active_connections'
          operator: 'GreaterThan'
          threshold: pgConnectionThreshold
          timeAggregation: 'Average'
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroupId
      }
    ]
  }
}

// ---------------------------------------------------------------------------
// Scheduled-query (KQL) alerts against the Log Analytics workspace
// ---------------------------------------------------------------------------
var qHighFailure = '''
AppRequests
| where AppRoleName != ""
| summarize total = count(), failed = countif(Success == false) by AppRoleName
| where total >= 20
| extend failure_pct = round(100.0 * failed / total, 2)
'''

var qBookingLatency = '''
AppRequests
| where AppRoleName == "appointment-service"
| where Name in ("POST /v1/appointments", "POST /v1/appointments/")
| summarize p95_ms = percentile(DurationMs, 95), calls = count()
| where calls >= 5
'''

var qDeadLetterRate = '''
AppMetrics
| where Name == "sh.events.dead_lettered"
| summarize dead_lettered = sum(Sum)
'''

var qEventAge = '''
AppMetrics
| where Name == "sh.events.latency_ms"
| extend event_type = tostring(Properties.event_type)
| where event_type in ("LabOrdered", "LabResultReady", "CriticalLabValueDetected", "PrescriptionIssued", "MedicationDispensed")
| summarize max_age_ms = max(Max) by event_type
'''

var qCriticalLabLate = replace('''
let target_ms = __TARGET_MS__;
let late_metric = AppMetrics
    | where Name == "sh.lab.critical_alerts" and tostring(Properties.status) == "late"
    | summarize late = sum(Sum);
let slow_ack = AppTraces
    | where tostring(Properties.event) == "lab.critical_acknowledged"
    | where todouble(Properties.ack_ms) > target_ms
    | summarize late = todouble(count());
union late_metric, slow_ack
| summarize late_count = sum(late)
''', '__TARGET_MS__', string(criticalAckTargetMinutes * 60000))

var qLlmThrottling = '''
let llm_spans = toscalar(AppDependencies | where Name == "llm.call" | count);
let llm_http = toscalar(AppDependencies | where Target has "openai.azure.com" | count);
let total = iff(llm_spans > 0, llm_spans, llm_http);
let throttled = toscalar(AppMetrics
    | where Name == "sh.llm.errors" and tostring(Properties.code) == "429"
    | summarize sum(Sum));
print total = total, throttled = coalesce(throttled, 0.0)
| where total >= 10
| extend throttle_pct = round(100.0 * throttled / total, 2)
'''

var qGuardrailSpike = '''
AppMetrics
| where Name == "sh.agent.guardrail_blocks"
| summarize last_24h = sumif(Sum, TimeGenerated > ago(1d)), previous_24h = sumif(Sum, TimeGenerated <= ago(1d))
| extend ratio = round(last_24h / max_of(previous_24h, 5.0), 2)
'''

var qForbidden = '''
let denied = AppTraces
    | where tostring(Properties.event) == "access.denied"
    | extend user_role = tostring(Properties.user_role),
             source = coalesce(tostring(Properties.source), tostring(Properties.client_ip), ClientIP);
union
    (denied | summarize attempts = count() by key = strcat("role:", user_role)),
    (denied | summarize attempts = count() by key = strcat("source:", source))
'''

var qAfterHours = replace(replace(replace('''
AppTraces
| where tostring(Properties.audit) == "true"
| extend local_hour = hourofday(TimeGenerated + __OFFSET__m)
| where local_hour < __START__ or local_hour >= __END__
| extend user_role = tostring(Properties.user_role)
| where user_role !in ("system", "service", "")
| summarize accesses = count() by user_role, AppRoleName
''', '__OFFSET__', string(utcOffsetMinutes)), '__START__', string(workingHourStart)), '__END__', string(workingHourEnd))

var qTokenBudget = '''
AppMetrics
| where Name == "sh.llm.tokens"
| summarize tokens = sum(Sum) by agent = tostring(Properties.agent)
'''

var qConfigError = '''
union AppTraces, AppExceptions
| where tostring(Properties.error_code) == "CONFIG_ERROR"
| summarize occurrences = count() by AppRoleName
'''

var qApprovalExpired = '''
AppMetrics
| where Name == "sh.agent.approvals" and tostring(Properties.outcome) == "expired"
| summarize expired = sum(Sum) by agent = tostring(Properties.agent)
'''

var logAlerts = [
  {
    name: 'alert-high-failure-rate'
    displayName: 'High failure rate (> 5 % for 5 min)'
    description: 'Failed requests above 5 percent for 5 minutes on any service (min 20 requests).'
    severity: 2
    frequency: 'PT5M'
    window: 'PT5M'
    query: qHighFailure
    aggregation: 'Maximum'
    measure: 'failure_pct'
    dimensions: [
      {
        name: 'AppRoleName'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 5
    anchor: '2-high-failure-rate'
  }
  {
    name: 'alert-booking-latency'
    displayName: 'Booking latency (p95 POST /v1/appointments > 800 ms)'
    description: 'p95 of POST /appointments above 800 ms for 10 minutes.'
    severity: 3
    frequency: 'PT5M'
    window: 'PT10M'
    query: qBookingLatency
    aggregation: 'Maximum'
    measure: 'p95_ms'
    dimensions: []
    operator: 'GreaterThan'
    threshold: 800
    anchor: '3-booking-latency'
  }
  {
    name: 'alert-deadletter-rate'
    displayName: 'Dead-letter messages (> 5 in 10 min)'
    description: 'More than 5 events dead-lettered in 10 minutes (sh.events.dead_lettered).'
    severity: 2
    frequency: 'PT5M'
    window: 'PT10M'
    query: qDeadLetterRate
    aggregation: 'Maximum'
    measure: 'dead_lettered'
    dimensions: []
    operator: 'GreaterThan'
    threshold: 5
    anchor: '4-dead-letter-messages'
  }
  {
    name: 'alert-event-backlog-age'
    displayName: 'Event backlog (critical event older than 2 min)'
    description: 'Publish-to-consume latency of lab or prescription events above 2 minutes (sh.events.latency_ms).'
    severity: 2
    frequency: 'PT5M'
    window: 'PT5M'
    query: qEventAge
    aggregation: 'Maximum'
    measure: 'max_age_ms'
    dimensions: [
      {
        name: 'event_type'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 120000
    anchor: '5-event-backlog'
  }
  {
    name: 'alert-critical-lab-late'
    displayName: 'Critical lab alert late'
    description: 'CriticalLabValueDetected not acknowledged within ${criticalAckTargetMinutes} minutes.'
    severity: 1
    frequency: 'PT5M'
    window: 'PT5M'
    query: qCriticalLabLate
    aggregation: 'Maximum'
    measure: 'late_count'
    dimensions: []
    operator: 'GreaterThan'
    threshold: 0
    anchor: '6-critical-lab-alert-late'
  }
  {
    name: 'alert-llm-throttling'
    displayName: 'LLM throttling (429 rate > 10 % for 10 min)'
    description: 'Azure OpenAI 429 rate above 10 percent for 10 minutes.'
    severity: 3
    frequency: 'PT5M'
    window: 'PT10M'
    query: qLlmThrottling
    aggregation: 'Maximum'
    measure: 'throttle_pct'
    dimensions: []
    operator: 'GreaterThan'
    threshold: 10
    anchor: '9-llm-throttling'
  }
  {
    name: 'alert-guardrail-spike'
    displayName: 'Guardrail spike (> 3x daily baseline)'
    description: 'Guardrail blocks in the last 24 h above 3 times the previous 24 h (floor 5).'
    severity: 3
    frequency: 'PT1H'
    window: 'P2D'
    query: qGuardrailSpike
    aggregation: 'Maximum'
    measure: 'ratio'
    dimensions: []
    operator: 'GreaterThan'
    threshold: 3
    anchor: '10-guardrail-spike'
  }
  {
    name: 'alert-suspicious-access-forbidden'
    displayName: 'Suspicious access (> 10 forbidden in 5 min from one source or role)'
    description: 'More than 10 access.denied events in 5 minutes from one source or one role.'
    severity: 2
    frequency: 'PT5M'
    window: 'PT5M'
    query: qForbidden
    aggregation: 'Maximum'
    measure: 'attempts'
    dimensions: [
      {
        name: 'key'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 10
    anchor: '11-suspicious-access'
  }
  {
    name: 'alert-suspicious-access-after-hours'
    displayName: 'Suspicious access (restricted records outside working hours)'
    description: 'Audit events (restricted-record access) outside ${workingHourStart}:00-${workingHourEnd}:00 local time.'
    severity: 2
    frequency: 'PT15M'
    window: 'PT15M'
    query: qAfterHours
    aggregation: 'Maximum'
    measure: 'accesses'
    dimensions: [
      {
        name: 'user_role'
        operator: 'Include'
        values: [
          '*'
        ]
      }
      {
        name: 'AppRoleName'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 0
    anchor: '11-suspicious-access'
  }
  {
    name: 'alert-token-budget'
    displayName: 'Token budget (daily tokens per agent above budget)'
    description: 'Daily tokens for an agent above DAILY_TOKEN_BUDGET (${dailyTokenBudgetPerAgent}). Monthly cost 80/100 % is the budget resource.'
    severity: 3
    frequency: 'PT1H'
    window: 'P1D'
    query: qTokenBudget
    aggregation: 'Maximum'
    measure: 'tokens'
    dimensions: [
      {
        name: 'agent'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: dailyTokenBudgetPerAgent
    anchor: '12-token-or-cost-budget'
  }
  {
    name: 'alert-config-error'
    displayName: 'Configuration error (CONFIG_ERROR)'
    description: 'A service reported CONFIG_ERROR (missing configuration or secret). Error taxonomy: alert critical.'
    severity: 1
    frequency: 'PT5M'
    window: 'PT5M'
    query: qConfigError
    aggregation: 'Maximum'
    measure: 'occurrences'
    dimensions: [
      {
        name: 'AppRoleName'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 0
    anchor: '13-configuration-error'
  }
  {
    name: 'alert-approvals-expired'
    displayName: 'Approvals expiring (sustained APPROVAL_EXPIRED)'
    description: 'More than 3 human approvals expired in one hour for an agent.'
    severity: 3
    frequency: 'PT15M'
    window: 'PT1H'
    query: qApprovalExpired
    aggregation: 'Maximum'
    measure: 'expired'
    dimensions: [
      {
        name: 'agent'
        operator: 'Include'
        values: [
          '*'
        ]
      }
    ]
    operator: 'GreaterThan'
    threshold: 3
    anchor: '14-approvals-expiring'
  }
]

resource queryAlerts 'Microsoft.Insights/scheduledQueryRules@2022-06-15' = [for a in logAlerts: {
  name: a.name
  location: location
  tags: tags
  properties: {
    displayName: a.displayName
    description: '${a.description} Runbook: ${runbookBaseUrl}#${a.anchor}'
    severity: a.severity
    enabled: true
    evaluationFrequency: a.frequency
    windowSize: a.window
    scopes: [
      workspaceId
    ]
    autoMitigate: true
    criteria: {
      allOf: [
        {
          query: a.query
          timeAggregation: a.aggregation
          metricMeasureColumn: a.measure
          dimensions: a.dimensions
          operator: a.operator
          threshold: a.threshold
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: {
      actionGroups: actions.actionGroups
      customProperties: {
        runbook: '${runbookBaseUrl}#${a.anchor}'
        workbook: 'monitoring/workbooks'
      }
    }
  }
}]

output metricAlertCount int = length(webTestIds) + length(alwaysOnAppNames) + length(containerAppNames) + 4
output logAlertNames array = [for a in logAlerts: a.name]
