# JanMitra — Terraform

Infrastructure-as-code for the JanMitra GCP deployment.
Region: `asia-south1` (Mumbai). All environments run Terraform >= 1.6 with the Google provider 5.x.

---

## Directory layout

```
terraform/
├── modules/
│   ├── network/          VPC, subnets, Cloud NAT, firewall, Private Service Connect
│   ├── gke/              GKE Autopilot cluster (regional, workload identity)
│   ├── cloud-sql/        Postgres 15 + pgvector, private IP, daily backup, 7d PITR
│   ├── memorystore/      Redis 7 STANDARD_HA, private IP, auth enabled
│   ├── pubsub/           3 topics + subscriptions + IAM bindings
│   ├── secret-manager/   7 secrets + accessor IAM for the workload SA
│   ├── storage/          GCS audio bucket, 90-day lifecycle, uniform access
│   ├── artifact-registry/ Docker repo janmitra-images
│   └── dns/              Cloud DNS managed zone + optional A records
└── envs/
    ├── dev/              Small sizes, BASIC Redis, RAPID GKE channel
    ├── staging/          Production-shaped, STANDARD_HA Redis, REGULAR GKE channel
    └── prod/             Full production: db-custom-4-8192, 2GB Redis, STABLE GKE channel
```

Each env wires all modules and exposes outputs for Helm (cluster name, DB connection name, Redis host).

---

## Prerequisites

