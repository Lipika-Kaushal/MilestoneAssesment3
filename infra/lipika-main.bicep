// =============================================================================
// Smart Hospital Platform - Lipika's lowest-cost Azure deployment (resource-group scope)
//
// REUSES (existing, never recreated): ACR, Key Vault, Log Analytics, Application
// Insights, user-assigned identity, Azure AI Foundry account + its gpt-5-nano and
// embedding deployments.
// CREATES (only what is missing): Container Apps environment (Consumption),
// PostgreSQL Flexible Server B1ms + 11 databases, least-privilege role
// assignments, Key Vault secrets, 15 container apps, action group + alerts.
//
// Idempotent: re-running updates in place. Deployed by infra/lipika-deploy.ps1
// (pass deployApps=false first, push images, then deployApps=true).
// Synthetic data only. No literal secrets in this file.
// =============================================================================
targetScope = 'resourceGroup'

param location string = 'eastus2'

// --- existing resources (names as created in the portal) ----------------------
param acrName string = 'lipikasmarthospital'
param keyVaultName string = 'lipika-smarthospital'
param workspaceName string = 'lipika-smarthospital'
param appInsightsName string = 'lipika-smarthospital'
param identityName string = 'lipika-smarthospital'
param aiAccountName string = 'lipika-smarthospital'
param chatDeployment string = 'gpt-5-nano'
param embedDeployment string = 'text-embedding-ada-002'
@description('Optional AI Search endpoint (Free tier). Empty = agents use the built-in keyword retriever.')
param searchEndpoint string = ''

// --- new resources -------------------------------------------------------------
param environmentName string = 'Lipika-SmartHospital'   // created in the portal; reused
param postgresName string = 'lipika-pg-smarthospital'
param pgAdminLogin string = 'lipikaadmin'
@secure()
param pgAdminPassword string
@description('Optional workstation IP for running migrations or psql. Empty = Azure services only.')
param pgClientIp string = ''

@description('Pass 2 switch: deploy the 15 container apps (images must already be in ACR).')
param deployApps bool = false
@description('Image tag in ACR, e.g. the git commit sha or v1.')
param imageTag string = 'v1'
@description('0 = scale to zero when idle (cheapest). Set 1 before a live demo.')
param minReplicas int = 0

// Secrets: written to Key Vault only when a value is passed (first deploy or rotation).
@secure()
param jwtSecret string = ''
@secure()
param patientRefHmacKey string = ''
@secure()
param seedUserPassword string = ''

@description('E-mail for alert notifications. Empty = no action group / alerts.')
param alertEmail string = ''

var tags = {
  project: 'smart-hospital'
  owner: 'lipika'
  data: 'synthetic'
}

// =============================================================================
// Existing resources
// =============================================================================
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}
resource law 'Microsoft.OperationalInsights/workspaces@2022-10-01' existing = {
  name: workspaceName
}
resource appi 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}
resource uami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: identityName
}
resource ai 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: aiAccountName
}

// =============================================================================
// Least-privilege roles for the shared app identity
// =============================================================================
var roleIds = {
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  kvSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
}

resource raAcr 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, uami.id, roleIds.acrPull)
  scope: acr
  properties: {
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.acrPull)
  }
}
resource raKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, uami.id, roleIds.kvSecretsUser)
  scope: kv
  properties: {
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
  }
}
resource raAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(ai.id, uami.id, roleIds.openAiUser)
  scope: ai
  properties: {
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.openAiUser)
  }
}

// =============================================================================
// PostgreSQL Flexible Server (Burstable B1ms, 32 GiB, no HA) - one DB per service
// =============================================================================
var databases = [
  'identity'
  'patient'
  'doctor_staff'
  'appointment'
  'emr'
  'lab'
  'pharmacy'
  'billing'
  'bed_ward'
  'notification'
  'orchestrator'
]

