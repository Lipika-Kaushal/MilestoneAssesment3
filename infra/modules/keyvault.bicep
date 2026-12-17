// Key Vault (RBAC mode). Bicep writes only values it derives from other
// resources (App Insights connection string, Service Bus listen-only
// connection string for the KEDA scaler). User secrets (jwt-secret,
// jwt-secret-b64, patient-ref-hmac-key, pg-admin-password, <db>-db-url) are
// seeded by deploy.ps1 / deploy.sh from environment variables, never from Git.

param location string
param name string
param tenantId string = subscription().tenantId
param appInsightsName string
param serviceBusNamespaceName string
@description('Name of the listen-only SAS rule created by servicebus.bicep (used only by the KEDA scaler).')
param serviceBusListenRuleName string = 'keda-listen'
@description('Log Analytics workspace for Key Vault audit logs (AuditEvent).')
param workspaceId string
param tags object = {}

resource appi 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

resource sbListenRule 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' existing = {
  name: '${serviceBusNamespaceName}/${serviceBusListenRuleName}'
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: name
  location: location
  tags: tags
  properties: {
    tenantId: tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    // purge protection intentionally off so the training environment can be torn down and recreated
    publicNetworkAccess: 'Enabled'
  }
}

resource appiSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'appinsights-cs'
  properties: {
    value: appi.properties.ConnectionString
    contentType: 'text/plain'
  }
}

resource sbListenSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'servicebus-listen-cs'
  properties: {
    value: sbListenRule.listKeys().primaryConnectionString
    contentType: 'text/plain'
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-law'
  scope: kv
  properties: {
    workspaceId: workspaceId
    logs: [
      {
        categoryGroup: 'audit'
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

output id string = kv.id
output name string = kv.name
output uri string = kv.properties.vaultUri
