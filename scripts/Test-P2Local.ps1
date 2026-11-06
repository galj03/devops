param(
    [string]$PostgresBin = "C:\Program Files\PostgreSQL\18\bin",
    [int]$Port = 55432
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$initdb = Join-Path $PostgresBin "initdb.exe"
$pgctl = Join-Path $PostgresBin "pg_ctl.exe"
foreach ($executable in @($python, $initdb, $pgctl)) {
    if (-not (Test-Path -LiteralPath $executable)) {
        throw "Required executable not found: $executable"
    }
}
if ($Port -lt 1024 -or $Port -gt 65535) {
    throw "Port must be between 1024 and 65535."
}

$work = Join-Path ([System.IO.Path]::GetTempPath()) ("pycinwa-p2-" + [guid]::NewGuid().ToString("N"))
$data = Join-Path $work "data"
$log = Join-Path $work "postgres.log"
$pwfile = Join-Path $work "init-password"
$previousDatabaseUrl = $env:DATABASE_URL
$previousTestUrl = $env:TEST_DATABASE_URL
$startAttempted = $false
$previousLocation = Get-Location
New-Item -ItemType Directory -Path $work | Out-Null

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $Executable"
    }
}

function Get-Fingerprint {
    param([string]$Operation, [string]$Token)
    $output = & $python -m scripts.p2_probe $Operation --token $Token
    if ($LASTEXITCODE -ne 0) {
        throw "P2 persistence probe failed."
    }
    return ($output | ConvertFrom-Json).fingerprint
}

try {
    Set-Location $root
    $bytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $random.GetBytes($bytes)
    } finally {
        $random.Dispose()
    }
    $password = -join ($bytes | ForEach-Object { $_.ToString("x2") })
    [System.IO.File]::WriteAllText($pwfile, $password)
    Invoke-Checked $initdb @("-D", $data, "-U", "p2_test", "--auth=scram-sha-256", "--pwfile=$pwfile", "--encoding=UTF8", "--locale=C")
    Remove-Item -LiteralPath $pwfile
    $startAttempted = $true
    Invoke-Checked $pgctl @("-D", $data, "-l", $log, "-o", "-h 127.0.0.1 -p $Port", "-w", "start")
    $env:DATABASE_URL = "postgresql+psycopg://p2_test:${password}@127.0.0.1:$Port/postgres"
    $env:TEST_DATABASE_URL = $env:DATABASE_URL
    Invoke-Checked $python @("-m", "alembic", "upgrade", "head")
    Invoke-Checked $python @("-m", "alembic", "check")
    Invoke-Checked $python @("-m", "pytest", "-q", "-p", "no:cacheprovider")
    $token = [guid]::NewGuid().ToString("N").Substring(0, 16)
    $expected = Get-Fingerprint "seed" $token
    if ((Get-Fingerprint "check" $token) -ne $expected) {
        throw "Data changed after opening a new application connection."
    }
    Invoke-Checked $pgctl @("-D", $data, "-m", "fast", "-w", "restart")
    if ((Get-Fingerprint "check" $token) -ne $expected) {
        throw "Data changed after PostgreSQL restart."
    }
    Write-Host "P2 verified: schema, PostgreSQL tests, reconnect and native restart."
    Write-Host "Container startup/replacement/volume checks were NOT run."
} finally {
    $env:DATABASE_URL = $previousDatabaseUrl
    $env:TEST_DATABASE_URL = $previousTestUrl
    Set-Location $previousLocation
    $stopped = -not $startAttempted
    if ($startAttempted) {
        & $pgctl -D $data status | Out-Null
        if ($LASTEXITCODE -eq 0) {
            & $pgctl -D $data -m fast -w stop
            $stopped = $LASTEXITCODE -eq 0
        } elseif ($LASTEXITCODE -eq 3) {
            $stopped = $true
        }
    }
    if ($stopped) {
        Remove-Item -LiteralPath $work -Recurse -Force
    } else {
        throw "Could not stop the dedicated P2 instance. Data and log retained at $work."
    }
}
