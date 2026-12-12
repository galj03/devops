provider "kind" {}

# The only resource managed here. Every argument of kind_cluster forces replacement,
# so scripts/p8_opentofu.py rejects any plan that is not a plain create or no-op.
resource "kind_cluster" "pycinwa" {
  name            = var.cluster_name
  node_image      = var.node_image
  wait_for_ready  = true
  kubeconfig_path = var.kubeconfig_path

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role = "control-plane"
    }
  }
}
