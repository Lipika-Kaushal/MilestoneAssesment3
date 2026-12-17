// Standard availability tests (PDF Phase 11 step 6): the gateway /health
// endpoint and a synthetic slot search, each from three locations every
// 5 minutes. The "service down" alert in alerts.bicep fires when 2 locations fail.
//
// The slot search needs a bearer token. Mint a long-lived token for the
// read-only synthetic monitoring user (see availability/README.md) and pass it
// as syntheticToken; when empty, the slot-search test is not created.

param location string
param appInsightsId string
@description('APIM gateway URL, e.g. https://apim-smarthospxxxx.azure-api.net')
param gatewayUrl string
@secure()
@description('USER-SUPPLIED: bearer token of the synthetic-monitor user (role allowed to GET /v1/slots). Empty = skip the slot-search test.')
param syntheticToken string = ''
param slotSearchPath string = '/v1/slots?department=dermatology&limit=1'
param locations array = [
  'apac-sg-sin-azr' // Southeast Asia
  'apac-hk-hkn-azr' // East Asia
  'emea-nl-ams-azr' // West Europe
]
param frequencySeconds int = 300
param tags object = {}

var hiddenLink = {
  'hidden-link:${appInsightsId}': 'Resource'
}
var locationObjects = [for l in locations: {
  Id: l
}]

resource health 'Microsoft.Insights/webtests@2022-06-15' = {
  name: 'wt-gateway-health'
  location: location
  tags: union(tags, hiddenLink)
  kind: 'standard'
  properties: {
    SyntheticMonitorId: 'wt-gateway-health'
    Name: 'Gateway /health'
    Description: 'GET {gateway}/health through API Management'
    Enabled: true
    Frequency: frequencySeconds
    Timeout: 30
    Kind: 'standard'
    RetryEnabled: true
    Locations: locationObjects
    Request: {
      RequestUrl: '${gatewayUrl}/health'
      HttpVerb: 'GET'
      ParseDependentRequests: false
      Headers: [
        {
          key: 'x-correlation-id'
          value: 'synthetic-health'
        }
      ]
    }
    ValidationRules: {
      ExpectedHttpStatusCode: 200
      SSLCheck: true
      SSLCertRemainingLifetimeCheck: 7
    }
  }
}

resource slotSearch 'Microsoft.Insights/webtests@2022-06-15' = if (!empty(syntheticToken)) {
  name: 'wt-synthetic-slot-search'
  location: location
  tags: union(tags, hiddenLink)
  kind: 'standard'
  properties: {
    SyntheticMonitorId: 'wt-synthetic-slot-search'
    Name: 'Synthetic slot search'
    Description: 'GET {gateway}/v1/slots for dermatology with the synthetic-monitor token'
    Enabled: true
    Frequency: frequencySeconds
    Timeout: 30
    Kind: 'standard'
    RetryEnabled: true
    Locations: locationObjects
    Request: {
      RequestUrl: '${gatewayUrl}${slotSearchPath}'
      HttpVerb: 'GET'
      ParseDependentRequests: false
      Headers: [
        {
          key: 'Authorization'
          value: 'Bearer ${syntheticToken}'
        }
        {
          key: 'x-correlation-id'
          value: 'synthetic-slot-search'
        }
      ]
    }
    ValidationRules: {
      ExpectedHttpStatusCode: 200
      SSLCheck: true
      SSLCertRemainingLifetimeCheck: 7
    }
  }
}

output healthTestId string = health.id
output webTestIds array = empty(syntheticToken) ? [
  health.id
] : [
  health.id
  resourceId('Microsoft.Insights/webtests', 'wt-synthetic-slot-search')
]
