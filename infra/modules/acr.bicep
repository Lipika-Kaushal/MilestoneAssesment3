// Azure Container Registry. Admin user disabled: Container Apps pull with the
// user-assigned identity (AcrPull), CI pushes with `az acr build` under OIDC.

param location string
param name string
@allowed([
  'Basic'
  'Standard'
  'Premium'
])
param sku string = 'Basic'
param tags object = {}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: sku
  }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

output id string = acr.id
output name string = acr.name
output loginServer string = acr.properties.loginServer
