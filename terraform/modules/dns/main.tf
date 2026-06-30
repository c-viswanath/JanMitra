locals {
  # Strip trailing dot from dns_name to build subdomain records
  apex = trimsuffix(var.dns_zone_dns_name, ".")
}

# ─── Cloud DNS managed zone ───────────────────────────────────────────────────
resource "google_dns_managed_zone" "zone" {
  name        = var.dns_zone_name
  project     = var.project_id
  dns_name    = var.dns_zone_dns_name
  description = "JanMitra managed zone (${var.env})"
  visibility  = "public"

  labels = {
    env     = var.env
    service = "janmitra"
  }
}

# ─── A record pointing to ingress IP (optional) ───────────────────────────────
resource "google_dns_record_set" "apex_a" {
  count        = var.create_ingress_record && var.ingress_ip != "" ? 1 : 0
  name         = "${var.dns_zone_dns_name}"
  project      = var.project_id
  managed_zone = google_dns_managed_zone.zone.name
  type         = "A"
  ttl          = 300
  rrdatas      = [var.ingress_ip]
}

resource "google_dns_record_set" "wildcard_a" {
  count        = var.create_ingress_record && var.ingress_ip != "" ? 1 : 0
  name         = "*.${var.dns_zone_dns_name}"
  project      = var.project_id
  managed_zone = google_dns_managed_zone.zone.name
  type         = "A"
  ttl          = 300
  rrdatas      = [var.ingress_ip]
}
