$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root ".env"
if (Test-Path -LiteralPath $target) {
    throw ".env already exists; it was not changed."
}

$bytes = New-Object byte[] 80
$random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $random.GetBytes($bytes)
} finally {
    $random.Dispose()
}
$password = -join ($bytes[0..31] | ForEach-Object { $_.ToString("x2") })
$secret = -join ($bytes[32..63] | ForEach-Object { $_.ToString("x2") })
$grafana = -join ($bytes[64..79] | ForEach-Object { $_.ToString("x2") })
[System.IO.File]::WriteAllText($target, "POSTGRES_PASSWORD=$password`nSECRET_KEY=$secret`nSESSION_COOKIE_SECURE=false`nGRAFANA_ADMIN_PASSWORD=$grafana`n")
Write-Host "Created ignored .env with generated database, session and Grafana secrets for local HTTP development."
