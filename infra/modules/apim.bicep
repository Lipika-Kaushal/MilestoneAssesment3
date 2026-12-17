// Azure API Management (Consumption) as the public entry point.
// - one API per route prefix from ../apim/api-routes.json, paths forwarded unchanged
// - global policy ../apim/policies/global-policy.xml (validate-jwt, rate limit,
//   size limit, x-correlation-id, CORS)
// - named value "jwt-secret" is a Key Vault reference (secret jwt-secret-b64)
// - requests logged to Application Insights with W3C trace propagation
//
// Backend modes (Consumption APIM has no VNet integration, so it cannot reach
// internal-only Container Apps ingress):
//   gateway (default): every API targets the gateway container app (the only
//                      externally reachable app); business services stay internal.
//   direct:            every API targets its owning service's external FQDN
//                      (requires servicesExternalIngress = true in main.bicep).

param location string
param name string
param publisherEmail string
param publisherName string = 'Smart Hospital Platform'
param keyVaultName string
param appInsightsName string
@allowed([
  'gateway'
  'direct'
])
param backendMode string = 'gateway'
@description('https://<gateway app fqdn> (used when backendMode = gateway).')
param gatewayBaseUrl string = ''
@description('Container Apps environment default domain (used when backendMode = direct).')
param environmentDefaultDomain string = ''
param corsAllowedOrigin string = '*'
param tags object = {}

var routeTable = loadJsonContent('../apim/api-routes.json')
var routes = routeTable.routes
var methods = routeTable.methods
var templates = [
  {
    key: 'root'
    url: '/'
    suffix: ''
  }
  {
    key: 'any'
    url: '/*'
    suffix: '/*'
  }
]

var operations = flatten(map(routes, r => flatten(map(methods, m => map(templates, t => {
  api: r.api
  name: toLower('${m}-${t.key}')
  method: m
  urlTemplate: t.url
  displayName: '${m} /${r.path}${t.suffix}'
})))))

var kvSecretsUserRoleId = '4633458b-17de-408a-b874-0445c86b69e6'

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource appi 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

resource apim 'Microsoft.ApiManagement/service@2023-05-01-preview' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Consumption'
    capacity: 0
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    publisherEmail: publisherEmail
    publisherName: publisherName
  }
}

resource apimKvRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, apim.id, kvSecretsUserRoleId)
  scope: kv
  properties: {
    principalId: apim.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', kvSecretsUserRoleId)
  }
}

resource nvJwt 'Microsoft.ApiManagement/service/namedValues@2023-05-01-preview' = {
  parent: apim
  name: 'jwt-secret'
  properties: {
    displayName: 'jwt-secret'
    secret: true
    keyVault: {
      secretIdentifier: '${kv.properties.vaultUri}secrets/jwt-secret-b64'
    }
  }
  dependsOn: [
    apimKvRole
  ]
}

resource nvCors 'Microsoft.ApiManagement/service/namedValues@2023-05-01-preview' = {
  parent: apim
  name: 'cors-allowed-origin'
  properties: {
    displayName: 'cors-allowed-origin'
    secret: false
    value: corsAllowedOrigin
  }
}

resource logger 'Microsoft.ApiManagement/service/loggers@2023-05-01-preview' = {
  parent: apim
  name: 'appi-logger'
  properties: {
    loggerType: 'applicationInsights'
    resourceId: appi.id
    credentials: {
      instrumentationKey: appi.properties.InstrumentationKey
    }
  }
}

resource diagnostics 'Microsoft.ApiManagement/service/diagnostics@2023-05-01-preview' = {
  parent: apim
  name: 'applicationinsights'
  properties: {
    loggerId: logger.id
    alwaysLog: 'allErrors'
    httpCorrelationProtocol: 'W3C'
    verbosity: 'information'
    logClientIp: true
    sampling: {
      samplingType: 'fixed'
      percentage: 100
    }
    // headers and bodies are NOT logged: they may carry tokens or personal data (PDF 7.12)
  }
}

resource globalPolicy 'Microsoft.ApiManagement/service/policies@2023-05-01-preview' = {
  parent: apim
  name: 'policy'
  properties: {
    format: 'rawxml'
    value: loadTextContent('../apim/policies/global-policy.xml')
  }
  dependsOn: [
    nvJwt
    nvCors
  ]
}

var healthBackend = backendMode == 'gateway' ? gatewayBaseUrl : 'https://${routeTable.health.service}.${environmentDefaultDomain}'

resource healthApi 'Microsoft.ApiManagement/service/apis@2023-05-01-preview' = {
  parent: apim
  name: routeTable.health.api
  properties: {
    displayName: 'health'
    path: routeTable.health.path
    protocols: [
      'https'
    ]
    serviceUrl: healthBackend
    subscriptionRequired: false
    apiType: 'http'
  }
}

resource healthOp 'Microsoft.ApiManagement/service/apis/operations@2023-05-01-preview' = {
  parent: healthApi
  name: 'get-health'
  properties: {
    displayName: 'GET /health'
    method: 'GET'
    urlTemplate: '/'
  }
}

resource apis 'Microsoft.ApiManagement/service/apis@2023-05-01-preview' = [for r in routes: {
  parent: apim
  name: r.api
  properties: {
    displayName: '${r.service}: /${r.path}'
    description: 'Routes /${r.path} to ${r.service}'
    path: r.path
    protocols: [
      'https'
    ]
    serviceUrl: backendMode == 'gateway' ? gatewayBaseUrl : 'https://${r.service}.${environmentDefaultDomain}'
    subscriptionRequired: false
    apiType: 'http'
  }
  dependsOn: [
    globalPolicy
  ]
}]

resource ops 'Microsoft.ApiManagement/service/apis/operations@2023-05-01-preview' = [for op in operations: {
  name: '${apim.name}/${op.api}/${op.name}'
  properties: {
    displayName: op.displayName
    method: op.method
    urlTemplate: op.urlTemplate
  }
  dependsOn: [
    apis
  ]
}]

output id string = apim.id
output name string = apim.name
output gatewayUrl string = apim.properties.gatewayUrl
output principalId string = apim.identity.principalId
