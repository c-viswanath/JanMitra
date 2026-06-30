output "zone_name" {
  description = "Cloud DNS managed zone resource name"
  value       = google_dns_managed_zone.zone.name
}

output "name_servers" {
  description = "Cloud DNS authoritative name servers — delegate your registrar to these"
  value       = google_dns_managed_zone.zone.name_servers
}

output "dns_zone_dns_name" {
  description = "DNS domain name for the zone"
  value       = google_dns_managed_zone.zone.dns_name
}
