// =============================================================================
// Smart Hospital Platform - Azure infrastructure (resource-group scope)
// Synthetic data only. Deployed in two passes by deploy.ps1 / deploy.sh:
//   pass 1  deployApps=false : foundation (ACR, LAW, App Insights, CAE, Service
//           Bus, PostgreSQL, Key Vault, Storage, OpenAI, Search, identity, RBAC,
//           action group, budget)
//   (script seeds Key Vault secrets from env vars and runs `az acr build`)
//   pass 2  deployApps=true  : container apps (new revision per image tag), APIM,
//           availability tests, alert rules, workbooks
// =============================================================================

targetScope = 'resourceGroup'

@description('Environment name (dev, test, prod) - used in tags only; the RG name carries it.')
param env string = 'dev'
param location string = 'centralindia'
@description('Short unique suffix for globally unique names.')
@maxLength(8)
param suffix string = take(uniqueString(resourceGroup().id), 6)

@description('Pass 2 switch: deploy container apps, APIM, alerts, availability tests and workbooks.')
param deployApps bool = false
@description('Image tag (git commit sha) for every app image.')
param imageTag string = 'latest'

@secure()
@description('PostgreSQL administrator password (from env PG_ADMIN_PASSWORD, never from Git).')
param pgAdminPassword string
param pgAdminLogin string = 'pgadmin'
@description('Optional workstation IP allowed through the PostgreSQL firewall (for migrations/seeding).')
param pgClientIp string = ''

@description('USER-SUPPLIED: on-call e-mail(s) for the action group and budget.')
param alertEmails array
@secure()
@description('Optional USER-SUPPLIED Teams/Slack webhook URL for the action group.')
param alertWebhookUrl string = ''
@description('APIM publisher e-mail (defaults to the first alert e-mail).')
param apimPublisherEmail string = alertEmails[0]
param corsAllowedOrigin string = '*'
@allowed([
  'gateway'
  'direct'
])
@description('gateway: APIM -> gateway container app (only external app) -> internal services. direct: APIM -> each service (services get external ingress).')
param apimBackendMode string = 'gateway'

@description('One managed identity per container app instead of the shared id-smarthospital.')
param perServiceIdentities bool = false

// --- AI ---------------------------------------------------------------------
param aoaiLocation string = location
param chatDeploymentName string = 'chat'
param chatModelName string = 'gpt-4o-mini'
param chatModelVersion string = '2024-07-18'
param chatCapacity int = 30
param embedDeploymentName string = 'embed'
param embedModelName string = 'text-embedding-3-small'
param embedModelVersion string = '1'
param embedCapacity int = 30
param searchLocation string = location
param foundryProjectEndpoint string = ''
param foundryAgentId string = ''
param maxTokensPerRequest int = 2000
param dailyTokenBudget int = 200000
param approvalTimeoutMin int = 30
param logLevel string = 'INFO'
param agentMinReplicas int = 0

// --- Monitoring / cost ----------------------------------------------------------
param budgetAmount int = 100
@description('First day of a month (yyyy-MM-01); keep fixed between deployments.')
param budgetStartDate string = '2026-12-01'
@secure()
@description('Optional USER-SUPPLIED token for the synthetic slot-search availability test.')
param syntheticMonitorToken string = ''
param runbookBaseUrl string = 'monitoring/runbook.md'
param criticalAckTargetMinutes int = 15
param deployBudget bool = true

var tags = {
  project: 'smart-hospital'
  environment: env
  data: 'synthetic'
}

var names = {
  acr: 'acrsmarthosp${suffix}'
  law: 'law-smarthospital'
  appi: 'appi-smarthospital'
  cae: 'cae-smarthospital'
  sb: 'sb-smarthosp${suffix}'
  pg: 'pg-smarthosp${suffix}'
  kv: 'kv-smarthosp${suffix}'
  identity: 'id-smarthospital'
  apim: 'apim-smarthosp${suffix}'
  aoai: 'aoai-smarthosp${suffix}'
  search: 'srch-smarthosp${suffix}'
  storage: 'st${suffix}'
}

