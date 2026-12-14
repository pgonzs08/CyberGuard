locals {
  name        = "cyberguard"
  use_nvd_key = nonsensitive(var.nvd_api_key != "")

  labels = {
    app        = local.name
    managed-by = "terraform"
  }
}

# ---------------------------------------------------------------------------
# APIs necesarias
# ---------------------------------------------------------------------------
resource "google_project_service" "apis" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "cloudscheduler.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

# ---------------------------------------------------------------------------
# Red: VPC propia. La subred de salida de Cloud Run y Cloud NAT están en cloudrun.tf.
# ---------------------------------------------------------------------------
resource "google_compute_network" "vpc" {
  name                    = "${local.name}-vpc"
  auto_create_subnetworks = false

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------------------
# Secretos comunes (Secret Manager, replicados SOLO en la región europea elegida).
# Los de MongoDB Atlas y Qdrant Cloud están en cloudrun.tf.
# ---------------------------------------------------------------------------
resource "google_secret_manager_secret" "nvidia" {
  secret_id = "${local.name}-nvidia-api-key"
  labels    = local.labels

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "nvidia" {
  secret      = google_secret_manager_secret.nvidia.id
  secret_data = var.nvidia_api_key
}

resource "google_secret_manager_secret" "nvd" {
  count     = local.use_nvd_key ? 1 : 0
  secret_id = "${local.name}-nvd-api-key"
  labels    = local.labels

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "nvd" {
  count       = local.use_nvd_key ? 1 : 0
  secret      = google_secret_manager_secret.nvd[0].id
  secret_data = var.nvd_api_key
}
