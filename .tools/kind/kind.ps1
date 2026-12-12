$repo = (Resolve-Path "$PSScriptRoot\..\..").Path
$kube = Join-Path $env:USERPROFILE ".kube"
New-Item -ItemType Directory -Force $kube | Out-Null
$mapped = @(foreach ($a in $args) {
    if ($a.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase)) { "/repo" + $a.Substring($repo.Length).Replace("\", "/") } else { $a }
})
$quoted = ($mapped | ForEach-Object { '"' + $_ + '"' }) -join ' '
& cmd /c "docker run --rm -v //var/run/docker.sock:/var/run/docker.sock -v ""${repo}:/repo"" -v ""${kube}:/root/.kube"" -e KUBECONFIG=/root/.kube/config pycinwa-kind:v0.33.0 $quoted 2>&1"
exit $LASTEXITCODE