// --- Service Bus topology (subscription name = consumer service name) -----------
var topics = [
  {
    name: 'patient-events'
    subscriptions: [
      'billing-service'
      'emr-service'
      'notification-service'
    ]
  }
  {
    name: 'appointment-events'
    subscriptions: [
      'notification-service'
      'doctor-staff-service'
      'emr-service'
      'agents'
    ]
  }
  {
    name: 'emr-events'
    subscriptions: [
      'lab-service'
      'pharmacy-service'
      'billing-service'
      'agents'
    ]
  }
  {
    name: 'lab-events'
    subscriptions: [
      'emr-service'
      'notification-service'
      'billing-service'
      'agents'
    ]
  }
  {
    name: 'pharmacy-events'
    subscriptions: [
      'billing-service'
      'emr-service'
      'notification-service'
      'agents'
    ]
  }
  {
    name: 'bed-events'
    subscriptions: [
      'billing-service'
      'emr-service'
      'notification-service'
      'agents'
    ]
  }
  {
    name: 'billing-events'
    subscriptions: [
      'notification-service'
    ]
  }
]

// Topics the 'agents' subscription exists on (consumed by agent-orchestrator).
// Keep consistent with `topics` above and the per-service `consumes` lists below.
var agentTopics = [
  'appointment-events'
  'emr-events'
  'lab-events'
  'pharmacy-events'
  'bed-events'
]

// --- Apps ------------------------------------------------------------------------
// http = HTTP concurrency scale threshold (0 = none); consumers get KEDA
// azure-servicebus rules for every topic they subscribe to.
var businessServices = [
  {
    app: 'identity-service'
    image: 'identity'
    dockerfile: 'services/identity/Dockerfile'
    db: 'identity'
    http: 0
    min: 1
    max: 3
    consumes: []
  }
  {
    app: 'patient-service'
    image: 'patient'
    dockerfile: 'services/patient/Dockerfile'
    db: 'patient'
    http: 0
    min: 1
    max: 3
    consumes: []
  }
  {
    app: 'doctor-staff-service'
    image: 'doctor-staff'
    dockerfile: 'services/doctor_staff/Dockerfile'
    db: 'doctor_staff'
    http: 0
    min: 1
    max: 3
    consumes: [
      'appointment-events'
    ]
  }
  {
    app: 'appointment-service'
    image: 'appointment'
    dockerfile: 'services/appointment/Dockerfile'
    db: 'appointment'
    http: 50
    min: 1
    max: 5
    consumes: []
  }
  {
    app: 'emr-service'
    image: 'emr'
    dockerfile: 'services/emr/Dockerfile'
    db: 'emr'
    http: 0
    min: 1
    max: 3
    consumes: [
      'patient-events'
      'appointment-events'
      'lab-events'
      'pharmacy-events'
      'bed-events'
    ]
  }
  {
    app: 'lab-service'
    image: 'lab'
    dockerfile: 'services/lab/Dockerfile'
    db: 'lab'
    http: 0
    min: 1
    max: 3
    consumes: [
      'emr-events'
    ]
  }
  {
    app: 'pharmacy-service'
    image: 'pharmacy'
    dockerfile: 'services/pharmacy/Dockerfile'
    db: 'pharmacy'
    http: 0
    min: 1
    max: 3
    consumes: [
      'emr-events'
    ]
  }
  {
    app: 'billing-service'
    image: 'billing'
    dockerfile: 'services/billing/Dockerfile'
    db: 'billing'
    http: 0
    min: 1
    max: 3
    consumes: [
      'patient-events'
      'emr-events'
      'lab-events'
      'pharmacy-events'
      'bed-events'
    ]
  }
  {
    app: 'bed-ward-service'
    image: 'bed-ward'
    dockerfile: 'services/bed_ward/Dockerfile'
    db: 'bed_ward'
    http: 0
    min: 1
    max: 3
    consumes: []
  }
  {
    app: 'notification-service'
    image: 'notification'
    dockerfile: 'services/notification/Dockerfile'
    db: 'notification'
    http: 0
    min: 1
    max: 3
    consumes: [
      'patient-events'
      'appointment-events'
      'lab-events'
      'pharmacy-events'
      'bed-events'
      'billing-events'
    ]
  }
]

