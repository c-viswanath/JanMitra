# JanMitra Helm Charts

Umbrella chart for all 12 JanMitra services. Located at `helm/janmitra/`.

---

## Prerequisites

Install these cluster-wide singletons **once** before deploying JanMitra:

```bash
# 1. cert-manager (TLS certificate issuance via Let's Encrypt)
helm repo add jetstack https://charts.jetstack.io
helm repo update
helm install cert-manager jetstack/cert-manager \
  -n cert-manager --create-namespace \
  --set installCRDs=true \
  --version v1.14.0

# 2. External Secrets Operator (pulls GCP Secret Manager → K8s Secrets)
helm repo add external-secrets https://charts.external-secrets.io
helm repo update
helm install external-secrets external-secrets/external-secrets \
  -n external-secrets --create-namespace \
  --version 0.9.20

# 3. ingress-nginx (LoadBalancer → GCP External IP)
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
helm install ingress-nginx ingress-nginx/ingress-nginx \
  -n ingress-nginx --create-namespace \
  --version 4.10.0
```

---

## ClusterIssuer (cert-manager)

Create both issuers. Staging is used until you're ready for a browser-trusted cert.

```yaml
# cert-manager-issuers.yaml
---
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-staging
spec:
  acme:
    server: https://acme-staging-v02.api.letsencrypt.org/directory
    email: platform@janmitra.gov.in.odisha
    privateKeySecretRef:
      name: letsencrypt-staging-key
    solvers:
      - http01:
          ingress:
            class: nginx
---
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-prod
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: platform@janmitra.gov.in.odisha
    privateKeySecretRef:
      name: letsencrypt-prod-key
    solvers:
      - http01:
          ingress:
            class: nginx
```

Apply: `kubectl apply -f cert-manager-issuers.yaml`

> **Let's Encrypt rate limits:** The production ACME endpoint enforces 50 certificates
> per registered domain per week. Use `letsencrypt-staging` for dev/staging environments
> (no rate limit, cert not browser-trusted). Only `values.prod.yaml` sets
> `clusterIssuer: letsencrypt-prod`. Never set this in `values.yaml` defaults.

---

## ClusterSecretStore (External Secrets Operator → GCP Secret Manager)

```yaml
# eso-cluster-secret-store.yaml
apiVersion: external-secrets.io/v1beta1
kind: ClusterSecretStore
metadata:
  name: gcp-secret-manager
spec:
  provider:
    gcpsm:
      projectID: "janmitra-prod"   # change per env
      # Workload Identity — no key file needed.
      # The GCP Service Account is bound to the K8s SA 'janmitra' in the
      # 'janmitra' namespace via Workload Identity (see Workload Identity setup below).
```

Apply: `kubectl apply -f eso-cluster-secret-store.yaml`

---

## Workload Identity Setup (run once per GCP project)

```bash
PROJECT=janmitra-prod   # or janmitra-staging
K8S_NAMESPACE=janmitra
K8S_SA=janmitra
GCP_SA=janmitra-sql-proxy

# Create GCP Service Account
gcloud iam service-accounts create ${GCP_SA} --project=${PROJECT}

# Grant Cloud SQL access
gcloud projects add-iam-policy-binding ${PROJECT} \
  --member="serviceAccount:${GCP_SA}@${PROJECT}.iam.gserviceaccount.com" \
  --role="roles/cloudsql.client"

# Grant Secret Manager access
gcloud projects add-iam-policy-binding ${PROJECT} \
  --member="serviceAccount:${GCP_SA}@${PROJECT}.iam.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# Bind K8s SA to GCP SA
gcloud iam service-accounts add-iam-policy-binding \
  ${GCP_SA}@${PROJECT}.iam.gserviceaccount.com \
  --role="roles/iam.workloadIdentityUser" \
  --member="serviceAccount:${PROJECT}.svc.id.goog[${K8S_NAMESPACE}/${K8S_SA}]"

# Annotate K8s SA (the chart creates this SA in service-orchestrator.yaml)
kubectl annotate serviceaccount ${K8S_SA} \
  -n ${K8S_NAMESPACE} \
  iam.gke.io/gcp-service-account=${GCP_SA}@${PROJECT}.iam.gserviceaccount.com
```

