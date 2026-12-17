// Storage account for documents and reports (Blob). Shared key access is
// disabled; services use the managed identity (Storage Blob Data Contributor).

param location string
param name string
param containers array = [
  'documents'
  'reports'
  'kb-sources'
]
param tags object = {}

resource st 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: name
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    supportsHttpsTrafficOnly: true
    accessTier: 'Hot'
  }
}

resource blob 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: st
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource cont 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = [for c in containers: {
  parent: blob
  name: c
  properties: {
    publicAccess: 'None'
  }
}]

output id string = st.id
output name string = st.name
output blobEndpoint string = st.properties.primaryEndpoints.blob
