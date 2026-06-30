# To init:
#   terraform init \
#     -backend-config="bucket=janmitra-tf-state-staging" \
#     -backend-config="prefix=terraform/state"

terraform {
  backend "gcs" {}
}
