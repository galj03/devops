param([Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$Command)
Set-Location 'D:\Programs\University\devops-proj\devops'
New-Item -ItemType Directory -Force evidence | Out-Null
$tmp = Join-Path $env:TEMP "run-logged-$Name.ps1"
$raw = Join-Path $env:TEMP "run-logged-$Name.out"
Set-Content -LiteralPath $tmp -Encoding UTF8 -Value @("`$env:PATH = '$PWD\.tools\kind;' + `$env:PATH", "Set-Location '$PWD'", $Command, 'exit $LASTEXITCODE')
$started = (Get-Date).ToUniversalTime().ToString('o')
& cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File ""$tmp"" > ""$raw"" 2>&1"
$code = $LASTEXITCODE
$output = Get-Content -LiteralPath $raw
$file = "evidence\$Name.txt"
@("Started UTC: $started", "Command: $Command", '--- output ---') + @($output) + @('--- end output ---', "Exit code: $code", "Finished UTC: $((Get-Date).ToUniversalTime().ToString('o'))") | Set-Content -LiteralPath $file -Encoding UTF8
Remove-Item $tmp, $raw -Force
@($output) | Select-Object -Last 25
Write-Output "[evidence: $file | exit code: $code]"