1. **Terraform >= 1.6** — `brew install terraform` or [tfenv](https://github.com/tfutils/tfenv)
2. **gcloud CLI** — `brew install --cask google-cloud-sdk`
3. **GCP project** — one per environment (dev / staging / prod) is recommended

---

## Authenticate

```bash
# Log in and set the application-default credentials
gcloud auth login
gcloud auth application-default login

# Confirm the active project (optional — Terraform reads project_id from tfvars)
gcloud config set project YOUR-PROJECT-ID
```

---

## Bootstrap the GCS backend bucket (one-off per env)

Before you can run `terraform init`, the GCS state bucket must exist.
Run the script below once per environment. It requires the `storage.buckets.create` permission.

```bash
#!/usr/bin/env bash
# Run as: bash bootstrap-backend.sh dev YOUR-DEV-PROJECT-ID
set -euo pipefail

ENV=${1:?usage: bootstrap-backend.sh <env> <project_id>}
PROJECT=${2:?usage: bootstrap-backend.sh <env> <project_id>}
BUCKET="janmitra-tf-state-${ENV}"
REGION="asia-south1"

echo "Creating GCS backend bucket: gs://${BUCKET}"
gcloud storage buckets create "gs://${BUCKET}" \
  --project="${PROJECT}" \
  --location="${REGION}" \
  --uniform-bucket-level-access \
  --public-access-prevention

# Enable versioning so you can recover from accidental state corruption
gcloud storage buckets update "gs://${BUCKET}" --versioning

echo "Backend bucket ready: gs://${BUCKET}"
```

Save this as `terraform/bootstrap-backend.sh`, make it executable (`chmod +x`), and run it once:

```bash
bash terraform/bootstrap-backend.sh dev   YOUR-DEV-PROJECT-ID
bash terraform/bootstrap-backend.sh staging YOUR-STAGING-PROJECT-ID
bash terraform/bootstrap-backend.sh prod  YOUR-PROD-PROJECT-ID
```

---

## Initialize

```bash
cd terraform/envs/dev   # or staging / prod

terraform init \
  -backend-config="bucket=janmitra-tf-state-dev" \
  -backend-config="prefix=terraform/state"
```

---

## Configure variables

Each env ships a `terraform.tfvars` with placeholder values. Copy and fill in:

```bash
cp terraform.tfvars terraform.tfvars.local   # keep real values out of git
```

Or pass variables on the command line:

```bash
terraform plan -var="project_id=my-gcp-project"
```

The only required variable is `project_id`. All others have defaults that match the plan spec.

---

## Plan and apply

```bash
# Review what will be created
terraform plan -out=tfplan

# Apply (requires confirmation)
terraform apply tfplan
```

For automated CI/CD, use `-auto-approve` only inside a gated workflow (e.g. the `deploy-prod.yaml` GitHub Actions workflow requires a reviewer approval before the apply step runs).

---

## Consuming Terraform outputs in Helm

After `terraform apply`, extract the key outputs:

```bash
terraform output -json > tf-outputs.json
```

These outputs feed directly into Helm values:

| Terraform output       | Helm value key                        |
|------------------------|---------------------------------------|
| `gke_cluster_name`     | Use with `gcloud container clusters get-credentials` |
| `gke_cluster_region`   | Use with `gcloud container clusters get-credentials` |
| `db_connection_name`   | `cloudSqlProxy.connectionName`        |
| `redis_host`           | `redis.host`                          |
| `redis_port`           | `redis.port`                          |
| `audio_bucket_name`    | `storage.audioBucket`                 |
| `registry_url`         | `image.registry`                      |

Example:

```bash
CLUSTER=$(terraform output -raw gke_cluster_name)
REGION=$(terraform output -raw gke_cluster_region)
PROJECT=$(terraform output -raw project_id 2>/dev/null || echo "$TF_VAR_project_id")

gcloud container clusters get-credentials "$CLUSTER" \
  --region "$REGION" \
  --project "$PROJECT"

helm upgrade --install janmitra ./helm/janmitra \
  --set cloudSqlProxy.connectionName="$(terraform output -raw db_connection_name)" \
  --set redis.host="$(terraform output -raw redis_host)" \
  --set storage.audioBucket="$(terraform output -raw audio_bucket_name)" \
  --set image.registry="$(terraform output -raw registry_url)"
```

---

## Secret values

Terraform creates the Secret Manager secret *resources* but does **not** populate them
(values are injected out-of-band to avoid storing secrets in Terraform state).

After apply, populate each secret:

```bash
ENV=prod  # or dev / staging
PROJECT=YOUR-PROD-PROJECT-ID

secrets=(
  JANMITRA_PII_KEY
  JWT_SECRET
  ANTHROPIC_API_KEY
  GOOGLE_API_KEY
  LANGFUSE_SECRET_KEY
  BHASHINI_API_KEY
  EXOTEL_API_KEY
)

for secret in "${secrets[@]}"; do
  secret_id="janmitra-${ENV}-$(echo "$secret" | tr '[:upper:]_' '[:lower:]-')"
  echo "Populating ${secret_id} ..."
  echo -n "Paste value for ${secret}: "
  read -rs value
  echo
  echo -n "$value" | gcloud secrets versions add "$secret_id" \
    --project="$PROJECT" \
    --data-file=-
done
```

The External Secrets Operator (ESO) in the Helm chart then syncs these into Kubernetes Secrets automatically.

---

## Destroy

```bash
# DANGER: destroys all infrastructure in the env
# prod has deletion_protection=true on Cloud SQL — set to false first, then destroy
terraform destroy
```

For dev only — staging and prod should never be destroyed except as a deliberate decommission.

---

## Module reference

| Module | Key variables | Key outputs |
|---|---|---|
| `network` | `project_id`, `region`, `env`, `subnet_cidr`, `gke_pods_cidr`, `gke_services_cidr` | `vpc_id`, `subnet_self_link`, `pods_range_name`, `services_range_name`, `private_service_connect_id` |
| `gke` | `project_id`, `region`, `env`, `vpc_id`, `subnet_self_link`, `pods_range_name`, `services_range_name`, `release_channel` | `cluster_name`, `cluster_region`, `workload_identity_pool` |
| `cloud-sql` | `project_id`, `region`, `env`, `vpc_id`, `private_service_connect_id`, `tier`, `pitr_days` | `connection_name`, `private_ip`, `db_password` (sensitive) |
| `memorystore` | `project_id`, `region`, `env`, `vpc_id`, `memory_size_gb`, `tier` | `host`, `port`, `auth_string` (sensitive) |
| `pubsub` | `project_id`, `env`, `*_service_account` (5 inputs) | topic names + subscription names |
| `secret-manager` | `project_id`, `region`, `env`, `workload_sa_email` | `secret_ids` (map) |
| `storage` | `project_id`, `region`, `env`, `audio_lifecycle_days`, `workload_sa_email` | `audio_bucket_name`, `audio_bucket_url` |
| `artifact-registry` | `project_id`, `region`, `env`, `workload_sa_email`, `ci_sa_email` | `repository_url` |
| `dns` | `project_id`, `env`, `dns_zone_name`, `dns_zone_dns_name`, `ingress_ip` | `zone_name`, `name_servers` |
