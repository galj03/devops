variable "cluster_name" {
  type        = string
  description = "kind cluster name; the kubectl context becomes kind-<name>."
  default     = "pycinwa"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,30}$", var.cluster_name))
    error_message = "Use 1-31 lowercase letters, digits or hyphens, starting with a letter or digit."
  }
}

variable "node_image" {
  type        = string
  description = "Digest-pinned kind node image; must match policy.json and deploy/kind.yaml."
  default     = "kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0"
}

variable "kubeconfig_path" {
  type        = string
  description = "Kubeconfig path inside the toolbox container (the host sees it as .local/opentofu/kubeconfig)."
  default     = "/state/kubeconfig"
}
