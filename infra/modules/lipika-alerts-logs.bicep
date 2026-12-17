// Section 7.7 alerts that need KQL or platform metrics (log alerts at 15-minute frequency, about $0.50 each per month).
param workspaceId string
param location string
param actionGroupId string
param gatewayAppName string
param tags object = {}

var rules = [
  { name: 'high-failure-rate', sev: 2, window: 'PT15M', desc: 'Failed requests above 5 percent on a service'
    query: 'AppRequests | summarize t=count(), f=countif(Success == false) by AppRoleName | where t > 20 and todouble(f) / t > 0.05' }
  { name: 'booking-latency', sev: 3, window: 'PT15M', desc: 'p95 of POST /v1/appointments above 800 ms'
    query: 'AppRequests | where Name has "POST" and Name has "/v1/appointments" | summarize p95 = percentile(DurationMs, 95), n = count() | where n > 5 and p95 > 800' }
  { name: 'dead-letter', sev: 2, window: 'PT15M', desc: 'More than 5 dead-lettered events'
    query: 'AppMetrics | where Name == "sh.events.dead_lettered" | summarize v = sum(Sum) | where v > 5' }
  { name: 'critical-lab-late', sev: 1, window: 'PT15M', desc: 'Critical lab alert not acknowledged in time'
    query: 'AppMetrics | where Name == "sh.lab.critical_alerts" and tostring(Properties.status) == "late" | summarize v = sum(Sum) | where v > 0' }
  { name: 'llm-throttling', sev: 3, window: 'PT15M', desc: 'Azure OpenAI 429 rate above 10 percent'
    query: 'AppDependencies | where Target has "openai" | summarize t = count(), e = countif(ResultCode == "429") | where t > 0 and todouble(e) / t > 0.1' }
  { name: 'guardrail-spike', sev: 3, window: 'PT1H', desc: 'Guardrail blocks above 3x the daily hourly baseline'
    query: 'let base = toscalar(AppMetrics | where TimeGenerated > ago(1d) and Name == "sh.agent.guardrail_blocks" | summarize sum(Sum) / 24.0); AppMetrics | where TimeGenerated > ago(1h) and Name == "sh.agent.guardrail_blocks" | summarize v = sum(Sum) | where v > max_of(3.0 * base, 5.0)' }
  { name: 'suspicious-access', sev: 2, window: 'PT15M', desc: 'More than 10 forbidden accesses from one role'
    query: 'AppTraces | where tostring(Properties.event) == "access.denied" | summarize n = count() by role = tostring(Properties.user_role) | where n > 10' }
  { name: 'token-budget', sev: 3, window: 'P1D', desc: 'Daily tokens above 80 percent of the 200k budget'
    query: 'AppMetrics | where Name == "sh.llm.tokens" | summarize v = sum(Sum) | where v > 160000' }
]

resource logAlerts 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = [for r in rules: {
  name: 'lipika-alert-${r.name}'
  location: location
  tags: tags
  properties: {
    displayName: 'lipika-alert-${r.name}'
    description: r.desc
    severity: r.sev
    enabled: true
    scopes: [ workspaceId ]
    evaluationFrequency: r.window == 'P1D' ? 'PT1H' : 'PT15M'
    windowSize: r.window
    criteria: {
      allOf: [
        {
          query: r.query
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
        }
      ]
    }
    actions: { actionGroups: [ actionGroupId ] }
  }
}]

resource serviceDown 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'lipika-alert-service-down'
  location: 'global'
  tags: tags
  properties: {
    description: 'Gateway has no running replica (service down).'
    severity: 1
    enabled: true
    scopes: [ resourceId('Microsoft.App/containerApps', gatewayAppName) ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        { name: 'replicas', criterionType: 'StaticThresholdCriterion', metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'Replicas', operator: 'LessThan', threshold: 1, timeAggregation: 'Maximum' }
      ]
    }
    actions: [ { actionGroupId: actionGroupId } ]
  }
}
