# ===========================================================================
# Despliegue Cloud Native de CyberGuard (var.enable_cloud_run)
#
#   Internet ──HTTPS──> frontend (Cloud Run, público)
#                         │  Caddy: SPA + /api/* ──> backend
#                         ▼  (salida por la VPC: el tráfico cuenta como interno)
#                       backend (Cloud Run, solo interno) ──> MongoDB Atlas
#                         │  gRPC + TLS
#                         ▼
#                       qdrant-service (Cloud Run, solo interno) ──> Qdrant Cloud
#                                                                └─> NVIDIA NIM
#   Cloud Scheduler ──> cyberguard-sync (Cloud Run Job): sincroniza NVD y MITRE ATT&CK
#
# Toda la salida a Internet pasa por Cloud NAT con una IP estática (output nat_ip):
# es la IP que hay que autorizar en MongoDB Atlas (y, si se quiere, en Qdrant Cloud).
#
# Las imágenes se construyen con el Docker local y se suben a Artifact Registry.
# Los recursos comunes (APIs, VPC y secretos de NVIDIA y NVD) están en main.tf.
# ===========================================================================

locals {
  run = var.enable_cloud_run ? 1 : 0

  app_dir  = abspath("${path.module}/${var.app_source_dir}")
  registry = "${var.region}-docker.pkg.dev/${var.project_id}/${local.name}"

  # Archivos de los que depende cada imagen: si cambia alguno, se reconstruye y se
  # despliega una nueva revisión. (No se recorren node_modules ni cachés.)
  python_sources = ["app/**", "proto/**", "scripts/**", "requirements.txt", "Dockerfile", ".dockerignore"]
  images = {
    backend        = { dir = "backend", sources = local.python_sources }
    qdrant-service = { dir = "qdrant_service", sources = local.python_sources }
    frontend = {
      dir = "frontend"
      sources = [
        "src/**", "public/**", "index.html", "package.json", "package-lock.json",
        "vite.config.ts", "tsconfig*.json", "Dockerfile", ".dockerignore", "Caddyfile",
      ]
    }
  }
  image_hash = {
    for k, img in local.images : k => sha1(join(",", [
      for f in sort(distinct(flatten([
        for pattern in img.sources : tolist(fileset("${local.app_dir}/${img.dir}", pattern))
      ]))) : "${f}=${filesha1("${local.app_dir}/${img.dir}/${f}")}"
      if !strcontains(f, "__pycache__") && !strcontains(f, "grpc_gen") && !endswith(f, ".pyc")
    ]))
  }
  # Referencia inmutable (por digest) de cada imagen: la que llega del CD (var.images,
  # copiada desde GHCR) o, si no, la construida con el Docker local.
  image = merge(
    { for k, img in docker_registry_image.app : k => "${local.registry}/${k}@${img.sha256_digest}" },
    var.images,
  )

  # Configuración común del servicio qdrant-service y del job de sincronización.
  qdrant_env = {
    QDRANT_CLOUD_URL        = var.qdrant_url
    QDRANT_CVE_COLLECTION   = "cyberguard_cves"
    QDRANT_MITRE_COLLECTION = "cyberguard_mitre_attack"
    QDRANT_LOW_MEMORY       = "true"
    NVIDIA_EMBEDDING_MODEL  = var.nvidia_embedding_model
    NVD_BACKFILL_YEARS      = var.nvd_backfill_years
    MITRE_COLLECTIONS       = "Enterprise ATT&CK"
  }
  # Secretos como variables de entorno, con la versión fijada: al rotar un secreto,
  # Cloud Run despliega una revisión nueva con el valor nuevo.
  qdrant_secrets = merge(
    {
      NVIDIA_API_KEY = { secret = google_secret_manager_secret.nvidia.secret_id, version = google_secret_manager_secret_version.nvidia.version }
      QDRANT_API_KEY = { secret = one(google_secret_manager_secret.qdrant[*].secret_id), version = one(google_secret_manager_secret_version.qdrant[*].version) }
    },
    local.use_nvd_key ? {
      NVD_API_KEY = { secret = google_secret_manager_secret.nvd[0].secret_id, version = google_secret_manager_secret_version.nvd[0].version }
    } : {},
  )

  # Salida de los servicios por la VPC: llamadas internas a *.run.app y salida a
  # Internet por Cloud NAT (IP estática).
  vpc_egress = {
    network    = google_compute_network.vpc.id
    subnetwork = one(google_compute_subnetwork.serverless[*].id)
  }

  run_service_accounts = var.enable_cloud_run ? toset(["frontend", "backend", "qdrant", "scheduler"]) : toset([])
}

