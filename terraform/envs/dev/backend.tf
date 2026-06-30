# GCS backend — bucket must be created before running terraform init.
# See terraform/README.md for the bootstrap script.
#
# To init:
#   terraform init \
#     -backend-config="bucket=janmitra-tf-state-dev" \
#     -backend-config="prefix=terraform/state"

terraform {
  backend "gcs" {}
}
