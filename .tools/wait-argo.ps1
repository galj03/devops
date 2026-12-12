param([Parameter(Mandatory = $true)][string]$App, [Parameter(Mandatory = $true)][string]$Revision)
kubectl --context kind-pycinwa -n argocd annotate application $App argocd.argoproj.io/refresh=hard --overwrite
for ($i = 0; $i -lt 60; $i++) {
    $a = kubectl --context kind-pycinwa -n argocd get application $App -o json | ConvertFrom-Json
    "$i rev=$($a.status.sync.revision) sync=$($a.status.sync.status) health=$($a.status.health.status) op=$($a.status.operationState.phase) opRev=$($a.status.operationState.syncResult.revision)"
    if ($a.status.sync.revision -eq $Revision -and $a.status.sync.status -eq 'Synced' -and $a.status.health.status -eq 'Healthy' -and $a.status.operationState.phase -eq 'Succeeded' -and $a.status.operationState.syncResult.revision -eq $Revision) { "ARGO SYNCED to $Revision"; exit 0 }
    Start-Sleep 10
}
"TIMEOUT waiting for $App at $Revision"
exit 1