var agentApps = [
  {
    app: 'agent-orchestrator'
    role: 'orchestrator'
    min: 1
    max: 5
    subscriber: true
  }
  {
    app: 'mcp-tools'
    role: 'mcp'
    min: 1
    max: 5
    subscriber: false
  }
  {
    app: 'agent-concierge'
    role: 'concierge'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-triage'
    role: 'triage'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-clinical-docs'
    role: 'clinical_docs'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-lab-results'
    role: 'lab_results'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-pharmacy-safety'
    role: 'pharmacy_safety'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-billing-insurance'
    role: 'billing_insurance'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
  {
    app: 'agent-operations'
    role: 'operations'
    min: agentMinReplicas
    max: 3
    subscriber: false
  }
]

var businessAppDefs = [for s in businessServices: {
  app: s.app
  image: s.image
  dbSecret: '${replace(s.db, '_', '-')}-db-url' // Key Vault names allow only letters, digits and '-'
  consumes: s.consumes
  subscription: s.app
  http: s.http
  min: s.min
  max: s.max
  cpu: '0.5'
  memory: '1Gi'
  ai: false
  routed: true
  extraEnv: [
    {
      name: 'SUBSCRIPTION_NAME'
      value: s.app
    }
  ]
}]

var agentAppDefs = [for a in agentApps: {
  app: a.app
  image: 'agents'
  dbSecret: 'agents-db-url'
  consumes: a.subscriber ? agentTopics : []
  subscription: 'agents'
  http: 20
  min: a.min
  max: a.max
  cpu: '0.5'
  memory: '1Gi'
  ai: true
  routed: a.app == 'agent-orchestrator'
  extraEnv: [
    {
      name: 'AGENT_ROLE'
      value: a.role
    }
    {
      name: 'SUBSCRIPTION_NAME'
      value: 'agents'
    }
  ]
}]

var apps = concat(businessAppDefs, agentAppDefs)

var databases = concat(map(businessServices, s => s.db), [
  'agents'
])

// Build inputs for the script: image name -> Dockerfile (repo root is the build context).
var images = concat(map(businessServices, s => {
  image: s.image
  dockerfile: s.dockerfile
}), [
  {
    image: 'agents'
    dockerfile: 'agents/Dockerfile'
  }
  {
    image: 'gateway'
    dockerfile: 'services/gateway/Dockerfile'
  }
])

// =============================================================================
// Pass 1: foundation
// =============================================================================
module obs 'modules/observability.bicep' = {
  name: 'observability'
  params: {
    location: location
    workspaceName: names.law
    appInsightsName: names.appi
    tags: tags
  }
}

module acr 'modules/acr.bicep' = {
  name: 'acr'
  params: {
    location: location
    name: names.acr
    tags: tags
  }
}

module sb 'modules/servicebus.bicep' = {
  name: 'servicebus'
  params: {
    location: location
    name: names.sb
    topics: topics
    workspaceId: obs.outputs.workspaceId
    tags: tags
  }
}

module kv 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    location: location
    name: names.kv
    appInsightsName: obs.outputs.appInsightsName
    serviceBusNamespaceName: sb.outputs.name
    serviceBusListenRuleName: sb.outputs.listenRuleName
    workspaceId: obs.outputs.workspaceId
    tags: tags
  }
}

module pg 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    location: location
    name: names.pg
    administratorLogin: pgAdminLogin
    administratorPassword: pgAdminPassword
    databases: databases
    workspaceId: obs.outputs.workspaceId
    clientIp: pgClientIp
    tags: tags
  }
}

module st 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    location: location
    name: names.storage
    tags: tags
  }
}

module aoai 'modules/openai.bicep' = {
  name: 'openai'
  params: {
    location: aoaiLocation
    name: names.aoai
    workspaceId: obs.outputs.workspaceId
    chatDeploymentName: chatDeploymentName
    chatModelName: chatModelName
    chatModelVersion: chatModelVersion
    chatCapacity: chatCapacity
    embedDeploymentName: embedDeploymentName
    embedModelName: embedModelName
    embedModelVersion: embedModelVersion
    embedCapacity: embedCapacity
    tags: tags
  }
}

