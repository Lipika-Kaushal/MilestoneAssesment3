// Least-privilege data-plane role assignments for one managed identity
// (PDF Phase 2 step 5): AcrPull, Key Vault Secrets User, Service Bus Data
// Sender + Receiver, Storage Blob Data Contributor, Cognitive Services OpenAI
// User, Search Index Data Reader.

param principalId string
param acrName string
param keyVaultName string
param serviceBusName string
param storageName string
param openAiName string
param searchName string
@description('Grant the AI roles (OpenAI User, Search Index Data Reader). Business services that never call the model can skip them.')
param grantAiRoles bool = true

var roleIds = {
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  kvSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  sbDataSender: '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
  sbDataReceiver: '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
  blobDataContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  searchIndexDataReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f'
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}
resource sb 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' existing = {
  name: serviceBusName
}
resource st 'Microsoft.Storage/storageAccounts@2023-01-01' existing = {
  name: storageName
}
resource aoai 'Microsoft.CognitiveServices/accounts@2023-05-01' existing = {
  name: openAiName
}
resource srch 'Microsoft.Search/searchServices@2023-11-01' existing = {
  name: searchName
}

resource raAcr 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, principalId, roleIds.acrPull)
  scope: acr
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.acrPull)
  }
}

resource raKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, principalId, roleIds.kvSecretsUser)
  scope: kv
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
  }
}

resource raSbSend 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(sb.id, principalId, roleIds.sbDataSender)
  scope: sb
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.sbDataSender)
  }
}

resource raSbRecv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(sb.id, principalId, roleIds.sbDataReceiver)
  scope: sb
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.sbDataReceiver)
  }
}

resource raBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(st.id, principalId, roleIds.blobDataContributor)
  scope: st
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.blobDataContributor)
  }
}

resource raAoai 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (grantAiRoles) {
  name: guid(aoai.id, principalId, roleIds.openAiUser)
  scope: aoai
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.openAiUser)
  }
}

resource raSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (grantAiRoles) {
  name: guid(srch.id, principalId, roleIds.searchIndexDataReader)
  scope: srch
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.searchIndexDataReader)
  }
}
