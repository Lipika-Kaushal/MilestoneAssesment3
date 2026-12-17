// Azure OpenAI account with a chat and an embedding deployment. Model names,
// versions and capacity are parameters because regional availability varies.
// Local (key) auth is disabled: agents use Cognitive Services OpenAI User via
// the managed identity.

param location string
param name string
param workspaceId string
param chatDeploymentName string = 'chat'
param chatModelName string = 'gpt-4o-mini'
param chatModelVersion string = '2024-07-18'
@description('Capacity in thousands of tokens per minute.')
param chatCapacity int = 30
param embedDeploymentName string = 'embed'
param embedModelName string = 'text-embedding-3-small'
param embedModelVersion string = '1'
param embedCapacity int = 30
@allowed([
  'Standard'
  'GlobalStandard'
])
param deploymentSku string = 'GlobalStandard'
param tags object = {}

resource aoai 'Microsoft.CognitiveServices/accounts@2023-05-01' = {
  name: name
  location: location
  tags: tags
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: name
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
  }
}

resource chat 'Microsoft.CognitiveServices/accounts/deployments@2023-05-01' = {
  parent: aoai
  name: chatDeploymentName
  sku: {
    name: deploymentSku
    capacity: chatCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: chatModelName
      version: chatModelVersion
    }
  }
}

// deployments on one account must be created one at a time
resource embed 'Microsoft.CognitiveServices/accounts/deployments@2023-05-01' = {
  parent: aoai
  name: embedDeploymentName
  sku: {
    name: deploymentSku
    capacity: embedCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: embedModelName
      version: embedModelVersion
    }
  }
  dependsOn: [
    chat
  ]
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-law'
  scope: aoai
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

output id string = aoai.id
output name string = aoai.name
output endpoint string = aoai.properties.endpoint
output chatDeploymentName string = chat.name
output embedDeploymentName string = embed.name