module search 'modules/search.bicep' = {
  name: 'search'
  params: {
    location: searchLocation
    name: names.search
    tags: tags
  }
}

module cae 'modules/containerapps-env.bicep' = {
  name: 'containerapps-env'
  params: {
    location: location
    name: names.cae
    workspaceName: obs.outputs.workspaceName
    tags: tags
  }
}

module sharedIdentity 'modules/identity.bicep' = {
  name: 'identity-shared'
  params: {
    location: location
    name: names.identity
    tags: tags
  }
}

module sharedRoles 'modules/roles.bicep' = {
  name: 'roles-shared'
  params: {
    principalId: sharedIdentity.outputs.principalId
    acrName: acr.outputs.name
    keyVaultName: kv.outputs.name
    serviceBusName: sb.outputs.name
    storageName: st.outputs.name
    openAiName: aoai.outputs.name
    searchName: search.outputs.name
    grantAiRoles: true
  }
}

module appIdentities 'modules/identity.bicep' = [for a in apps: if (perServiceIdentities) {
  name: 'identity-${a.app}'
  params: {
    location: location
    name: 'id-${a.app}'
    tags: tags
  }
}]

module appRoles 'modules/roles.bicep' = [for (a, i) in apps: if (perServiceIdentities) {
  name: 'roles-${a.app}'
  params: {
    principalId: appIdentities[i].outputs.principalId
    acrName: acr.outputs.name
    keyVaultName: kv.outputs.name
    serviceBusName: sb.outputs.name
    storageName: st.outputs.name
    openAiName: aoai.outputs.name
    searchName: search.outputs.name
    grantAiRoles: a.ai
  }
}]

module actionGroup '../monitoring/alerts/action-group.bicep' = {
  name: 'action-group'
  params: {
    alertEmails: alertEmails
    webhookUrl: alertWebhookUrl
    tags: tags
  }
}

module budget 'modules/budget.bicep' = if (deployBudget) {
  name: 'budget'
  params: {
    amount: budgetAmount
    startDate: budgetStartDate
    contactEmails: alertEmails
    actionGroupId: actionGroup.outputs.id
  }
}

