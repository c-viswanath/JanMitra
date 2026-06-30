# ─── GKE outputs (consumed by Helm) ──────────────────────────────────────────
output "gke_cluster_name" {
  description = "GKE cluster name"
  value       = module.gke.cluster_name
}

output "gke_cluster_region" {
  description = "GKE cluster region"
  value       = module.gke.cluster_region
}

# ─── Cloud SQL outputs ────────────────────────────────────────────────────────
output "db_connection_name" {
  description = "Cloud SQL connection name (project:region:instance)"
  value       = module.cloud_sql.connection_name
}

output "db_private_ip" {
  description = "Cloud SQL private IP"
  value       = module.cloud_sql.private_ip
}

# ─── Redis outputs ────────────────────────────────────────────────────────────
output "redis_host" {
  description = "Memorystore Redis host"
  value       = module.memorystore.host
}

output "redis_port" {
  description = "Memorystore Redis port"
  value       = module.memorystore.port
}

# ─── Storage ─────────────────────────────────────────────────────────────────
output "audio_bucket_name" {
  description = "GCS audio bucket name"
  value       = module.storage.audio_bucket_name
}

# ─── Artifact Registry ───────────────────────────────────────────────────────
output "registry_url" {
  description = "Docker registry URL"
  value       = module.artifact_registry.repository_url
}

# ─── DNS ─────────────────────────────────────────────────────────────────────
output "dns_name_servers" {
  description = "Cloud DNS authoritative name servers"
  value       = module.dns.name_servers
}