# ---------------------------------------------------------------------------
# Imágenes: Artifact Registry + construcción con el Docker local
# ---------------------------------------------------------------------------
resource "google_artifact_registry_repository" "app" {
  count = local.run

  repository_id = local.name
  location      = var.region
  format        = "DOCKER"
  description   = "Imágenes de CyberGuard (Cloud Run)"
  labels        = local.labels

  depends_on = [google_project_service.apis]
}

resource "docker_registry_image" "app" {
  for_each = var.enable_cloud_run ? { for k, v in local.images : k => v if !contains(keys(var.images), k) } : {}

  # La etiqueta es el hash del código: cada cambio genera una imagen nueva.
  name          = "${local.registry}/${each.key}:${substr(local.image_hash[each.key], 0, 12)}"
  keep_remotely = true # las revisiones anteriores de Cloud Run siguen usando su imagen
  triggers      = { source = local.image_hash[each.key] }

  build {
    context  = "${local.app_dir}/${each.value.dir}"
    platform = "linux/amd64"
  }

  depends_on = [google_artifact_registry_repository.app]
}

# ---------------------------------------------------------------------------
# Red: subred para la salida de Cloud Run (Direct VPC egress) y Cloud NAT.
#   - Los servicios salen por la VPC: sus llamadas a otros servicios *.run.app
#     cuentan como tráfico interno, así backend y qdrant-service no se exponen.
#   - Cloud NAT da salida a Internet (MongoDB Atlas, Qdrant Cloud, NVIDIA NIM, NVD,
#     MITRE) con una IP estática.
# ---------------------------------------------------------------------------
resource "google_compute_subnetwork" "serverless" {
  count = local.run

  name                     = "${local.name}-run"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = var.serverless_subnet_cidr
  private_ip_google_access = true
}

resource "google_compute_router" "nat" {
  count = local.run

  name    = "${local.name}-router"
  region  = var.region
  network = google_compute_network.vpc.id
}

# IP pública fija de salida: se autoriza en el Network Access de MongoDB Atlas.
resource "google_compute_address" "nat" {
  count = local.run

  name         = "${local.name}-nat-ip"
  region       = var.region
  address_type = "EXTERNAL"
  labels       = local.labels

  depends_on = [google_project_service.apis]
}

resource "google_compute_router_nat" "nat" {
  count = local.run

  name                               = "${local.name}-nat"
  router                             = google_compute_router.nat[0].name
  region                             = var.region
  nat_ip_allocate_option             = "MANUAL_ONLY"
  nat_ips                            = [google_compute_address.nat[0].self_link]
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"

  subnetwork {
    name                    = google_compute_subnetwork.serverless[0].id
    source_ip_ranges_to_nat = ["ALL_IP_RANGES"]
  }

  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}

