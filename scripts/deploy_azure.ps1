<#
Deploy the Family Finance Agent to Azure.

  Azure OpenAI (chat + text-embedding-3-small deployments)
  Key Vault (RBAC)           - holds the Azure OpenAI key and the app password
  App Service (Linux, B1)    - runs Streamlit; a system-assigned managed identity reads the
                               secrets through Key Vault references, so no secret is stored
                               in app settings or code.

Prerequisites: Azure CLI installed and `az login` done.
Run from the project root:   powershell -ExecutionPolicy Bypass -File scripts\deploy_azure.ps1
Re-running is safe: existing resources are reused and the code is redeployed.
Tear everything down:        az group delete -n rg-family-finance --yes
#>
param(
    [string]$Location     = "eastus2",          # needs Azure OpenAI quota for both models
    [string]$ResourceGroup = "rg-family-finance",
    [string]$ChatModel    = "gpt-4.1",          # Azure model name; deployment gets the same name
    [string]$EmbedModel   = "text-embedding-3-small",
    [string]$AppSku       = "B1"
)
$ErrorActionPreference = "Stop"
function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Az { $out = & az @args; if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed" }; $out }

$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$sub = Az account show --query id -o tsv
$me  = Az ad signed-in-user show --query id -o tsv
# Short, stable suffix per subscription so names are globally unique but re-runs reuse them
$suffix = ($sub -replace '-', '').Substring(0, 6)
$aoai = "aoai-famfin-$suffix"; $kv = "kv-famfin-$suffix"; $plan = "plan-famfin"; $app = "famfin-agent-$suffix"

Step "Resource group $ResourceGroup ($Location)"
Az group create -n $ResourceGroup -l $Location -o none

Step "Azure OpenAI resource $aoai"
if (-not (az cognitiveservices account show -n $aoai -g $ResourceGroup 2>$null)) {
    Az cognitiveservices account create -n $aoai -g $ResourceGroup -l $Location --kind OpenAI --sku S0 --custom-domain $aoai --yes -o none
}
$endpoint = Az cognitiveservices account show -n $aoai -g $ResourceGroup --query properties.endpoint -o tsv

function Deploy-Model($model, $sku, $capacity) {
    $existing = az cognitiveservices account deployment show -n $aoai -g $ResourceGroup --deployment-name $model 2>$null
    if ($existing) { Write-Host "   $model already deployed"; return }
    $version = Az cognitiveservices account list-models -n $aoai -g $ResourceGroup `
        --query "[?name=='$model'] | sort_by(@, &version) | [-1].version" -o tsv
    if (-not $version) { throw "$model is not available in $Location - try another -Location" }
    Write-Host "   $model version $version ($sku, capacity $capacity)"
    Az cognitiveservices account deployment create -n $aoai -g $ResourceGroup --deployment-name $model `
        --model-name $model --model-version $version --model-format OpenAI `
        --sku-name $sku --sku-capacity $capacity -o none
}
Step "Model deployments"
Deploy-Model $ChatModel "GlobalStandard" 50
Deploy-Model $EmbedModel "GlobalStandard" 50

Step "Key Vault $kv (RBAC) + secrets"
if (-not (az keyvault show -n $kv -g $ResourceGroup 2>$null)) {
    Az keyvault create -n $kv -g $ResourceGroup -l $Location --enable-rbac-authorization true -o none
}
$kvId = Az keyvault show -n $kv -g $ResourceGroup --query id -o tsv
az role assignment create --assignee-object-id $me --assignee-principal-type User `
    --role "Key Vault Secrets Officer" --scope $kvId -o none 2>$null
$key = Az cognitiveservices account keys list -n $aoai -g $ResourceGroup --query key1 -o tsv
for ($i = 0; $i -lt 10; $i++) {   # role assignments take a minute to propagate
    az keyvault secret set --vault-name $kv -n azure-openai-api-key --value $key -o none 2>$null
    if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 15
}
if ($LASTEXITCODE -ne 0) { throw "Could not write to Key Vault (role not propagated yet?) - re-run the script" }
if (-not (az keyvault secret show --vault-name $kv -n app-password 2>$null)) {
    $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 16 | ForEach-Object { [char]$_ })
    Az keyvault secret set --vault-name $kv -n app-password --value $pw -o none
}

Step "App Service $app (Linux $AppSku, Python 3.11, managed identity)"
if (-not (az appservice plan show -n $plan -g $ResourceGroup 2>$null)) {
    Az appservice plan create -n $plan -g $ResourceGroup -l $Location --is-linux --sku $AppSku -o none
}
if (-not (az webapp show -n $app -g $ResourceGroup 2>$null)) {
    Az webapp create -n $app -g $ResourceGroup -p $plan --runtime "PYTHON:3.11" -o none
}
$principal = Az webapp identity assign -n $app -g $ResourceGroup --query principalId -o tsv
az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal `
    --role "Key Vault Secrets User" --scope $kvId -o none 2>$null

$kvUri = "https://$kv.vault.azure.net/secrets"
Az webapp config appsettings set -n $app -g $ResourceGroup -o none --settings `
    "AZURE_OPENAI_ENDPOINT=$endpoint" `
    "AZURE_OPENAI_API_KEY=@Microsoft.KeyVault(SecretUri=$kvUri/azure-openai-api-key)" `
    "APP_PASSWORD=@Microsoft.KeyVault(SecretUri=$kvUri/app-password)" `
    "AZURE_OPENAI_CHAT_DEPLOYMENTS=$ChatModel" `
    "AZURE_OPENAI_EMBED_DEPLOYMENT=$EmbedModel" `
    "SCM_DO_BUILD_DURING_DEPLOYMENT=true"
Az webapp config set -n $app -g $ResourceGroup -o none --web-sockets-enabled true --always-on true `
    --startup-file "python -m streamlit run app.py --server.port 8000 --server.address 0.0.0.0 --server.headless true"
Az webapp update -n $app -g $ResourceGroup --https-only true -o none

Step "Package + deploy code (the remote pip build takes a few minutes)"
& .venv\Scripts\python scripts\make_deploy_zip.py
if ($LASTEXITCODE -ne 0) { throw "packaging failed" }
Az webapp deploy -n $app -g $ResourceGroup --src-path build\family_finance_app.zip --type zip --timeout 1800000 -o none

Write-Host "`nDone." -ForegroundColor Green
Write-Host "URL:      https://$app.azurewebsites.net"
Write-Host "Password: az keyvault secret show --vault-name $kv -n app-password --query value -o tsv"
Write-Host "Logs:     az webapp log tail -n $app -g $ResourceGroup"
