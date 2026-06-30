locals {
  name_prefix = "janmitra-${var.env}"
}

# ─── Topics ──────────────────────────────────────────────────────────────────

resource "google_pubsub_topic" "grievance_events" {
  name    = "${local.name_prefix}-grievance-events"
  project = var.project_id

  message_retention_duration = "${var.message_retention_seconds}s"

  labels = {
    env = var.env
  }
}

resource "google_pubsub_topic" "sla_breaches" {
  name    = "${local.name_prefix}-sla-breaches"
  project = var.project_id

  message_retention_duration = "${var.message_retention_seconds}s"

  labels = {
    env = var.env
  }
}

resource "google_pubsub_topic" "disbursement_events" {
  name    = "${local.name_prefix}-disbursement-events"
  project = var.project_id

  message_retention_duration = "${var.message_retention_seconds}s"

  labels = {
    env = var.env
  }
}

# ─── Subscriptions: grievance.events ─────────────────────────────────────────
# notification-service: gets new filings to send SMS
resource "google_pubsub_subscription" "grievance_events_notification" {
  name    = "${local.name_prefix}-grievance-events-notification"
  project = var.project_id
  topic   = google_pubsub_topic.grievance_events.name

  ack_deadline_seconds = var.ack_deadline_seconds

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "300s"
  }

  expiration_policy {
    ttl = "" # never expire
  }
}

# audit-service: records all grievance events for compliance
resource "google_pubsub_subscription" "grievance_events_audit" {
  name    = "${local.name_prefix}-grievance-events-audit"
  project = var.project_id
  topic   = google_pubsub_topic.grievance_events.name

  ack_deadline_seconds = var.ack_deadline_seconds

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "300s"
  }

  expiration_policy {
    ttl = ""
  }
}

# ─── Subscriptions: sla.breaches ─────────────────────────────────────────────
# notification-service: alerts officers on SLA breach
resource "google_pubsub_subscription" "sla_breaches_notification" {
  name    = "${local.name_prefix}-sla-breaches-notification"
  project = var.project_id
  topic   = google_pubsub_topic.sla_breaches.name

  ack_deadline_seconds = var.ack_deadline_seconds

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "300s"
  }

  expiration_policy {
    ttl = ""
  }
}

# ─── Subscriptions: disbursement.events ──────────────────────────────────────
# notification-service: confirms payment to citizen
resource "google_pubsub_subscription" "disbursement_events_notification" {
  name    = "${local.name_prefix}-disbursement-events-notification"
  project = var.project_id
  topic   = google_pubsub_topic.disbursement_events.name

  ack_deadline_seconds = var.ack_deadline_seconds

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "300s"
  }

  expiration_policy {
    ttl = ""
  }
}

# ─── IAM: publisher bindings ─────────────────────────────────────────────────
resource "google_pubsub_topic_iam_member" "grievance_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.grievance_events.name
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${var.grievance_service_account}"
}

resource "google_pubsub_topic_iam_member" "audit_sla_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.sla_breaches.name
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${var.audit_service_account}"
}

resource "google_pubsub_topic_iam_member" "spar_disbursement_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.disbursement_events.name
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${var.spar_service_account}"
}

# ─── IAM: subscriber bindings (notification-service) ─────────────────────────
resource "google_pubsub_subscription_iam_member" "notification_grievance_sub" {
  project      = var.project_id
  subscription = google_pubsub_subscription.grievance_events_notification.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${var.notification_service_account}"
}

resource "google_pubsub_subscription_iam_member" "notification_sla_sub" {
  project      = var.project_id
  subscription = google_pubsub_subscription.sla_breaches_notification.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${var.notification_service_account}"
}

resource "google_pubsub_subscription_iam_member" "notification_disbursement_sub" {
  project      = var.project_id
  subscription = google_pubsub_subscription.disbursement_events_notification.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${var.notification_service_account}"
}

# ─── IAM: subscriber bindings (audit-service) ────────────────────────────────
resource "google_pubsub_subscription_iam_member" "audit_grievance_sub" {
  project      = var.project_id
  subscription = google_pubsub_subscription.grievance_events_audit.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${var.audit_service_account}"
}