# ---------------------------------------------------------------------------
# Secretos de los servicios gestionados (MongoDB Atlas y Qdrant Cloud)
# ---------------------------------------------------------------------------
resource "google_secret_manager_secret" "mongodb" {
  count = local.run

  secret_id = "${local.name}-mongodb-uri"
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

resource "google_secret_manager_secret_version" "mongodb" {
  count = local.run

  secret = google_secret_manager_secret.mongodb[0].id
  # Quita comillas y espacios sobrantes (p. ej. al copiar el valor de un .env):
  # una comilla al final hace que pymongo la tome como nombre de base de datos.
  secret_data = trim(var.mongodb_uri, "\"' \t\r\n")

  lifecycle {
    precondition {
      condition     = can(regex("^mongodb(\\+srv)?://[^\"']+$", trim(var.mongodb_uri, "\"' \t\r\n")))
      error_message = "mongodb_uri debe ser la cadena de conexión de MongoDB Atlas (mongodb+srv://...). Exporta TF_VAR_mongodb_uri."
    }
  }
}

resource "google_secret_manager_secret" "qdrant" {
  count = local.run

  secret_id = "${local.name}-qdrant-api-key"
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

resource "google_secret_manager_secret_version" "qdrant" {
  count = local.run

  secret      = google_secret_manager_secret.qdrant[0].id
  secret_data = var.qdrant_api_key

  lifecycle {
    precondition {
      condition     = var.qdrant_api_key != "" && startswith(var.qdrant_url, "https://")
      error_message = "Faltan los datos de Qdrant Cloud: qdrant_url (endpoint https://...) en terraform.tfvars y la API key en TF_VAR_qdrant_api_key."
    }
  }
}

# ---------------------------------------------------------------------------
# Identidades (una cuenta de servicio por componente, con el mínimo privilegio)
# ---------------------------------------------------------------------------
resource "google_service_account" "run" {
  for_each = local.run_service_accounts

  account_id   = "${local.name}-${each.key}"
  display_name = "CyberGuard ${each.key} (Cloud Run)"

  depends_on = [google_project_service.apis]
}

# backend: cadena de conexión de MongoDB Atlas y clave de NVIDIA NIM.
resource "google_secret_manager_secret_iam_member" "backend_reads_mongodb" {
  count = local.run

  secret_id = google_secret_manager_secret.mongodb[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run["backend"].email}"
}

resource "google_secret_manager_secret_iam_member" "backend_reads_nvidia" {
  count = local.run

  secret_id = google_secret_manager_secret.nvidia.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run["backend"].email}"
}

# qdrant-service y el job de sincronización: NVIDIA NIM, NVD y Qdrant Cloud.
resource "google_secret_manager_secret_iam_member" "qdrant_reads_nvidia" {
  count = local.run

  secret_id = google_secret_manager_secret.nvidia.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run["qdrant"].email}"
}

resource "google_secret_manager_secret_iam_member" "qdrant_reads_nvd" {
  count = local.use_nvd_key && var.enable_cloud_run ? 1 : 0

  secret_id = google_secret_manager_secret.nvd[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run["qdrant"].email}"
}

resource "google_secret_manager_secret_iam_member" "qdrant_reads_qdrant_key" {
  count = local.run

  secret_id = google_secret_manager_secret.qdrant[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run["qdrant"].email}"
}

# ---------------------------------------------------------------------------
# qdrant-service: búsquedas por gRPC (solo tráfico interno)
# ---------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "qdrant_service" {
  count = local.run

  name                 = "${local.name}-qdrant-service"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = true # protegido por red: solo acepta tráfico interno
  deletion_protection  = false
  labels               = local.labels

  template {
    service_account = google_service_account.run["qdrant"].email

    scaling {
      min_instance_count = 0
      max_instance_count = var.qdrant_service_max_instances
    }

    # Salida por Cloud NAT (IP estática que se puede autorizar en Qdrant Cloud).
    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = local.vpc_egress.network
        subnetwork = local.vpc_egress.subnetwork
      }
    }

    containers {
      image = local.image["qdrant-service"]

      # gRPC necesita HTTP/2 de extremo a extremo (h2c) hasta el servidor gRPC.
      ports {
        name           = "h2c"
        container_port = 50051
      }

      resources {
        limits            = { cpu = "1", memory = "1Gi" }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      startup_probe {
        tcp_socket {
          port = 50051
        }
        period_seconds    = 5
        failure_threshold = 24
      }

      # La sincronización no corre aquí (la CPU se congela entre peticiones): la
      # ejecuta el job cyberguard-sync.
      dynamic "env" {
        for_each = merge(local.qdrant_env, { SYNC_ENABLED = "false" })
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = local.qdrant_secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value.secret
              version = env.value.version
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.qdrant_reads_nvidia,
    google_secret_manager_secret_iam_member.qdrant_reads_nvd,
    google_secret_manager_secret_iam_member.qdrant_reads_qdrant_key,
    google_compute_router_nat.nat,
  ]
}

# ---------------------------------------------------------------------------
# backend: API FastAPI (solo tráfico interno; lo llama el frontend)
# ---------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "backend" {
  count = local.run

  name                 = "${local.name}-backend"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = true # protegido por red: solo acepta tráfico interno
  deletion_protection  = false
  labels               = local.labels

  template {
    service_account = google_service_account.run["backend"].email

    scaling {
      min_instance_count = 0
      max_instance_count = var.backend_max_instances
    }

    # Toda la salida por la VPC: así sus llamadas a qdrant-service son internas.
    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = local.vpc_egress.network
        subnetwork = local.vpc_egress.subnetwork
      }
    }

    containers {
      image = local.image["backend"]

      ports {
        container_port = 8000
      }

      resources {
        limits            = { cpu = "1", memory = "2Gi" }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name = "MONGO_URI"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.mongodb[0].secret_id
            version = google_secret_manager_secret_version.mongodb[0].version
          }
        }
      }
      env {
        name  = "MONGO_DB_NAME"
        value = var.mongodb_database
      }
      env {
        name  = "QDRANT_SERVICE_HOST"
        value = trimprefix(google_cloud_run_v2_service.qdrant_service[0].uri, "https://")
      }
      env {
        name  = "QDRANT_SERVICE_PORT"
        value = "443"
      }
      env {
        name  = "QDRANT_SERVICE_TLS"
        value = "true"
      }
      env {
        name = "NVIDIA_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.nvidia.secret_id
            version = google_secret_manager_secret_version.nvidia.version
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.backend_reads_mongodb,
    google_secret_manager_secret_iam_member.backend_reads_nvidia,
    google_compute_router_nat.nat,
  ]
}

