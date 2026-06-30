{{/*
JanMitra Helm umbrella chart — template helpers
*/}}

{{/*
Expand the name of the chart.
*/}}
{{- define "janmitra.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
Truncate at 63 chars because some Kubernetes name fields are limited to this
(e.g. by the DNS naming spec).
*/}}
{{- define "janmitra.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart label value (chart name + version).
*/}}
{{- define "janmitra.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels for all resources.
Usage: {{ include "janmitra.labels" (dict "svcName" "orchestrator" "root" .) }}
*/}}
{{- define "janmitra.labels" -}}
helm.sh/chart: {{ include "janmitra.chart" .root }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
app.kubernetes.io/part-of: janmitra
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/name: {{ .svcName }}
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
{{- end }}

{{/*
Selector labels — used in Deployment spec.selector and Service spec.selector.
Usage: {{ include "janmitra.selectorLabels" (dict "svcName" "orchestrator" "root" .) }}
*/}}
{{- define "janmitra.selectorLabels" -}}
app.kubernetes.io/name: {{ .svcName }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
{{- end }}

{{/*
Full image reference for a given service.
Usage: {{ include "janmitra.image" (dict "svc" .Values.orchestrator "root" .) }}
*/}}
{{- define "janmitra.image" -}}
{{- if not .root.Values.global.imageTag }}
  {{- fail "global.imageTag must be set (e.g. --set global.imageTag=$(git rev-parse --short HEAD)). Deploying with an empty tag is not allowed." }}
{{- end }}
{{- printf "%s/%s:%s" .root.Values.global.imageRegistry .svc.image.repository .root.Values.global.imageTag }}
{{- end }}

{{/*
Pod security context applied to every JanMitra pod (non-root, read-only FS).
*/}}
{{- define "janmitra.podSecurityContext" -}}
runAsNonRoot: true
runAsUser: 1000
runAsGroup: 1000
fsGroup: 1000
seccompProfile:
  type: RuntimeDefault
{{- end }}

{{/*
Container security context.
*/}}
{{- define "janmitra.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop:
    - ALL
{{- end }}

{{/*
Standard emptyDir volume for /tmp (required by readOnlyRootFilesystem=true).
*/}}
{{- define "janmitra.tmpVolume" -}}
- name: tmp
  emptyDir: {}
{{- end }}

{{- define "janmitra.tmpVolumeMount" -}}
- name: tmp
  mountPath: /tmp
{{- end }}

{{/*
Cloud SQL Auth Proxy sidecar container.
Injected into every Deployment when global.cloudSqlProxy.enabled=true.

Background:
  The Cloud SQL Auth Proxy listens on 127.0.0.1:5432 inside the pod.
  Services connect to postgres via DATABASE_URL = "postgresql+asyncpg://user:pass@127.0.0.1:5432/janmitra".
  Workload Identity binds the GCP Service Account to the K8s SA so the proxy
  authenticates to Cloud SQL without any key file.

Workload Identity setup (run once after cluster creation):
  gcloud iam service-accounts create janmitra-sql-proxy \
    --project=<gcpProject>
  gcloud projects add-iam-policy-binding <gcpProject> \
    --member="serviceAccount:janmitra-sql-proxy@<gcpProject>.iam.gserviceaccount.com" \
    --role="roles/cloudsql.client"
  gcloud iam service-accounts add-iam-policy-binding \
    janmitra-sql-proxy@<gcpProject>.iam.gserviceaccount.com \
    --role="roles/iam.workloadIdentityUser" \
    --member="serviceAccount:<gcpProject>.svc.id.goog[janmitra/janmitra]"
  kubectl annotate serviceaccount janmitra \
    -n janmitra \
    iam.gke.io/gcp-service-account=janmitra-sql-proxy@<gcpProject>.iam.gserviceaccount.com

Usage: {{ include "janmitra.cloudSqlProxySidecar" . }}
*/}}
{{- define "janmitra.cloudSqlProxySidecar" -}}
{{- if .Values.global.cloudSqlProxy.enabled }}
- name: cloud-sql-proxy
  image: {{ .Values.global.cloudSqlProxy.image }}
  args:
    - "--structured-logs"
    - "--port=5432"
    - {{ .Values.global.cloudSqlInstanceName | quote }}
  securityContext:
    allowPrivilegeEscalation: false
    readOnlyRootFilesystem: true
    runAsNonRoot: true
    runAsUser: 65532  # nonroot user in distroless
    capabilities:
      drop:
        - ALL
  resources:
    requests:
      cpu: "25m"
      memory: "32Mi"
    limits:
      cpu: "100m"
      memory: "64Mi"
  livenessProbe:
    exec:
      command:
        - /bin/sh
        - -c
        - "ls /proc/1/exe"
    initialDelaySeconds: 5
    periodSeconds: 30
{{- end }}
{{- end }}

{{/*
ServiceAccount name — single SA for all janmitra workloads (workload identity).
*/}}
{{- define "janmitra.serviceAccountName" -}}
janmitra
{{- end }}

{{/*
Readiness probe spec from a service's probes.readiness values.
Usage: {{ include "janmitra.readinessProbe" (dict "probes" .Values.orchestrator.probes "port" 8000) }}
*/}}
{{- define "janmitra.readinessProbe" -}}
readinessProbe:
  httpGet:
    path: {{ .probes.readiness.path }}
    port: {{ .port }}
  initialDelaySeconds: {{ .probes.readiness.initialDelaySeconds }}
  periodSeconds: {{ .probes.readiness.periodSeconds }}
  failureThreshold: {{ .probes.readiness.failureThreshold }}
{{- end }}

{{/*
Liveness probe spec.
Usage: {{ include "janmitra.livenessProbe" (dict "probes" .Values.orchestrator.probes "port" 8000) }}
*/}}
{{- define "janmitra.livenessProbe" -}}
livenessProbe:
  httpGet:
    path: {{ .probes.liveness.path }}
    port: {{ .port }}
  initialDelaySeconds: {{ .probes.liveness.initialDelaySeconds }}
  periodSeconds: {{ .probes.liveness.periodSeconds }}
  failureThreshold: {{ .probes.liveness.failureThreshold }}
{{- end }}

{{/*
envFrom block — mounts the shared janmitra-secrets K8s Secret (populated by
ExternalSecretOperator or manually in dev) and the postgres-config ConfigMap.
*/}}
{{- define "janmitra.envFrom" -}}
envFrom:
  - secretRef:
      name: janmitra-secrets
  - configMapRef:
      name: janmitra-postgres-config
{{- end }}

{{/*
Generic Deployment + Service + optional PodMonitor for a JanMitra backend service.
Usage:
  {{ include "janmitra.serviceDeployment" (dict "svc" .Values.socialRegistry "root" .) }}
*/}}
{{- define "janmitra.serviceDeployment" -}}
{{- $svc := .svc }}
{{- $root := .root }}
{{- if $svc.enabled }}
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ $svc.name }}
  namespace: {{ $root.Values.global.namespace }}
  labels:
    {{- include "janmitra.labels" (dict "svcName" $svc.name "root" $root) | nindent 4 }}
spec:
  replicas: {{ $svc.replicas }}
  selector:
    matchLabels:
      {{- include "janmitra.selectorLabels" (dict "svcName" $svc.name "root" $root) | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "janmitra.labels" (dict "svcName" $svc.name "root" $root) | nindent 8 }}
      annotations:
        checksum/secret: {{ include (print $root.Template.BasePath "/external-secrets.yaml") $root | sha256sum }}
        checksum/config: {{ include (print $root.Template.BasePath "/postgres-config.yaml") $root | sha256sum }}
        {{- if $root.Values.ingress.reloaderEnabled }}
        reloader.stakater.com/auto: "true"
        {{- end }}
    spec:
      serviceAccountName: {{ include "janmitra.serviceAccountName" $root }}
      {{- /* Stakater Reloader: opt-in via ingress.reloaderEnabled=true.
           When enabled, Reloader watches janmitra-secrets and triggers a
           rolling restart of this Deployment whenever ESO syncs new values. */}}
      {{- if $root.Values.ingress.reloaderEnabled }}
      # Reloader annotation is set at pod template level so rollouts are triggered
      # See helm/README.md "Secret Rotation" for Reloader installation instructions.
      {{- end }}
      securityContext:
        {{- include "janmitra.podSecurityContext" $root | nindent 8 }}
      containers:
        - name: {{ $svc.name }}
          image: {{ include "janmitra.image" (dict "svc" $svc "root" $root) }}
          imagePullPolicy: {{ $root.Values.global.imagePullPolicy }}
          ports:
            - name: http
              containerPort: {{ $svc.port }}
              protocol: TCP
          securityContext:
            {{- include "janmitra.containerSecurityContext" $root | nindent 12 }}
          {{- include "janmitra.envFrom" $root | nindent 10 }}
          env:
            {{- range $k, $v := $svc.env }}
            - name: {{ $k }}
              value: {{ $v | quote }}
            {{- end }}
            - name: SERVICE_PORT
              value: {{ $svc.port | quote }}
          {{- include "janmitra.readinessProbe" (dict "probes" $svc.probes "port" $svc.port) | nindent 10 }}
          {{- include "janmitra.livenessProbe" (dict "probes" $svc.probes "port" $svc.port) | nindent 10 }}
          resources:
            {{- toYaml $svc.resources | nindent 12 }}
          volumeMounts:
            {{- include "janmitra.tmpVolumeMount" $root | nindent 12 }}
        {{- include "janmitra.cloudSqlProxySidecar" $root | nindent 8 }}
      volumes:
        {{- include "janmitra.tmpVolume" $root | nindent 8 }}
---
apiVersion: v1
kind: Service
metadata:
  name: {{ $svc.name }}
  namespace: {{ $root.Values.global.namespace }}
  labels:
    {{- include "janmitra.labels" (dict "svcName" $svc.name "root" $root) | nindent 4 }}
spec:
  type: ClusterIP
  selector:
    {{- include "janmitra.selectorLabels" (dict "svcName" $svc.name "root" $root) | nindent 4 }}
  ports:
    - name: http
      port: {{ $svc.port }}
      targetPort: http
      protocol: TCP
{{- if $root.Values.monitoring.podMonitor.enabled }}
---
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: {{ $svc.name }}
  namespace: {{ $root.Values.monitoring.podMonitor.namespace }}
  labels:
    {{- include "janmitra.labels" (dict "svcName" $svc.name "root" $root) | nindent 4 }}
spec:
  selector:
    matchLabels:
      {{- include "janmitra.selectorLabels" (dict "svcName" $svc.name "root" $root) | nindent 6 }}
  namespaceSelector:
    matchNames:
      - {{ $root.Values.global.namespace }}
  podMetricsEndpoints:
    - port: http
      path: /metrics
      interval: {{ $root.Values.monitoring.podMonitor.interval }}
{{- end }}
{{- end }}
{{- end }}
