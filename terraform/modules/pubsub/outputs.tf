output "grievance_events_topic" {
  description = "grievance.events Pub/Sub topic name"
  value       = google_pubsub_topic.grievance_events.name
}

output "sla_breaches_topic" {
  description = "sla.breaches Pub/Sub topic name"
  value       = google_pubsub_topic.sla_breaches.name
}

output "disbursement_events_topic" {
  description = "disbursement.events Pub/Sub topic name"
  value       = google_pubsub_topic.disbursement_events.name
}

output "grievance_events_notification_sub" {
  description = "grievance.events subscription for notification-service"
  value       = google_pubsub_subscription.grievance_events_notification.name
}

output "grievance_events_audit_sub" {
  description = "grievance.events subscription for audit-service"
  value       = google_pubsub_subscription.grievance_events_audit.name
}

output "sla_breaches_notification_sub" {
  description = "sla.breaches subscription for notification-service"
  value       = google_pubsub_subscription.sla_breaches_notification.name
}

output "disbursement_events_notification_sub" {
  description = "disbursement.events subscription for notification-service"
  value       = google_pubsub_subscription.disbursement_events_notification.name
}
