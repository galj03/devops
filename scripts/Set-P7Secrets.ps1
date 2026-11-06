param(
    [Parameter(Mandatory = $true)][ValidateSet("staging", "production")][string]$Environment,
    [Parameter(Mandatory = $true)][string]$SecretFile,
    [switch]$AllowClusterOperations
)
$ErrorActionPreference = "Stop"
if (-not $AllowClusterOperations) { throw "Secret installation requires -AllowClusterOperations." }
$values = @{}
foreach ($line in Get-Content -LiteralPath $SecretFile) {
    if ($line -match '^\s*(#|$)') { continue }
    if ($line -notmatch '^(POSTGRES_PASSWORD|SECRET_KEY)=(.+)$' -or $values.ContainsKey($Matches[1])) {
        throw "Expected one POSTGRES_PASSWORD and one SECRET_KEY, without quotes or duplicate keys."
    }
    $values[$Matches[1]] = $Matches[2]
}
foreach ($key in @("POSTGRES_PASSWORD", "SECRET_KEY")) {
    if (-not $values.ContainsKey($key) -or $values[$key].Length -lt 32) { throw "$key must contain at least 32 characters." }
}
$password = [Uri]::EscapeDataString($values["POSTGRES_PASSWORD"])
$values["DATABASE_URL"] = "postgresql+psycopg://pycinwa:${password}@postgres:5432/pycinwa"
$data = @{}
foreach ($key in $values.Keys) {
    $data[$key] = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($values[$key]))
}
$secret = @{
    apiVersion = "v1"; kind = "Secret"; type = "Opaque"
    metadata = @{name = "pycinwa-runtime"; namespace = "pycinwa-$Environment"}
    data = $data
}
# Secret values travel over stdin, not command-line arguments or a generated manifest file.
$secret | ConvertTo-Json -Depth 5 -Compress |
    & kubectl --context kind-pycinwa apply --server-side --field-manager=pycinwa-secrets -f -
if ($LASTEXITCODE -ne 0) { throw "Secret installation failed." }