---

## Seeding GCP Secrets (once per env)

```bash
PROJECT=janmitra-staging

seed_secret() {
  local name=$1
  local value=$2
  printf '%s' "${value}" | gcloud secrets create "${name}" \
    --data-file=- --project=${PROJECT} 2>/dev/null || \
  printf '%s' "${value}" | gcloud secrets versions add "${name}" \
    --data-file=- --project=${PROJECT}
}

seed_secret janmitra-pii-key         "<32-char random key>"
seed_secret janmitra-jwt-secret       "<64-char random key>"
seed_secret janmitra-anthropic-api-key "sk-ant-..."
seed_secret janmitra-google-api-key   "AIza..."
seed_secret janmitra-bhashini-api-key "..."
seed_secret janmitra-exotel-api-key   "..."
seed_secret janmitra-exotel-api-token "..."
seed_secret janmitra-langfuse-secret-key "..."
seed_secret janmitra-langfuse-public-key "..."
seed_secret janmitra-database-url    "postgresql+asyncpg://janmitra:<pass>@127.0.0.1:5432/janmitra"
seed_secret janmitra-redis-url        "redis://10.10.20.5:6379"
seed_secret janmitra-nextauth-secret  "<64-char random key>"
```

---

## Install / Upgrade Workflow

### First install (staging)

```bash
# 1. Create namespace
kubectl create namespace janmitra

# 2. Apply ClusterIssuer + ClusterSecretStore (see above)

# 3. Install chart (ESO will sync secrets, migration job will run)
helm upgrade --install janmitra helm/janmitra \
  -f helm/janmitra/values.yaml \
  -f helm/janmitra/values.staging.yaml \
  --set global.imageTag=$(git rev-parse --short HEAD) \
  --namespace janmitra \
  --wait \
  --timeout 10m
```

### Upgrade (CI pipeline — deploy-staging.yaml)

```bash
helm upgrade janmitra helm/janmitra \
  -f helm/janmitra/values.yaml \
  -f helm/janmitra/values.staging.yaml \
  --set global.imageTag=${GIT_SHA} \
  --namespace janmitra \
  --wait \
  --timeout 10m
```

### Production deploy (manual + tag approval required)

> **imageTag is required.** `values.yaml` sets `global.imageTag: ""` intentionally — Helm
> will fail if you omit `--set global.imageTag=<sha>`.  The CI pipeline (`deploy-prod.yaml`)
> always passes `--set global.imageTag=${IMAGE_TAG}` so the deployed image is always a
> pinned SHA, never `latest`.

```bash
helm upgrade janmitra helm/janmitra \
  -f helm/janmitra/values.yaml \
  -f helm/janmitra/values.prod.yaml \
  --set global.imageTag=${GIT_SHA} \
  --namespace janmitra \
  --wait \
  --timeout 15m \
  --atomic  # rolls back automatically on failure
```

---

## Secret Rotation

### Routine rotation

1. Update the secret version in GCP Secret Manager:
   ```bash
   printf 'new-value' | gcloud secrets versions add janmitra-pii-key --data-file=-
   ```
2. ESO syncs within `refreshInterval` (1h in prod, 30m in staging). To force immediate sync:
   ```bash
   kubectl annotate externalsecret janmitra-secrets \
     -n janmitra \
     force-sync=$(date +%s) --overwrite
   ```
3. Force rolling restart to pick up new env vars:
   ```bash
   kubectl rollout restart deployment -n janmitra
   ```

> **Note:** ESO syncing the K8s Secret does **not** automatically restart pods.
> Steps 2+3 are always required to propagate rotated secrets to running containers.
> Let's Encrypt rate limits: the staging ACME endpoint has no rate limit; the prod
> endpoint allows 50 certificates per registered domain per week. Do not cycle prod
> TLS secrets more than a few times per week or you will be rate-limited.

