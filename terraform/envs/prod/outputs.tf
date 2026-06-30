output "gke_cluster_name" {
  description = "GKE cluster name"
  value       = module.gke.cluster_name
}

output "gke_cluster_region" {
  description = "GKE cluster region"
  value       = module.gke.cluster_region
}

output "db_connection_name" {
  description = "Cloud SQL connection name (project:region:instance) — pass to Helm as cloudSqlProxy.connectionName"
  value       = module.cloud_sql.connection_name
}

output "db_private_ip" {
  description = "Cloud SQL private IP"
  value       = module.cloud_sql.private_ip
}

output "redis_host" {
  description = "Memorystore Redis host — pass to Helm as redis.host"
  value       = module.memorystore.host
}

output "redis_port" {
  description = "Memorystore Redis port"
  value       = module.memorystore.port
}

output "audio_bucket_name" {
  description = "GCS audio bucket name — pass to Helm as storage.audioBucket"
  value       = module.storage.audio_bucket_name
}

output "registry_url" {
  description = "Docker registry URL — pass to Helm as image.registry"
  value       = module.artifact_registry.repository_url
}

output "dns_name_servers" {
  description = "Cloud DNS authoritative name servers — delegate at your registrar"
  value       = module.dns.name_servers
}

output "workload_sa_email" {
  description = "Workload identity SA email — annotate Kubernetes ServiceAccounts with this"
  value       = google_service_account.workload.email
}

output "workload_identity_pool" {
  description = "Workload identity pool — used in Kubernetes SA annotation"
  value       = module.gke.workload_identity_pool
}
