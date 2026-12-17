<#
.SYNOPSIS
  Deploys the Smart Hospital Platform to Azure (synthetic data only).

.DESCRIPTION
  1. Creates the resource group rg-smarthospital-<env>.
  2. Pass 1 Bicep deployment (deployApps=false): foundation resources.
  3. Seeds Key Vault secrets from environment variables (never from Git):
       JWT_SECRET, PATIENT_REF_HMAC_KEY, PG_ADMIN_PASSWORD
     If a variable is not set, the existing Key Vault value is reused; on the first
     deployment a random value is generated and stored only in Key Vault.
  4. Builds every image with `az acr build` (repo root as context), tagged with the git sha.
  5. Pass 2 Bicep deployment (deployApps=true): container apps (new revision with the new
     image tag), APIM, availability tests, alert rules, query pack and workbooks.

  Optional environment variables:
    ALERT_EMAIL              on-call e-mail (overrides alertEmails in main.parameters.json)
    ALERT_WEBHOOK_URL        Teams/Slack webhook for the action group
    SYNTHETIC_MONITOR_TOKEN  bearer token for the synthetic slot-search availability test
    PG_CLIENT_IP             your public IP, opened on the PostgreSQL firewall for migrations

.EXAMPLE
  $env:ALERT_EMAIL = "me@example.com"; ./infra/deploy.ps1 -Env dev
.EXAMPLE
  ./infra/deploy.ps1 -Env dev -SkipInfra -Images appointment,agents   # rebuild + roll two images
