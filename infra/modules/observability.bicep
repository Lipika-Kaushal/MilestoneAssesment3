// Log Analytics workspace + workspace-based Application Insights.
// Retention is 30 days for operational telemetry (PDF section 7.12).

param location string
param workspaceName string = 'law-smarthospital'
param appInsightsName string = 'appi-smarthospital'
param retentionInDays int = 30
@description('Daily ingestion cap in GB (-1 = no cap). Cost control, see PDF section 7.9.')
param dailyQuotaGb int = -1
param tags object = {}

resource law 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: workspaceName
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: retentionInDays
    workspaceCapping: {
      dailyQuotaGb: dailyQuotaGb
    }
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
    IngestionMode: 'LogAnalytics'
    RetentionInDays: retentionInDays
    DisableIpMasking: false
  }
}

output workspaceId string = law.id
output workspaceName string = law.name
output workspaceCustomerId string = law.properties.customerId
output appInsightsId string = appi.id
output appInsightsName string = appi.name
@description('Not a secret in the strict sense, but it is still written to Key Vault and consumed as a secretref.')
output appInsightsConnectionString string = appi.properties.ConnectionString
