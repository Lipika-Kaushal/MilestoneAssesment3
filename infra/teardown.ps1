<#
.SYNOPSIS
  Deletes the Smart Hospital resource group (all resources, all synthetic data).

.DESCRIPTION
  Asks for confirmation unless -Force is given. With -Purge it also purges the
  soft-deleted Key Vault, API Management instance and Azure OpenAI account so the
  same names can be reused immediately (otherwise they stay reserved for the
  soft-delete retention period). Purging cannot be undone.

.EXAMPLE
  ./infra/teardown.ps1 -Env dev
.EXAMPLE
  ./infra/teardown.ps1 -Env dev -Purge -Force
#>
[CmdletBinding()]
param(
    [string]$Env = "dev",
    [string]$ResourceGroup = "",
    [switch]$Purge,
    [switch]$Force,
    [switch]$NoWait
)

$ErrorActionPreference = "Stop"
if (-not $ResourceGroup) { $ResourceGroup = "rg-smarthospital-$Env" }

$exists = (& az group exists -n $ResourceGroup).Trim()
if ($exists -ne "true") {
    Write-Host "Resource group $ResourceGroup does not exist - nothing to delete."
    exit 0
}

$location = (& az group show -n $ResourceGroup --query location -o tsv).Trim()
$kvNames = @(& az keyvault list -g $ResourceGroup --query "[].name" -o tsv)
$apimNames = @(& az apim list -g $ResourceGroup --query "[].name" -o tsv 2>$null)
$aoaiNames = @(& az cognitiveservices account list -g $ResourceGroup --query "[].name" -o tsv)

Write-Host "This deletes resource group '$ResourceGroup' ($location) and everything in it:"
& az resource list -g $ResourceGroup --query "[].{name:name, type:type}" -o table
if ($Purge) {
    Write-Host "`n-Purge: soft-deleted Key Vault(s) [$($kvNames -join ', ')], APIM [$($apimNames -join ', ')] and OpenAI [$($aoaiNames -join ', ')] will be purged permanently."
}

if (-not $Force) {
    $answer = Read-Host "Type the resource group name to confirm"
    if ($answer -ne $ResourceGroup) { Write-Host "Cancelled."; exit 1 }
}

if ($NoWait -and -not $Purge) {
    & az group delete -n $ResourceGroup --yes --no-wait
    Write-Host "Deletion of $ResourceGroup started (no-wait)."
    exit 0
}

Write-Host "Deleting $ResourceGroup (this takes several minutes)..."
& az group delete -n $ResourceGroup --yes
if ($LASTEXITCODE -ne 0) { throw "az group delete failed" }

if ($Purge) {
    foreach ($kv in $kvNames) {
        if ($kv) { Write-Host "Purging Key Vault $kv"; & az keyvault purge -n $kv --location $location }
    }
    foreach ($ap in $apimNames) {
        if ($ap) { Write-Host "Purging API Management $ap"; & az apim deletedservice purge --service-name $ap --location $location }
    }
    foreach ($ai in $aoaiNames) {
        if ($ai) { Write-Host "Purging Azure OpenAI $ai"; & az cognitiveservices account purge -n $ai -g $ResourceGroup -l $location }
    }
}

Write-Host "Teardown complete."
