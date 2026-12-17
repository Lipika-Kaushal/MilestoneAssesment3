// Low-cost alerting for the Lipika deployment: one e-mail action group and five
// metric alerts (about $0.10 per alert per month). No PII in alert payloads.
@description('Optional; add later with az monitor action-group update.')
param alertEmail string = ''
param appInsightsId string
param postgresId string
@description('Container app names to watch for restarts.')
param containerAppNames array
param tags object = {}

resource ag 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'lipika-ag-smarthospital'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'lipikaalert'
    enabled: true
    emailReceivers: empty(alertEmail) ? [] : [
      {
        name: 'oncall'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

var actions = [
  {
    actionGroupId: ag.id
  }
]

resource restarts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for n in containerAppNames: {
  name: 'lipika-alert-restarts-${replace(n, 'lipika-ca-', '')}'
  location: 'global'
  tags: tags
  properties: {
    description: '${n} keeps restarting (crash loop or failed probes).'
    severity: 2
    enabled: true
    scopes: [
      resourceId('Microsoft.App/containerApps', n)
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'restarts'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'RestartCount'
          operator: 'GreaterThan'
          threshold: 3
          timeAggregation: 'Total'
        }
      ]
    }
    actions: actions
  }
}]

resource failedRequests 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'lipika-alert-failed-requests'
  location: 'global'
  tags: tags
  properties: {
    description: 'More than 10 failed requests in 15 minutes (Application Insights).'
    severity: 2
    enabled: true
    scopes: [
      appInsightsId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'failed'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'requests/failed'
          operator: 'GreaterThan'
          threshold: 10
          timeAggregation: 'Count'
        }
      ]
    }
    actions: actions
  }
}

resource exceptions 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'lipika-alert-exceptions'
  location: 'global'
  tags: tags
  properties: {
    description: 'Server exceptions spiking (Application Insights).'
    severity: 3
    enabled: true
    scopes: [
      appInsightsId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'exceptions'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'exceptions/server'
          operator: 'GreaterThan'
          threshold: 10
          timeAggregation: 'Count'
        }
      ]
    }
    actions: actions
  }
}

resource slowRequests 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'lipika-alert-slow-requests'
  location: 'global'
  tags: tags
  properties: {
    description: 'Average server response time above 2 s.'
    severity: 3
    enabled: true
    scopes: [
      appInsightsId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'duration'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'requests/duration'
          operator: 'GreaterThan'
          threshold: 2000
          timeAggregation: 'Average'
        }
      ]
    }
    actions: actions
  }
}

resource pgCpu 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'lipika-alert-postgres-cpu'
  location: 'global'
  tags: tags
  properties: {
    description: 'PostgreSQL B1ms CPU above 80% for 15 minutes (consider B2s).'
    severity: 3
    enabled: true
    scopes: [
      postgresId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'cpu'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'Microsoft.DBforPostgreSQL/flexibleServers'
          metricName: 'cpu_percent'
          operator: 'GreaterThan'
          threshold: 85
          timeAggregation: 'Average'
        }
      ]
    }
    actions: actions
  }
}

output actionGroupId string = ag.id