module pg 'modules/postgres.bicep' = {
  name: 'lipika-postgres'
  params: {
    location: location
    name: postgresName
    administratorLogin: pgAdminLogin
    administratorPassword: pgAdminPassword
    databases: databases
    workspaceId: law.id
    clientIp: pgClientIp
    tags: tags
  }
}

// =============================================================================
// Key Vault secrets (control-plane writes; values never stored in Git)
// =============================================================================
var pgPassEncoded = uriComponent(pgAdminPassword)
resource dbSecrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [for db in databases: {
  parent: kv
  name: 'db-${replace(db, '_', '-')}'
  properties: {
    value: 'postgresql://${pgAdminLogin}:${pgPassEncoded}@${pg.outputs.fqdn}/${db}?sslmode=require'
  }
}]
resource appiSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'appinsights-cs'
  properties: {
    value: appi.properties.ConnectionString
  }
}
resource jwtSecretRes 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(jwtSecret)) {
  parent: kv
  name: 'jwt-secret'
  properties: {
    value: jwtSecret
  }
}
resource hmacSecretRes 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(patientRefHmacKey)) {
  parent: kv
  name: 'patient-ref-hmac-key'
  properties: {
    value: patientRefHmacKey
  }
}
resource seedSecretRes 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(seedUserPassword)) {
  parent: kv
  name: 'seed-user-password'
  properties: {
    value: seedUserPassword
  }
}

// =============================================================================
// Container Apps environment (Consumption only: no base fee, scale to zero)
// =============================================================================
module cae 'modules/containerapps-env.bicep' = {
  name: 'lipika-cae'
  params: {
    location: location
    name: environmentName
    workspaceName: law.name
    tags: tags
  }
}

// =============================================================================
// Container apps
// =============================================================================
var p = 'lipika-ca-'
var apps = [
  { name: 'identity', image: 'identity', db: 'identity', role: '', min: minReplicas, max: 2, ext: false, seed: true }
  { name: 'patient', image: 'patient', db: 'patient', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'doctor-staff', image: 'doctor-staff', db: 'doctor-staff', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'appointment', image: 'appointment', db: 'appointment', role: '', min: minReplicas, max: 3, ext: false, seed: false }
  { name: 'emr', image: 'emr', db: 'emr', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'lab', image: 'lab', db: 'lab', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'pharmacy', image: 'pharmacy', db: 'pharmacy', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'billing', image: 'billing', db: 'billing', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'bed-ward', image: 'bed-ward', db: 'bed-ward', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'notification', image: 'notification', db: 'notification', role: '', min: minReplicas, max: 2, ext: false, seed: false }
  // The HTTP event broker keeps its queues in memory: exactly one replica, never zero.
  { name: 'event-broker', image: 'event-broker', db: '', role: '', min: 1, max: 1, ext: false, seed: false }
  { name: 'mcp-tools', image: 'agents', db: '', role: 'mcp', min: minReplicas, max: 2, ext: false, seed: false }
  { name: 'agents', image: 'agents', db: '', role: 'all', min: minReplicas, max: 3, ext: false, seed: false }
  { name: 'orchestrator', image: 'agents', db: 'orchestrator', role: 'orchestrator', min: minReplicas, max: 2, ext: false, seed: false }
  // Only public entry point (HTTPS). Serves the web UI and the /v1 API.
  { name: 'gateway', image: 'gateway', db: '', role: '', min: 1, max: 3, ext: true, seed: false }
]