// =============================================================================
// Pass 2: applications, gateway, monitoring
// =============================================================================
var commonEnv = [
  {
    name: 'LOG_LEVEL'
    value: logLevel
  }
  {
    name: 'ENVIRONMENT'
    value: env
  }
  {
    name: 'EVENT_BUS'
    value: 'servicebus'
  }
  {
    name: 'SERVICEBUS_NAMESPACE'
    value: sb.outputs.fullyQualifiedNamespace
  }
  {
    name: 'TOPIC_NAMES'
    value: join(map(topics, t => t.name), ',')
  }
  {
    name: 'JWT_ISSUER'
    value: 'smarthospital-identity'
  }
  {
    name: 'JWT_AUDIENCE'
    value: 'smarthospital'
  }
  {
    name: 'IDENTITY_URL'
    value: 'http://identity-service'
  }
  {
    name: 'PATIENT_URL'
    value: 'http://patient-service'
  }
  {
    name: 'DOCTOR_STAFF_URL'
    value: 'http://doctor-staff-service'
  }
  {
    name: 'APPOINTMENT_URL'
    value: 'http://appointment-service'
  }
  {
    name: 'EMR_URL'
    value: 'http://emr-service'
  }
  {
    name: 'LAB_URL'
    value: 'http://lab-service'
  }
  {
    name: 'PHARMACY_URL'
    value: 'http://pharmacy-service'
  }
  {
    name: 'BILLING_URL'
    value: 'http://billing-service'
  }
  {
    name: 'BED_WARD_URL'
    value: 'http://bed-ward-service'
  }
  {
    name: 'NOTIFICATION_URL'
    value: 'http://notification-service'
  }
  {
    name: 'MCP_URL'
    value: 'http://mcp-tools'
  }
  {
    name: 'ORCHESTRATOR_URL'
    value: 'http://agent-orchestrator'
  }
  {
    name: 'A2A_CONCIERGE_URL'
    value: 'http://agent-concierge'
  }
  {
    name: 'A2A_TRIAGE_URL'
    value: 'http://agent-triage'
  }
  {
    name: 'A2A_CLINICAL_DOCS_URL'
    value: 'http://agent-clinical-docs'
  }
  {
    name: 'A2A_LAB_RESULTS_URL'
    value: 'http://agent-lab-results'
  }
  {
    name: 'A2A_PHARMACY_SAFETY_URL'
    value: 'http://agent-pharmacy-safety'
  }
  {
    name: 'A2A_BILLING_INSURANCE_URL'
    value: 'http://agent-billing-insurance'
  }
  {
    name: 'A2A_OPERATIONS_URL'
    value: 'http://agent-operations'
  }
  {
    name: 'AOAI_ENDPOINT'
    value: aoai.outputs.endpoint
  }
  {
    name: 'CHAT_DEPLOYMENT'
    value: aoai.outputs.chatDeploymentName
  }
  {
    name: 'EMBED_DEPLOYMENT'
    value: aoai.outputs.embedDeploymentName
  }
  {
    name: 'SEARCH_ENDPOINT'
    value: search.outputs.endpoint
  }
  {
    name: 'SEARCH_INDEX'
    value: 'hospital-kb'
  }
  {
    name: 'FOUNDRY_PROJECT_ENDPOINT'
    value: foundryProjectEndpoint
  }
  {
    name: 'FOUNDRY_AGENT_ID'
    value: foundryAgentId
  }
  {
    name: 'MAX_TOKENS_PER_REQUEST'
    value: string(maxTokensPerRequest)
  }
  {
    name: 'DAILY_TOKEN_BUDGET'
    value: string(dailyTokenBudget)
  }
  {
    name: 'APPROVAL_TIMEOUT_MIN'
    value: string(approvalTimeoutMin)
  }
  {
    name: 'STORAGE_ACCOUNT_URL'
    value: st.outputs.blobEndpoint
  }
]

module containerApps 'modules/containerapp.bicep' = [for (a, i) in apps: if (deployApps) {
  name: 'app-${a.app}'
  params: {
    location: location
    name: a.app
    environmentId: cae.outputs.id
    image: '${acr.outputs.loginServer}/${a.image}:${imageTag}'
    acrLoginServer: acr.outputs.loginServer
    identityId: perServiceIdentities ? appIdentities[i].outputs.id : sharedIdentity.outputs.id
    identityClientId: perServiceIdentities ? appIdentities[i].outputs.clientId : sharedIdentity.outputs.clientId
    keyVaultUri: kv.outputs.uri
    // direct mode: APIM calls routed apps on their external FQDN; otherwise everything is internal
    external: apimBackendMode == 'direct' && a.routed
    minReplicas: a.min
    maxReplicas: a.max
    cpu: a.cpu
    memory: a.memory
    commonEnv: commonEnv
    extraEnv: a.extraEnv
    databaseSecretName: a.dbSecret
    consumeTopics: a.consumes
    subscriptionName: a.subscription
    serviceBusNamespaceName: sb.outputs.name
    httpConcurrency: a.http
    workspaceId: obs.outputs.workspaceId
    tags: tags
  }
  dependsOn: [
    sharedRoles
    appRoles
    pg
  ]
}]

// Gateway container app: the only externally reachable app in "gateway" mode
// (APIM Consumption cannot reach internal-only ingress). It forwards by the
// same route table to the internal services. Shared identity: it needs only
// AcrPull and Key Vault Secrets User.
module gatewayApp 'modules/containerapp.bicep' = if (deployApps && apimBackendMode == 'gateway') {
  name: 'app-gateway'
  params: {
    location: location
    name: 'gateway'
    environmentId: cae.outputs.id
    image: '${acr.outputs.loginServer}/gateway:${imageTag}'
    acrLoginServer: acr.outputs.loginServer
    identityId: sharedIdentity.outputs.id
    identityClientId: sharedIdentity.outputs.clientId
    keyVaultUri: kv.outputs.uri
    external: true
    minReplicas: 1
    maxReplicas: 5
    cpu: '0.5'
    memory: '1Gi'
    commonEnv: commonEnv
    extraEnv: []
    httpConcurrency: 50
    workspaceId: obs.outputs.workspaceId
    tags: tags
  }
  dependsOn: [
    sharedRoles
  ]
}

