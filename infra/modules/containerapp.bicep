// One Azure Container App (business service, agent role or gateway).
// - port 8000, /health liveness + startup, /ready readiness
// - user-assigned identity for ACR pull, Key Vault references, Service Bus,
//   Blob, OpenAI and Search
// - secrets are Key Vault references only (no literal secret values)
// - scale: HTTP concurrency and/or KEDA azure-servicebus per consumed topic

param location string
param name string
param environmentId string
param image string
param acrLoginServer string
param identityId string
param identityClientId string
@description('Key Vault URI ending with "/".')
param keyVaultUri string
param external bool = false
param targetPort int = 8000
param minReplicas int = 1
param maxReplicas int = 3
param cpu string = '0.5'
param memory string = '1Gi'
@description('Shared env vars (array of { name, value }) computed in main.bicep.')
param commonEnv array
@description('Extra env vars for this app only (array of { name, value }).')
param extraEnv array = []
@description('Key Vault secret holding this app\'s DATABASE_URL, e.g. "appointment-db-url". Empty = no database.')
param databaseSecretName string = ''
@description('Topics this app consumes; one KEDA azure-servicebus rule per topic.')
param consumeTopics array = []
@description('Subscription name used by this app on every consumed topic.')
param subscriptionName string = name
param serviceBusNamespaceName string = ''
@description('HTTP concurrent requests per replica that triggers scale out. 0 = no HTTP rule.')
param httpConcurrency int = 0
@description('Optional ingress IP allow-list: array of { name, ipAddressRange, action: "Allow" }.')
param ipRestrictions array = []
param workspaceId string = ''
@description('Export platform metrics (Replicas, RestartCount, CPU, memory) to Log Analytics -> AzureMetrics.')
param exportMetrics bool = true
@description('Also reference the Key Vault secret "seed-user-password" (identity service in APP_ENV=prod).')
param includeSeedSecret bool = false
param tags object = {}

var baseSecrets = [
  {
    name: 'appinsights-cs'
    keyVaultUrl: '${keyVaultUri}secrets/appinsights-cs'
    identity: identityId
  }
  {
    name: 'jwt-secret'
    keyVaultUrl: '${keyVaultUri}secrets/jwt-secret'
    identity: identityId
  }
  {
    name: 'patient-ref-hmac-key'
    keyVaultUrl: '${keyVaultUri}secrets/patient-ref-hmac-key'
    identity: identityId
  }
]
var seedSecrets = includeSeedSecret ? [
  {
    name: 'seed-user-password'
    keyVaultUrl: '${keyVaultUri}secrets/seed-user-password'
    identity: identityId
  }
] : []
var dbSecrets = empty(databaseSecretName) ? [] : [
  {
    name: 'database-url'
    keyVaultUrl: '${keyVaultUri}secrets/${databaseSecretName}'
    identity: identityId
  }
]
var sbSecrets = empty(consumeTopics) ? [] : [
  {
    name: 'servicebus-listen-cs'
    keyVaultUrl: '${keyVaultUri}secrets/servicebus-listen-cs'
    identity: identityId
  }
]

var secretEnv = concat([
  {
    name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
    secretRef: 'appinsights-cs'
  }
  {
    name: 'JWT_SECRET'
    secretRef: 'jwt-secret'
  }
  {
    name: 'PATIENT_REF_HMAC_KEY'
    secretRef: 'patient-ref-hmac-key'
  }
], empty(databaseSecretName) ? [] : [
  {
    name: 'DATABASE_URL'
    secretRef: 'database-url'
  }
], includeSeedSecret ? [
  {
    name: 'SEED_USER_PASSWORD'
    secretRef: 'seed-user-password'
  }
] : [])

var identityEnv = [
  {
    name: 'SERVICE_NAME'
    value: name
  }
  {
    name: 'OTEL_SERVICE_NAME'
    value: name
  }
  {
    name: 'AZURE_CLIENT_ID'
    value: identityClientId
  }
]

var httpRules = httpConcurrency > 0 ? [
  {
    name: 'http-concurrency'
    http: {
      metadata: {
        concurrentRequests: string(httpConcurrency)
      }
    }
  }
] : []

var sbRules = [for t in consumeTopics: {
  name: 'sb-${t}'
  custom: {
    type: 'azure-servicebus'
    metadata: {
      topicName: t
      subscriptionName: subscriptionName
      messageCount: '20'
      namespace: serviceBusNamespaceName
    }
    auth: [
      {
        secretRef: 'servicebus-listen-cs'
        triggerParameter: 'connection'
      }
    ]
  }
}]

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  tags: union(tags, {
    'smarthospital-app': name
  })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    managedEnvironmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      maxInactiveRevisions: 5 // keep previous revisions for rollback
      ingress: {
        external: external
        targetPort: targetPort
        transport: 'auto'
        // internal apps are called as http://<app-name> inside the environment
        allowInsecure: !external
        ipSecurityRestrictions: empty(ipRestrictions) ? null : ipRestrictions
      }
      registries: [
        {
          server: acrLoginServer
          identity: identityId
        }
      ]
      secrets: concat(baseSecrets, seedSecrets, dbSecrets, sbSecrets)
    }
    template: {
      containers: [
        {
          name: name
          image: image
          resources: {
            cpu: json(cpu)
            memory: memory
          }
          env: concat(identityEnv, commonEnv, extraEnv, secretEnv)
          probes: [
            {
              type: 'Startup'
              httpGet: {
                path: '/health'
                port: targetPort
              }
              initialDelaySeconds: 5
              periodSeconds: 10
              failureThreshold: 10 // up to ~105 s to start (Container Apps allows 1-10)
            }
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: targetPort
              }
              periodSeconds: 15
              failureThreshold: 3
              timeoutSeconds: 3
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/ready'
                port: targetPort
              }
              periodSeconds: 10
              failureThreshold: 3
              timeoutSeconds: 5
            }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: concat(httpRules, sbRules)
      }
    }
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = if (exportMetrics && !empty(workspaceId)) {
  name: 'to-law'
  scope: app
  properties: {
    workspaceId: workspaceId
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

output id string = app.id
output name string = app.name
output fqdn string = app.properties.configuration.ingress.fqdn
output latestRevisionName string = app.properties.latestRevisionName