var commonEnv = [
  { name: 'APP_ENV', value: 'prod' }
  { name: 'EVENT_BUS', value: 'http' }
  { name: 'LOG_LEVEL', value: 'INFO' }
  { name: 'BROKER_URL', value: 'http://${p}event-broker' }
  { name: 'IDENTITY_URL', value: 'http://${p}identity' }
  { name: 'PATIENT_URL', value: 'http://${p}patient' }
  { name: 'DOCTOR_STAFF_URL', value: 'http://${p}doctor-staff' }
  { name: 'APPOINTMENT_URL', value: 'http://${p}appointment' }
  { name: 'EMR_URL', value: 'http://${p}emr' }
  { name: 'LAB_URL', value: 'http://${p}lab' }
  { name: 'PHARMACY_URL', value: 'http://${p}pharmacy' }
  { name: 'BILLING_URL', value: 'http://${p}billing' }
  { name: 'BED_WARD_URL', value: 'http://${p}bed-ward' }
  { name: 'NOTIFICATION_URL', value: 'http://${p}notification' }
  { name: 'MCP_URL', value: 'http://${p}mcp-tools' }
  { name: 'ORCHESTRATOR_URL', value: 'http://${p}orchestrator' }
  { name: 'A2A_CONCIERGE_URL', value: 'http://${p}agents' }
  { name: 'A2A_TRIAGE_URL', value: 'http://${p}agents' }
  { name: 'A2A_CLINICAL_DOCS_URL', value: 'http://${p}agents' }
  { name: 'A2A_LAB_RESULTS_URL', value: 'http://${p}agents' }
  { name: 'A2A_PHARMACY_SAFETY_URL', value: 'http://${p}agents' }
  { name: 'A2A_BILLING_INSURANCE_URL', value: 'http://${p}agents' }
  { name: 'A2A_OPERATIONS_URL', value: 'http://${p}agents' }
]
var aiEnv = concat([
  { name: 'AOAI_ENDPOINT', value: 'https://${aiAccountName}.openai.azure.com/' }
  { name: 'CHAT_DEPLOYMENT', value: chatDeployment }
  { name: 'EMBED_DEPLOYMENT', value: embedDeployment }
  { name: 'MAX_TOKENS_PER_REQUEST', value: '2000' }
  { name: 'DAILY_TOKEN_BUDGET', value: '200000' }
], empty(searchEndpoint) ? [] : [
  { name: 'SEARCH_ENDPOINT', value: searchEndpoint }
  { name: 'SEARCH_INDEX', value: 'hospital-kb' }
])

module containerApps 'modules/containerapp.bicep' = [for a in apps: if (deployApps) {
  name: 'lipika-app-${a.name}'
  params: {
    location: location
    name: '${p}${a.name}'
    environmentId: cae.outputs.id
    image: '${acr.properties.loginServer}/${a.image}:${imageTag}'
    acrLoginServer: acr.properties.loginServer
    identityId: uami.id
    identityClientId: uami.properties.clientId
    keyVaultUri: kv.properties.vaultUri
    external: a.ext
    minReplicas: a.min
    maxReplicas: a.max
    cpu: '0.25'
    memory: '0.5Gi'
    commonEnv: commonEnv
    extraEnv: empty(a.role) ? [] : concat([
      { name: 'AGENT_ROLE', value: a.role }
    ], aiEnv)
    databaseSecretName: empty(a.db) ? '' : 'db-${a.db}'
    includeSeedSecret: a.seed
    httpConcurrency: 20
    workspaceId: law.id
    tags: tags
  }
  dependsOn: [
    raAcr
    raKv
    raAi
    dbSecrets
    appiSecret
  ]
}]

// =============================================================================
// Alerts (only when an e-mail is supplied)
// =============================================================================
module alerts 'modules/lipika-alerts.bicep' = if (deployApps && !empty(alertEmail)) {
  name: 'lipika-alerts'
  params: {
    alertEmail: alertEmail
    appInsightsId: appi.id
    postgresId: pg.outputs.id
    containerAppNames: [for a in apps: '${p}${a.name}']
    tags: tags
  }
  dependsOn: [
    containerApps
  ]
}

output environmentName string = cae.outputs.name
output environmentDomain string = cae.outputs.defaultDomain
output postgresFqdn string = pg.outputs.fqdn
output acrLoginServer string = acr.properties.loginServer
output gatewayUrl string = deployApps ? 'https://${p}gateway.${cae.outputs.defaultDomain}' : ''
output appNames array = [for a in apps: '${p}${a.name}']
