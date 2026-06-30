locals {
  name_prefix    = "janmitra-${var.env}"
  instance_name  = "${local.name_prefix}-redis"
}

resource "google_redis_instance" "redis" {
  name               = local.instance_name
  project            = var.project_id
  region             = var.region
  memory_size_gb     = var.memory_size_gb
  redis_version      = var.redis_version
  tier               = var.tier
  authorized_network = var.vpc_id

  # In-transit encryption using SERVER_AUTHENTICATION mode
  transit_encryption_mode = "SERVER_AUTHENTICATION"

  # Auth string for Redis AUTH command
  auth_enabled = true

  display_name = "JanMitra Redis (${var.env})"

  labels = {
    env     = var.env
    service = "janmitra"
  }
}
