output "vpc_id" {
  description = "VPC network self-link"
  value       = google_compute_network.vpc.id
}

output "vpc_name" {
  description = "VPC network name"
  value       = google_compute_network.vpc.name
}

output "subnet_name" {
  description = "GKE nodes subnet name"
  value       = google_compute_subnetwork.gke_nodes.name
}

output "subnet_self_link" {
  description = "GKE nodes subnet self-link"
  value       = google_compute_subnetwork.gke_nodes.self_link
}

output "pods_range_name" {
  description = "Secondary range name for GKE pods"
  value       = "gke-pods"
}

output "services_range_name" {
  description = "Secondary range name for GKE services"
  value       = "gke-services"
}

output "private_service_connect_id" {
  description = "Private service networking connection ID (needed by Cloud SQL)"
  value       = google_service_networking_connection.private_service_connect.id
}
