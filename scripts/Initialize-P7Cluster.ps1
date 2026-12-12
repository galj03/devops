param([switch]$AllowClusterOperations, [switch]$UseOpenTofu)
$ErrorActionPreference = "Stop"
if (-not $AllowClusterOperations) {
    throw "Cluster creation is disabled. Pass -AllowClusterOperations only after heavy execution is permitted."
}
$root = Split-Path $PSScriptRoot -Parent
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE." }
}
if ($UseOpenTofu) {
    # The cluster was created by scripts.p8_opentofu; only its generated kubeconfig is used.
    $kubeconfig = Join-Path $root ".local\opentofu\kubeconfig"
    if (-not (Test-Path -LiteralPath $kubeconfig)) {
        throw "Create the cluster first: python -m scripts.p8_opentofu plan, then apply --allow-cluster-operations."
    }
    $env:KUBECONFIG = $kubeconfig
    $ErrorActionPreference = "Continue"
    & kubectl --context kind-pycinwa cluster-info *> $null
    $reachable = $LASTEXITCODE -eq 0
    $ErrorActionPreference = "Stop"
    if (-not $reachable) { throw "Context kind-pycinwa is not reachable through the OpenTofu kubeconfig (a --cluster-name test cluster has a different context)." }
} else {
    $version = & kind version
    if ($LASTEXITCODE -ne 0 -or $version -notmatch '^kind v0\.33\.0 ') { throw "Install kind v0.33.0 first." }
    $clusters = & kind get clusters
    if ($LASTEXITCODE -ne 0) { throw "Cannot list kind clusters." }
    if ($clusters -notcontains "pycinwa") {
        Invoke-Checked kind @("create", "cluster", "--config", "$root\deploy\kind.yaml", "--wait", "180s")
    }
}
Invoke-Checked kubectl @("--context", "kind-pycinwa", "wait", "--for=condition=Ready", "nodes", "--all", "--timeout=180s")
$nodes = & kubectl --context kind-pycinwa get nodes -o json
if ($LASTEXITCODE -ne 0) { throw "Cannot inspect cluster nodes." }
$nodeList = ($nodes | ConvertFrom-Json).items
if ($nodeList.Count -ne 1 -or $nodeList[0].status.nodeInfo.kubeletVersion -ne "v1.35.8" -or
    $nodeList[0].status.nodeInfo.architecture -ne "amd64") { throw "Expected one Kubernetes v1.35.8 amd64 node; existing cluster was not modified." }
Invoke-Checked kubectl @("--context", "kind-pycinwa", "apply", "-f", "$root\deploy\bootstrap.yaml")
# Immutable upstream commit for Argo CD v3.6.1; never track the mutable stable branch.
Invoke-Checked kubectl @("--context", "kind-pycinwa", "apply", "--server-side", "-n", "argocd", "-f",
    "https://raw.githubusercontent.com/argoproj/argo-cd/94037c4d4e1af4bd0651d37a179fbd9e347e668c/manifests/install.yaml")
Invoke-Checked kubectl @("--context", "kind-pycinwa", "-n", "argocd", "rollout", "status", "statefulset/argocd-application-controller", "--timeout=300s")
Invoke-Checked kubectl @("--context", "kind-pycinwa", "-n", "argocd", "rollout", "status", "deployment/argocd-repo-server", "--timeout=300s")
Write-Output "Cluster infrastructure ready. Install separate runtime secrets and optional registry/repository credentials, then apply deploy\argocd.yaml."
