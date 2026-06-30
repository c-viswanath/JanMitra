output "secret_ids" {
  description = "Map of secret logical name → Secret Manager secret_id (for IAM bindings in modules/iam)"
  value = {
    for k, v in google_secret_manager_secret.secrets : k => v.secret_id
  }
}

output "kms_key_id" {
  description = "KMS crypto key ID used for CMEK encryption of all secrets"
  value       = google_kms_crypto_key.secret_manager.id
}

output "workload_sa_email" {
  description = "Legacy single workload SA email (empty string disables the catch-all binding)"
  value       = var.workload_sa_email
}
