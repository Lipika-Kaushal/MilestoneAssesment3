<#
.SYNOPSIS
  Repeatable, low-cost deployment of the Smart Hospital Platform for Lipika.

.DESCRIPTION
  1. what-if + confirm, then pass 1 (Container Apps environment, PostgreSQL B1ms, roles, Key Vault secrets)
  2. build and push the 13 images to ACR with a version tag (never only "latest")
  3. what-if + confirm, then pass 2 (15 container apps, alerts)
  4. smoke test the public gateway
  Re-running updates resources in place; nothing is duplicated. Secrets are prompted, never stored.

.EXAMPLE
  .\infra\lipika-deploy.ps1 -InitSecrets -AlertEmail you@example.com   # first run
  .\infra\lipika-deploy.ps1 -SkipImages                                  # infra/config change only
  .\infra\lipika-deploy.ps1 -WhatIfOnly                                  # preview, changes nothing
  .\infra\lipika-deploy.ps1 -MinReplicas 1                               # keep apps warm for a demo
#>
param(
  [string]$ResourceGroup = "Sample",
  [string]$Location = "eastus2",
  [string]$Acr = "lipikasmarthospital",
  [string]$Tag = ("v" + (Get-Date -Format "yyyyMMddHHmm")),
  [string]$AlertEmail = "",
  [int]$MinReplicas = 0,
  [switch]$InitSecrets,
  [switch]$SkipImages,
  [switch]$WhatIfOnly,
  [switch]$Yes
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$template = Join-Path $PSScriptRoot "lipika-main.bicep"

function Read-Plain([string]$prompt) {
  $s = Read-Host $prompt -AsSecureString
  [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
function New-RandomSecret { $b = New-Object byte[] 48; (New-Object Security.Cryptography.RNGCryptoServiceProvider).GetBytes($b); [Convert]::ToBase64String($b) }
function Confirm-Step([string]$msg) {
  if ($Yes) { return }
  if ((Read-Host "$msg (y/n)") -ne "y") { Write-Host "Stopped. Nothing further was changed."; exit 0 }
}
function Invoke-Deployment([bool]$apps, [string]$name) {
  # Secure values go through a temp parameter file (not the command line) and are deleted afterwards.
  $pf = Join-Path $env:TEMP ("lipika-params-" + [guid]::NewGuid() + ".json")
  $params = @{
    location = @{ value = $Location }; deployApps = @{ value = $apps }; imageTag = @{ value = $Tag }
    minReplicas = @{ value = $MinReplicas }; alertEmail = @{ value = $AlertEmail }
    pgAdminPassword = @{ value = $script:pgPass }
  }
  if ($InitSecrets) {
    $params.jwtSecret = @{ value = $script:jwt }; $params.patientRefHmacKey = @{ value = $script:hmac }
    $params.seedUserPassword = @{ value = $script:seed }
  }
  @{ '$schema' = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#"; contentVersion = "1.0.0.0"; parameters = $params } |
    ConvertTo-Json -Depth 5 | Set-Content -Path $pf -Encoding utf8
  try {
    Write-Host "`n--- what-if: $name ---" -ForegroundColor Cyan
    az deployment group what-if -g $ResourceGroup -n $name -f $template -p "@$pf" --result-format ResourceIdOnly
    if ($LASTEXITCODE -ne 0) { throw "what-if failed" }
    if ($WhatIfOnly) { return }
    Confirm-Step "Apply '$name'?"
    az deployment group create -g $ResourceGroup -n $name -f $template -p "@$pf" -o none
    if ($LASTEXITCODE -ne 0) { throw "deployment $name failed" }
  } finally { Remove-Item $pf -Force -ErrorAction SilentlyContinue }
}

Write-Host "Subscription: $(az account show --query name -o tsv)   Resource group: $ResourceGroup   Tag: $Tag"
$script:pgPass = Read-Plain "PostgreSQL admin password (min 8 chars, upper/lower/digit)"
if ($InitSecrets) {
  $script:jwt = New-RandomSecret; $script:hmac = New-RandomSecret
  $script:seed = Read-Plain "Password for the synthetic demo users (SEED_USER_PASSWORD)"
}

# ---- Pass 1: foundation --------------------------------------------------------
Invoke-Deployment $false "lipika-foundation"
if ($WhatIfOnly) { Write-Host "`nwhat-if only: nothing changed."; exit 0 }

# ---- Images --------------------------------------------------------------------
if (-not $SkipImages) {
  $images = [ordered]@{
    "gateway" = "services/gateway/Dockerfile"; "identity" = "services/identity/Dockerfile"; "patient" = "services/patient/Dockerfile"
    "doctor-staff" = "services/doctor_staff/Dockerfile"; "appointment" = "services/appointment/Dockerfile"; "emr" = "services/emr/Dockerfile"
    "lab" = "services/lab/Dockerfile"; "pharmacy" = "services/pharmacy/Dockerfile"; "billing" = "services/billing/Dockerfile"
    "bed-ward" = "services/bed_ward/Dockerfile"; "notification" = "services/notification/Dockerfile"
    "event-broker" = "services/event_broker/Dockerfile"; "agents" = "agents/Dockerfile"
  }
  az acr login -n $Acr | Out-Null
  $server = "$Acr.azurecr.io"
  Push-Location $root
  try {
    foreach ($i in $images.GetEnumerator()) {
      Write-Host "build + push $($i.Key):$Tag" -ForegroundColor Cyan
      docker build -f $i.Value -t "$server/$($i.Key):$Tag" .
      if ($LASTEXITCODE -ne 0) { throw "docker build failed for $($i.Key)" }
      docker push "$server/$($i.Key):$Tag"
      if ($LASTEXITCODE -ne 0) { throw "docker push failed for $($i.Key)" }
    }
  } finally { Pop-Location }
}

# ---- Pass 2: apps --------------------------------------------------------------
Invoke-Deployment $true "lipika-apps"
$script:pgPass = $null; $script:jwt = $null; $script:hmac = $null; $script:seed = $null

# ---- Smoke test ----------------------------------------------------------------
$fqdn = az containerapp show -g $ResourceGroup -n lipika-ca-gateway --query properties.configuration.ingress.fqdn -o tsv
$url = "https://$fqdn"
Write-Host "`nGateway: $url" -ForegroundColor Green
foreach ($path in "/health", "/ready", "/") {
  $ok = $false
  for ($try = 1; $try -le 12 -and -not $ok; $try++) {
    try { $r = Invoke-WebRequest -Uri "$url$path" -UseBasicParsing -TimeoutSec 30; $ok = $r.StatusCode -eq 200 } catch { Start-Sleep 10 }
  }
  Write-Host ("  {0,-8} {1}" -f $path, $(if ($ok) { "OK" } else { "FAILED (check: az containerapp logs show -g $ResourceGroup -n lipika-ca-gateway)" }))
}
Write-Host "Full API smoke test:  python scripts/smoke_test.py --base-url $url"
