// Service Bus namespace (Standard), one topic per producing domain and one
// subscription per consuming service (subscription name = consumer service
// name). maxDeliveryCount 5 and dead-lettering on expiration (PDF 4.3).
// Applications authenticate with managed identity (Data Sender/Receiver);
// the listen-only SAS rule below is used ONLY by the KEDA azure-servicebus
// scaler, which reads it from Key Vault.

param location string
param name string
param workspaceId string
@description('Array of { name: string, subscriptions: string[] }')
param topics array
param tags object = {}

resource sb 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  properties: {
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false // needed for the KEDA listen rule; apps use Entra ID
  }
}

resource kedaListen 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' = {
  parent: sb
  name: 'keda-listen'
  properties: {
    rights: [
      'Listen'
    ]
  }
}

resource topicRes 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = [for t in topics: {
  parent: sb
  name: t.name
  properties: {
    defaultMessageTimeToLive: 'P14D'
    maxSizeInMegabytes: 1024
    requiresDuplicateDetection: true
    duplicateDetectionHistoryTimeWindow: 'PT10M' // message_id = event_id
    enableBatchedOperations: true
    supportOrdering: false
  }
}]

var subscriptionList = flatten(map(topics, t => map(t.subscriptions, s => {
  topic: t.name
  name: s
})))

resource subRes 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for s in subscriptionList: {
  name: '${sb.name}/${s.topic}/${s.name}'
  properties: {
    maxDeliveryCount: 5
    deadLetteringOnMessageExpiration: true
    deadLetteringOnFilterEvaluationExceptions: true
    lockDuration: 'PT1M'
    defaultMessageTimeToLive: 'P14D'
    enableBatchedOperations: true
  }
  dependsOn: [
    topicRes
  ]
}]

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-law'
  scope: sb
  properties: {
    workspaceId: workspaceId
    logs: [
      {
        categoryGroup: 'allLogs'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

output id string = sb.id
output name string = sb.name
output fullyQualifiedNamespace string = '${sb.name}.servicebus.windows.net'
output listenRuleName string = kedaListen.name
