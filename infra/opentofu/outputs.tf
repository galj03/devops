output "context_name" {
  description = "kubectl context of the created cluster."
  value       = kind_cluster.pycinwa.context_name
}

output "endpoint" {
  description = "Kubernetes API server endpoint (loopback)."
  value       = kind_cluster.pycinwa.endpoint
}
