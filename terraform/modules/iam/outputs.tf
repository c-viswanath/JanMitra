output "service_account_emails" {
  description = "Map of service name → GSA email, for use in Pub/Sub and Storage IAM bindings"
  value = {
    for svc, sa in google_service_account.service : svc => sa.email
  }
}
