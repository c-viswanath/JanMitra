output "connection_name" {
  description = "Cloud SQL connection name (project:region:instance) — used by Cloud SQL Auth Proxy and Helm"
  value       = google_sql_database_instance.postgres.connection_name
}

output "instance_name" {
  description = "Cloud SQL instance name"
  value       = google_sql_database_instance.postgres.name
}

output "private_ip" {
  description = "Private IP address of the Cloud SQL instance"
  value       = google_sql_database_instance.postgres.private_ip_address
}

output "db_name" {
  description = "Database name"
  value       = google_sql_database.janmitra.name
}

output "db_user" {
  description = "Database user name"
  value       = google_sql_user.janmitra.name
}

output "db_password" {
  description = "Database user password (sensitive)"
  value       = random_password.db_password.result
  sensitive   = true
}
