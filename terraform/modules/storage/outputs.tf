output "audio_bucket_name" {
  description = "GCS audio bucket name"
  value       = google_storage_bucket.audio.name
}

output "audio_bucket_url" {
  description = "GCS audio bucket URL (gs://...)"
  value       = "gs://${google_storage_bucket.audio.name}"
}
