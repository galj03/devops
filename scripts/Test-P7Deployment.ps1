param(
    [Parameter(Mandatory = $true)][ValidateSet("staging", "production")][string]$Environment,
    [switch]$AllowClusterOperations
)
$ErrorActionPreference = "Stop"
if (-not $AllowClusterOperations) { throw "Live verification requires -AllowClusterOperations." }
$root = Split-Path $PSScriptRoot -Parent
$desired = Get-Content "$root\deploy\environments\$Environment\desired.json" -Raw | ConvertFrom-Json
$namespace = "pycinwa-$Environment"
& kubectl --context kind-pycinwa -n $namespace rollout status deployment/pycinwa --timeout=180s
if ($LASTEXITCODE -ne 0) { throw "Application rollout failed." }
$deployment = & kubectl --context kind-pycinwa -n $namespace get deployment pycinwa -o json
if ($LASTEXITCODE -ne 0) { throw "Cannot inspect application deployment." }
$actual = $deployment | ConvertFrom-Json
if ($actual.spec.template.spec.containers[0].image -ne $desired.release.image_reference) { throw "Live image differs from Git." }
$port = 5001
if ($Environment -eq "production") { $port = 5002 }
$response = Invoke-WebRequest "http://127.0.0.1:$port/health/ready" -UseBasicParsing -TimeoutSec 5
if ($response.StatusCode -ne 200 -or $response.Headers["X-App-Version"] -ne $desired.release.commit -or
    ($response.Content | ConvertFrom-Json).status -ne "ok") { throw "Readiness/version verification failed." }
$application = & kubectl --context kind-pycinwa -n argocd get application $namespace -o json
if ($LASTEXITCODE -ne 0) { throw "Cannot inspect Argo CD status." }
$argo = $application | ConvertFrom-Json
if ($argo.status.sync.status -ne "Synced" -or $argo.status.health.status -ne "Healthy" -or
    $argo.status.operationState.phase -ne "Succeeded") { throw "Argo CD sync including hooks is not successful." }
$report = @{
    environment = $Environment; image_reference = $desired.release.image_reference
    commit = $desired.release.commit; gitops_revision = $argo.status.sync.revision
    verified_at = [DateTime]::UtcNow.ToString("o")
    checks = @("rollout", "image-digest", "readiness", "commit-version", "argo-sync-hooks")
}
$reportDirectory = New-Item -ItemType Directory -Force "$root\reports"
$report | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 "$reportDirectory\p7-$Environment.json"
Write-Output "Live version verified. This is not watchlist/ICS continuity evidence; execute the documented S6 procedure separately."
