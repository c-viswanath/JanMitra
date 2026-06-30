output "host" {
  description = "Redis instance host (private IP) — used by Helm values"
  value       = google_redis_instance.redis.host
}

output "port" {
  description = "Redis instance port"
  value       = google_redis_instance.redis.port
}

output "auth_string" {
  description = "Redis AUTH string"
  value       = google_redis_instance.redis.auth_string
  sensitive   = true
}

output "instance_name" {
  description = "Memorystore instance name"
  value       = google_redis_instance.redis.name
}