# ---------------------------------------------------------------------------
# frontend: SPA + proxy de /api hacia el backend (único servicio público)
# ---------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "frontend" {
  count = local.run

  name                 = "${local.name}-frontend"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = true # web pública
  deletion_protection  = false
  labels               = local.labels

  template {
    service_account = google_service_account.run["frontend"].email

    scaling {
      min_instance_count = 0
      max_instance_count = var.frontend_max_instances
    }

    # Salida por la VPC: las peticiones /api al backend (solo interno) cuentan como internas.
    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = local.vpc_egress.network
        subnetwork = local.vpc_egress.subnetwork
      }
    }

    containers {
      image = local.image["frontend"]

      ports {
        container_port = 8080 # Caddy escucha en $PORT (ver app/frontend/Caddyfile)
      }

      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }

      env {
        name  = "BACKEND_URL"
        value = google_cloud_run_v2_service.backend[0].uri
      }
    }
  }
}

# ---------------------------------------------------------------------------
# Sincronización con el NVD y MITRE ATT&CK: Cloud Run Job + Cloud Scheduler
# ---------------------------------------------------------------------------
resource "google_cloud_run_v2_job" "sync" {
  count = local.run

  name                = "${local.name}-sync"
  location            = var.region
  deletion_protection = false
  labels              = local.labels

  # Lanza una ejecución al crear el job y cada vez que cambia la imagen: la carga
  # inicial empieza sin esperar a Cloud Scheduler.
  start_execution_token = substr(local.image_hash["qdrant-service"], 0, 8)

  template {
    task_count = 1

    template {
      service_account = google_service_account.run["qdrant"].email
      timeout         = var.sync_timeout
      max_retries     = 1

      # Salida por Cloud NAT (IP estática que se puede autorizar en Qdrant Cloud).
      vpc_access {
        egress = "ALL_TRAFFIC"
        network_interfaces {
          network    = local.vpc_egress.network
          subnetwork = local.vpc_egress.subnetwork
        }
      }

      containers {
        image   = local.image["qdrant-service"]
        command = ["python", "-m", "app.sync_job"]

        resources {
          limits = { cpu = "1", memory = "2Gi" }
        }

        dynamic "env" {
          for_each = local.qdrant_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = local.qdrant_secrets
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value.secret
                version = env.value.version
              }
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.qdrant_reads_nvidia,
    google_secret_manager_secret_iam_member.qdrant_reads_nvd,
    google_secret_manager_secret_iam_member.qdrant_reads_qdrant_key,
    google_compute_router_nat.nat,
  ]
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_sync" {
  count = local.run

  name     = google_cloud_run_v2_job.sync[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.run["scheduler"].email}"
}

resource "google_cloud_scheduler_job" "sync" {
  count = local.run

  name        = "${local.name}-sync"
  region      = var.region
  description = "Lanza la sincronización de CyberGuard con el NVD y MITRE ATT&CK"
  schedule    = var.sync_schedule
  time_zone   = var.sync_time_zone

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.sync[0].name}:run"
    headers     = { "Content-Type" = "application/json" }
    body        = base64encode("{}")

    oauth_token {
      service_account_email = google_service_account.run["scheduler"].email
    }
  }

  retry_config {
    retry_count = 1
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_sync]
}