### Secret Rotation — Emergency (key compromise)

If `janmitra-pii-key` (PII encryption key) or `janmitra-jwt-secret` is compromised:

```bash
# 1. Rotate the secret immediately in GCP Secret Manager
printf 'new-emergency-value' | gcloud secrets versions add janmitra-pii-key --data-file=-

# 2. Force ESO to sync immediately (don't wait for refreshInterval)
kubectl annotate externalsecret janmitra-secrets \
  -n janmitra force-sync=$(date +%s) --overwrite

# 3. Rolling restart ALL deployments NOW (don't wait for scheduled maintenance)
kubectl rollout restart deployment -n janmitra

# 4. Watch rollout complete
kubectl rollout status deployment -n janmitra --timeout=5m

# 5. Revoke the OLD secret version in GCP Secret Manager to prevent re-use
gcloud secrets versions disable <OLD_VERSION_NUMBER> --secret=janmitra-pii-key
```

> **PII re-encryption:** Rotating `janmitra-pii-key` does NOT re-encrypt existing
> PII rows in postgres. Existing pgp_sym_encrypt blobs remain encrypted with the
> old key. Schedule a re-encryption migration as a follow-up task. Until that runs,
> reads of old PII rows will fail (decryption error). See Phase 6 runbook.

---

## Automatic Secret Reload (Stakater Reloader — optional)

[Stakater Reloader](https://github.com/stakater/Reloader) watches K8s Secrets and
ConfigMaps and triggers rolling restarts of Deployments when they change.

```bash
helm repo add stakater https://stakater.github.io/stakater-charts
helm install reloader stakater/reloader \
  -n reloader --create-namespace
```

Then upgrade JanMitra with `--set ingress.reloaderEnabled=true`. This adds
`reloader.stakater.com/auto: "true"` to every Deployment's pod template, so pods
restart automatically whenever ESO updates `janmitra-secrets`.

> **Note:** Reloader is opt-in (`ingress.reloaderEnabled=false` by default).
> In production, automatic restarts on secret change may cause brief unavailability.
> Consider enabling it only in staging, or pairing it with PodDisruptionBudgets.

---

## Monitoring

### PodMonitor (kube-prometheus-stack)

When `monitoring.podMonitor.enabled=true`, the chart creates a `PodMonitor`
resource for each service pointing at the `/metrics` endpoint.

To install kube-prometheus-stack:
```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace
```

Then upgrade janmitra with `--set monitoring.podMonitor.enabled=true`.

### ServiceMonitor alternative

If you prefer a `ServiceMonitor` (scrapes the `Service` instead of pods),
set `monitoring.podMonitor.enabled=false` and create your own ServiceMonitor
referencing each service by `app.kubernetes.io/name` label. All services
expose `/metrics` on their main port.

---

## Debugging

```bash
# Check migration job logs
kubectl logs -n janmitra job/janmitra-migrate-1 -c alembic-migrate

# Check Cloud SQL proxy in a pod
kubectl logs -n janmitra deploy/orchestrator -c cloud-sql-proxy

# Check ExternalSecret sync status
kubectl describe externalsecret janmitra-secrets -n janmitra

# Check certificate issuance
kubectl describe certificate janmitra-tls -n janmitra

# Watch all pods come up
kubectl get pods -n janmitra -w
```

---

## Dev (kind / minikube — no GCP)

```bash
# 1. Create a plain K8s Secret from .env
kubectl create secret generic janmitra-secrets \
  -n janmitra-dev \
  --from-env-file=.env

# 2. Install with dev values (ESO disabled, no Cloud SQL proxy, local registry)
helm upgrade --install janmitra helm/janmitra \
  -f helm/janmitra/values.yaml \
  -f helm/janmitra/values.dev.yaml \
  --namespace janmitra-dev --create-namespace
```