module apim 'modules/apim.bicep' = if (deployApps) {
  name: 'apim'
  params: {
    location: location
    name: names.apim
    publisherEmail: apimPublisherEmail
    keyVaultName: kv.outputs.name
    appInsightsName: obs.outputs.appInsightsName
    backendMode: apimBackendMode
    gatewayBaseUrl: apimBackendMode == 'gateway' ? 'https://${gatewayApp.outputs.fqdn}' : ''
    environmentDefaultDomain: cae.outputs.defaultDomain
    corsAllowedOrigin: corsAllowedOrigin
    tags: tags
  }
}

module webtests '../monitoring/availability/webtests.bicep' = if (deployApps) {
  name: 'availability-tests'
  params: {
    location: location
    appInsightsId: obs.outputs.appInsightsId
    gatewayUrl: apim.outputs.gatewayUrl
    syntheticToken: syntheticMonitorToken
    tags: tags
  }
}

var allAppNames = concat(map(apps, a => a.app), apimBackendMode == 'gateway' ? [
  'gateway'
] : [])
var alwaysOnNames = concat(map(filter(apps, a => a.min >= 1), a => a.app), apimBackendMode == 'gateway' ? [
  'gateway'
] : [])

module alerts '../monitoring/alerts/alerts.bicep' = if (deployApps) {
  name: 'alerts'
  params: {
    location: location
    workspaceId: obs.outputs.workspaceId
    appInsightsId: obs.outputs.appInsightsId
    actionGroupId: actionGroup.outputs.id
    serviceBusName: sb.outputs.name
    postgresName: pg.outputs.name
    containerAppNames: allAppNames
    alwaysOnAppNames: alwaysOnNames
    webTestIds: webtests.outputs.webTestIds
    runbookBaseUrl: runbookBaseUrl
    criticalAckTargetMinutes: criticalAckTargetMinutes
    dailyTokenBudgetPerAgent: dailyTokenBudget
    tags: tags
  }
  dependsOn: [
    containerApps
    gatewayApp
  ]
}

module workbooks '../monitoring/workbooks/workbooks.bicep' = if (deployApps) {
  name: 'workbooks'
  params: {
    location: location
    workspaceId: obs.outputs.workspaceId
    tags: tags
  }
}

module queryPack '../monitoring/queries/querypack.bicep' = if (deployApps) {
  name: 'query-pack'
  params: {
    location: location
    tags: tags
  }
}

// =============================================================================
// Outputs (consumed by deploy.ps1 / deploy.sh)
// =============================================================================
output resourceGroupName string = resourceGroup().name
output acrName string = acr.outputs.name
output acrLoginServer string = acr.outputs.loginServer
output keyVaultName string = kv.outputs.name
output keyVaultUri string = kv.outputs.uri
output postgresName string = pg.outputs.name
output postgresFqdn string = pg.outputs.fqdn
output postgresAdmin string = pg.outputs.administratorLogin
output databases array = databases
output serviceBusNamespace string = sb.outputs.fullyQualifiedNamespace
output appInsightsName string = obs.outputs.appInsightsName
output workspaceId string = obs.outputs.workspaceId
output environmentName string = cae.outputs.name
output identityClientId string = sharedIdentity.outputs.clientId
output appNames array = allAppNames
output images array = images
output appImages array = concat(map(apps, a => {
  app: a.app
  image: a.image
}), apimBackendMode == 'gateway' ? [
  {
    app: 'gateway'
    image: 'gateway'
  }
] : [])
output apimName string = names.apim
output gatewayUrl string = deployApps ? apim.outputs.gatewayUrl : ''
