// Azure AI Search (Basic) for the hospital-kb RAG index. RBAC data-plane
// access is enabled (Search Index Data Reader for the apps); the admin key is
// kept for the one-off indexing script run by a developer.

param location string
param name string
param tags object = {}

resource srch 'Microsoft.Search/searchServices@2023-11-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'basic'
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'default'
    publicNetworkAccess: 'enabled'
    authOptions: {
      aadOrApiKey: {
        aadAuthFailureMode: 'http401WithBearerChallenge'
      }
    }
  }
}

output id string = srch.id
output name string = srch.name
output endpoint string = 'https://${srch.name}.search.windows.net'
