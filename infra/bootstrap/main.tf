# ===========================================================================
# Identidad del pipeline de CD (Hito 4)
#
#   GitHub Actions (cd.yml, rama main) ──token OIDC──> Workload Identity Federation
#                                                        │ (sin claves de larga duración)
#                                                        ▼
#                                         cyberguard-cd@<proyecto>.iam.gserviceaccount.com
#                                         (solo los roles que necesita Terraform)
#
# Requiere que el stack principal (infra/) ya esté aplicado: concede permisos sobre
# recursos que crea él (cuentas de servicio de Cloud Run, Artifact Registry, secretos).
# ===========================================================================

locals {
  name = "cyberguard"

  # Únicos roles a nivel de proyecto. Todo lo demás se concede sobre el recurso concreto.
  #   run.admin              servicios y job de Cloud Run (incluida su política IAM)
  #   compute.networkAdmin   VPC, subred, router, IP estática y Cloud NAT
  #   cloudscheduler.admin   disparador diario de la sincronización
  #   iam.serviceAccountViewer  LEER las cuentas de servicio (no crearlas ni darse permisos)
  #   serviceusage.serviceUsageViewer  LEER las APIs activas (no activar otras)
  # Fuera a propósito: owner/editor, iam.serviceAccountAdmin, resourcemanager.projectIamAdmin
  # (permitirían escalar privilegios) y secretmanager.admin a nivel de proyecto.
  project_roles = toset([
    "roles/run.admin",
    "roles/compute.networkAdmin",
    "roles/cloudscheduler.admin",
    "roles/iam.serviceAccountViewer",
    "roles/serviceusage.serviceUsageViewer",
  ])

  # Cuentas de servicio con las que se ejecuta cada componente en Cloud Run.
  runtime_service_accounts = toset(["frontend", "backend", "qdrant", "scheduler"])

  # Condición del proveedor OIDC: solo este repositorio, esta rama y este workflow.
  allowed_workflow = "${var.github_repository}/${var.cd_workflow_path}@refs/heads/${var.deploy_branch}"
}

# ---------------------------------------------------------------------------
# APIs para intercambiar el token de GitHub por uno de Google
# ---------------------------------------------------------------------------
resource "google_project_service" "wif" {
  for_each = toset([
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

# ---------------------------------------------------------------------------
# Workload Identity Federation (OIDC de GitHub Actions)
# ---------------------------------------------------------------------------
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-actions"
  display_name              = "GitHub Actions"
  description               = "Identidades federadas de los workflows de GitHub Actions"

  depends_on = [google_project_service.wif]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "${local.name}-cd"
  display_name                       = "CyberGuard CD"

  attribute_mapping = {
    "google.subject"         = "assertion.sub"
    "attribute.repository"   = "assertion.repository"
    "attribute.ref"          = "assertion.ref"
    "attribute.workflow_ref" = "assertion.job_workflow_ref"
  }

  # Cualquier otro repositorio, rama, PR o workflow es rechazado por Google antes
  # de emitir ninguna credencial.
  attribute_condition = join(" && ", [
    "assertion.repository == '${var.github_repository}'",
    "assertion.ref == 'refs/heads/${var.deploy_branch}'",
    "assertion.job_workflow_ref == '${local.allowed_workflow}'",
  ])

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

# ---------------------------------------------------------------------------
# Cuenta de servicio del CD
# ---------------------------------------------------------------------------
resource "google_service_account" "cd" {
  account_id   = "${local.name}-cd"
  display_name = "CyberGuard CD (GitHub Actions)"
  description  = "La usa solo ${local.allowed_workflow} mediante Workload Identity Federation"
}

# Solo las identidades federadas de este repositorio pueden actuar como la cuenta.
resource "google_service_account_iam_member" "cd_wif" {
  service_account_id = google_service_account.cd.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "cd" {
  for_each = local.project_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.cd.email}"
}

# Desplegar Cloud Run con una cuenta de servicio exige "actuar como" ella: se concede
# solo sobre las cuatro cuentas de CyberGuard, no sobre todas las del proyecto.
data "google_service_account" "runtime" {
  for_each = local.runtime_service_accounts

  account_id = "${local.name}-${each.key}"
}

resource "google_service_account_iam_member" "cd_acts_as_runtime" {
  for_each = local.runtime_service_accounts

  service_account_id = data.google_service_account.runtime[each.key].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.cd.email}"
}

# Subir imágenes SOLO al repositorio de CyberGuard en Artifact Registry.
resource "google_artifact_registry_repository_iam_member" "cd_push" {
  location   = var.region
  repository = local.name
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.cd.email}"
}

# Administrar SOLO los secretos de CyberGuard (no puede leer otros del proyecto).
data "google_secret_manager_secret" "app" {
  for_each = toset(var.app_secret_ids)

  secret_id = each.value
}

resource "google_secret_manager_secret_iam_member" "cd_manages_secret" {
  for_each = data.google_secret_manager_secret.app

  secret_id = each.value.id
  role      = "roles/secretmanager.admin"
  member    = "serviceAccount:${google_service_account.cd.email}"
}

# ---------------------------------------------------------------------------
# Estado de Terraform (bucket europeo, creado previamente)
# ---------------------------------------------------------------------------
data "google_storage_bucket" "state" {
  name = var.state_bucket

  lifecycle {
    # RGPD: el estado contiene secretos en claro; no se acepta un bucket fuera de la UE.
    postcondition {
      condition     = can(regex("^(EU|EUR[0-9]+|EUROPE-.+)$", upper(self.location)))
      error_message = "El bucket del estado de Terraform debe estar en la UE (EU, EUR4 o europe-*)."
    }
  }
}

check "state_bucket_hardening" {
  assert {
    condition     = length(data.google_storage_bucket.state.versioning) > 0 && data.google_storage_bucket.state.versioning[0].enabled
    error_message = "Recomendado: activa el versionado del bucket del estado (gcloud storage buckets update gs://<bucket> --versioning)."
  }
  assert {
    condition     = data.google_storage_bucket.state.uniform_bucket_level_access
    error_message = "Recomendado: activa el acceso uniforme a nivel de bucket (--uniform-bucket-level-access)."
  }
}

# Leer y escribir objetos (estado y bloqueo) SOLO en este bucket.
resource "google_storage_bucket_iam_member" "cd_state" {
  bucket = data.google_storage_bucket.state.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.cd.email}"
}
