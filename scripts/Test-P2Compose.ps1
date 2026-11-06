param([string]$Project = "pycinwa-p2-check")

$ErrorActionPreference = "Stop"
if ($Project -notmatch "^pycinwa-p2-[a-z0-9-]+$") {
    throw "Use a dedicated project name beginning with pycinwa-p2-."
}
$root = Split-Path -Parent $PSScriptRoot
$previousLocation = Get-Location
$token = [guid]::NewGuid().ToString("N").Substring(0, 16)

function Invoke-Compose {
    param([string[]]$Arguments)
    & docker compose -p $Project @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Compose command failed with exit code $LASTEXITCODE."
    }
}

function Get-Fingerprint {
    param([string]$Operation)
    $output = & docker compose -p $Project run --rm migrate python -m scripts.p2_probe $Operation --token $token
    if ($LASTEXITCODE -ne 0) {
        throw "Compose persistence probe failed."
    }
    return ($output | ConvertFrom-Json).fingerprint
}

try {
    Set-Location $root
    Invoke-Compose @("config", "--quiet")
    Invoke-Compose @("--profile", "tools", "build")
    Invoke-Compose @("up", "-d", "--wait", "db")
    Invoke-Compose @("run", "--rm", "migrate")
    Invoke-Compose @("run", "--rm", "migrate", "python", "-m", "alembic", "check")
    Invoke-Compose @("run", "--rm", "p2-tests")
    $expected = Get-Fingerprint "seed"
    if ((Get-Fingerprint "check") -ne $expected) {
        throw "Data changed after application container replacement."
    }
    Invoke-Compose @("restart", "db")
    Invoke-Compose @("up", "-d", "--wait", "db")
    if ((Get-Fingerprint "check") -ne $expected) {
        throw "Data changed after database container restart."
    }
    Invoke-Compose @("up", "-d", "--force-recreate", "--wait", "db")
    if ((Get-Fingerprint "check") -ne $expected) {
        throw "Data changed after database container replacement."
    }
    Write-Host "P2 Compose verification passed; the project volume is preserved."
} finally {
    try {
        Set-Location $root
        Invoke-Compose @("down")
    } finally {
        Set-Location $previousLocation
    }
}