#>
[CmdletBinding()]
param(
    [string]$Env = "dev",
    [string]$Location = "centralindia",
    [string]$ResourceGroup = "",
    [string]$ImageTag = "",
    [string[]]$Images = @(),
    [switch]$SkipInfra,
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$InfraDir = $PSScriptRoot
$RepoRoot = Split-Path $InfraDir -Parent
if (-not $ResourceGroup) { $ResourceGroup = "rg-smarthospital-$Env" }
if (-not $ImageTag) { $ImageTag = (git -C $RepoRoot rev-parse HEAD).Trim() }

function Write-Step([string]$msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

function Invoke-Az {
    # Runs az and throws on a non-zero exit code.
    $out = & az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed with exit code $LASTEXITCODE" }
    return $out
}

function Invoke-AzJson {
    $out = Invoke-Az @args
    return (($out -join "`n") | ConvertFrom-Json)
}

function New-RandomSecret([int]$bytes = 48) {
    $buf = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
    return [Convert]::ToBase64String($buf)
}

function Get-KvSecret([string]$vault, [string]$name) {
    if (-not $vault) { return "" }
    $v = & az keyvault secret show --vault-name $vault -n $name --query value -o tsv 2>$null
    if ($LASTEXITCODE -ne 0) { return "" }
    return "$v".Trim()
}

function Set-KvSecret([string]$vault, [string]$name, [string]$value) {
    # RBAC propagation after the role assignment can take a minute or two: retry.
    for ($i = 1; $i -le 12; $i++) {
        & az keyvault secret set --vault-name $vault -n $name --value $value --only-show-errors --output none 2>$null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Seconds 15
    }
    throw "Could not write secret '$name' to Key Vault '$vault'."
}

function Resolve-Secret([string]$envName, [string]$vault, [string]$kvName, [scriptblock]$generator) {
    $v = [Environment]::GetEnvironmentVariable($envName)
    if ($v) { return $v }
    $v = Get-KvSecret $vault $kvName
    if ($v) { Write-Host "  $envName not set - reusing the value already in Key Vault ($kvName)"; return $v }
    Write-Warning "$envName not set and not in Key Vault - generating a random value (stored only in Key Vault)."
    return & $generator
}

$script:TempParamsFile = $null
try {
    Write-Step "Checking Azure CLI login"
    $account = Invoke-AzJson account show --query "{name:name, id:id}" -o json
    Write-Host "  Subscription: $($account.name) ($($account.id))"
    Write-Host "  Resource group: $ResourceGroup   Location: $Location   Image tag: $ImageTag"

    $deployName1 = "smarthospital-foundation"
    $deployName2 = "smarthospital-apps"

    if (-not $SkipInfra) {
        Write-Step "Creating resource group"
        Invoke-Az group create -n $ResourceGroup -l $Location --tags project=smart-hospital environment=$Env data=synthetic --output none

        # Reuse existing secrets when the vault already exists (idempotent redeploys).
        $existingKv = (& az keyvault list -g $ResourceGroup --query "[?starts_with(name,'kv-smarthosp')].name | [0]" -o tsv 2>$null)
        $existingKv = "$existingKv".Trim()

        $pgPassword = Resolve-Secret "PG_ADMIN_PASSWORD" $existingKv "pg-admin-password" { "Pg1!" + (New-RandomSecret 24) }
        $jwtSecret = Resolve-Secret "JWT_SECRET" $existingKv "jwt-secret" { New-RandomSecret 48 }
        $hmacKey = Resolve-Secret "PATIENT_REF_HMAC_KEY" $existingKv "patient-ref-hmac-key" { New-RandomSecret 32 }

        # Secure / per-run parameters go through a temp file (not the command line).
        $secureParams = @{
            pgAdminPassword       = @{ value = $pgPassword }
            syntheticMonitorToken = @{ value = "$env:SYNTHETIC_MONITOR_TOKEN" }
            alertWebhookUrl       = @{ value = "$env:ALERT_WEBHOOK_URL" }
            pgClientIp            = @{ value = "$env:PG_CLIENT_IP" }
            env                   = @{ value = $Env }
            location              = @{ value = $Location }
            imageTag              = @{ value = $ImageTag }
        }
        if ($env:ALERT_EMAIL) { $secureParams["alertEmails"] = @{ value = @($env:ALERT_EMAIL) } }
        $tmpParams = Join-Path ([IO.Path]::GetTempPath()) ("sh-params-" + [guid]::NewGuid().ToString("N") + ".json")
        @{
            '$schema'      = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#"
            contentVersion = "1.0.0.0"
            parameters     = $secureParams
        } | ConvertTo-Json -Depth 5 | ForEach-Object { [IO.File]::WriteAllText($tmpParams, $_, (New-Object System.Text.UTF8Encoding($false))) }
        $script:TempParamsFile = $tmpParams

        Write-Step "Pass 1: foundation (ACR, LAW, App Insights, CAE, Service Bus, PostgreSQL, Key Vault, Storage, OpenAI, Search, identity, RBAC)"
        Invoke-Az deployment group create -g $ResourceGroup -n $deployName1 `
            -f (Join-Path $InfraDir "main.bicep") `
            -p "@$(Join-Path $InfraDir 'main.parameters.json')" -p "@$tmpParams" -p deployApps=false `
            --only-show-errors --output none

        $outputs = Invoke-AzJson deployment group show -g $ResourceGroup -n $deployName1 --query properties.outputs -o json
        $kvName = $outputs.keyVaultName.value
        $pgFqdn = $outputs.postgresFqdn.value
        $pgAdmin = $outputs.postgresAdmin.value

        Write-Step "Seeding Key Vault '$kvName' from environment variables"
        $me = (& az ad signed-in-user show --query id -o tsv 2>$null)
        $principalType = "User"
        if (-not $me) {
            # running as a service principal
            $spId = (Invoke-Az account show --query user.name -o tsv).Trim()
            $me = (Invoke-Az ad sp show --id $spId --query id -o tsv).Trim()
            $principalType = "ServicePrincipal"
        }
        $kvId = (Invoke-Az keyvault show -n $kvName --query id -o tsv).Trim()
        & az role assignment create --assignee-object-id "$me".Trim() --assignee-principal-type $principalType `
            --role "Key Vault Secrets Officer" --scope $kvId --only-show-errors --output none 2>$null

        $jwtB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($jwtSecret))
        Set-KvSecret $kvName "jwt-secret" $jwtSecret
        Set-KvSecret $kvName "jwt-secret-b64" $jwtB64      # APIM named value jwt-secret (validate-jwt wants base64)
        Set-KvSecret $kvName "patient-ref-hmac-key" $hmacKey
        Set-KvSecret $kvName "pg-admin-password" $pgPassword
        $pgPwdEnc = [Uri]::EscapeDataString($pgPassword)
        foreach ($db in $outputs.databases.value) {
            $secretName = ($db -replace "_", "-") + "-db-url"
            $url = "postgresql://$($pgAdmin):$pgPwdEnc@$($pgFqdn):5432/$($db)?sslmode=require"
            Set-KvSecret $kvName $secretName $url
            Write-Host "  $secretName"
        }
        Write-Host "  jwt-secret, jwt-secret-b64, patient-ref-hmac-key, pg-admin-password"
    }
    else {
        $outputs = Invoke-AzJson deployment group show -g $ResourceGroup -n $deployName1 --query properties.outputs -o json
    }

    $acrName = $outputs.acrName.value
    $acrServer = $outputs.acrLoginServer.value

    if (-not $SkipBuild) {
        Write-Step "Building images in ACR '$acrName' (tag $ImageTag)"
        foreach ($img in $outputs.images.value) {
            if ($Images.Count -gt 0 -and -not ($Images -contains $img.image)) { continue }
            $dockerfile = Join-Path $RepoRoot $img.dockerfile
            if (-not (Test-Path $dockerfile)) {
                Write-Warning "Skipping image '$($img.image)': $($img.dockerfile) not found."
                continue
            }
            Write-Host "  az acr build $($img.image):$ImageTag  (-f $($img.dockerfile))"
            Invoke-Az acr build -r $acrName -t "$($img.image):$ImageTag" -t "$($img.image):latest" `
                -f $img.dockerfile $RepoRoot --only-show-errors --output none
        }
    }

    if (-not $SkipInfra) {
        Write-Step "Pass 2: container apps (new revisions), APIM, availability tests, alerts, query pack, workbooks"
        Invoke-Az deployment group create -g $ResourceGroup -n $deployName2 `
            -f (Join-Path $InfraDir "main.bicep") `
            -p "@$(Join-Path $InfraDir 'main.parameters.json')" -p "@$tmpParams" -p deployApps=true `
            --only-show-errors --output none
        $gatewayUrl = (Invoke-Az deployment group show -g $ResourceGroup -n $deployName2 --query properties.outputs.gatewayUrl.value -o tsv).Trim()
    }
    else {
        Write-Step "Updating container apps to image tag $ImageTag (new revision each)"
        foreach ($a in $outputs.appImages.value) {
            if ($Images.Count -gt 0 -and -not ($Images -contains $a.image)) { continue }
            Write-Host "  $($a.app) -> $acrServer/$($a.image):$ImageTag"
            Invoke-Az containerapp update -g $ResourceGroup -n $a.app --image "$acrServer/$($a.image):$ImageTag" --only-show-errors --output none
        }
        $gatewayUrl = (Invoke-Az apim show -g $ResourceGroup -n $outputs.apimName.value --query gatewayUrl -o tsv).Trim()
    }
}
finally {
    # the temp parameter file holds the PostgreSQL password: always delete it
    if ($script:TempParamsFile -and (Test-Path $script:TempParamsFile)) { Remove-Item $script:TempParamsFile -Force }
}

Write-Step "Done"
Write-Host "  Gateway (APIM): $gatewayUrl"
Write-Host "  Smoke test:     python scripts/smoke_test.py --base-url $gatewayUrl"
