locals {
  name = "cyberguard"
  zone = coalesce(var.zone, "${var.region}-b")

  # Despliegues activos (ver enable_vm y enable_cloud_run en variables.tf).
  vm = var.enable_vm ? 1 : 0

  # Recursos de la VM: con enable_vm = false no existen y estos valores son null.
  vm_ip = one(google_compute_address.ip[*].address)

  # Dominio efectivo: el propio, o <ip>.sslip.io si se pidió, o ninguno (HTTP sobre la IP).
  effective_domain = var.domain != "" ? var.domain : (
    var.use_sslip_domain && local.vm_ip != null ? "${replace(coalesce(local.vm_ip, ""), ".", "-")}.sslip.io" : ""
  )
  public_url   = local.effective_domain != "" ? "https://${local.effective_domain}" : "http://${coalesce(local.vm_ip, "0.0.0.0")}"
  site_address = local.effective_domain != "" ? local.effective_domain : ":80"

  app_md5     = one(data.archive_file.app[*].output_md5)
  app_object  = "releases/${local.name}-${coalesce(local.app_md5, "none")}.tar.gz"
  use_nvd_key = nonsensitive(var.nvd_api_key != "")

  # Identificador de la versión desplegada. Cambia con el CÓDIGO, con la CONFIGURACIÓN
  # (dominio, modelo, intervalos...) y con la rotación de los SECRETOS: la VM compara este
  # valor con el que ya tiene y, si difiere, redespliega sola.
  release_id = sha1(join("|", [
    coalesce(local.app_md5, "none"),
    local.public_url,
    local.site_address,
    var.nvidia_embedding_model,
    var.nvd_backfill_years,
    tostring(var.sync_interval_hours),
    google_secret_manager_secret_version.nvidia.version,
    try(google_secret_manager_secret_version.nvd[0].version, "none"),
  ]))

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
    "iap.googleapis.com",
    "oslogin.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

# ---------------------------------------------------------------------------
# Red: solo se abren 80/443 (web) y SSH por IAP. MongoDB, Qdrant y el backend
# no son accesibles desde fuera de la VM.
# ---------------------------------------------------------------------------
resource "google_compute_network" "vpc" {
  name                    = "${local.name}-vpc"
  auto_create_subnetworks = false

  depends_on = [google_project_service.apis]
}

resource "google_compute_subnetwork" "subnet" {
  name                     = "${local.name}-subnet"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true
}

resource "google_compute_address" "ip" {
  count = local.vm

  name         = "${local.name}-ip"
  region       = var.region
  address_type = "EXTERNAL"

  depends_on = [google_project_service.apis]
}

resource "google_compute_firewall" "web" {
  count = local.vm

  name          = "${local.name}-allow-web"
  network       = google_compute_network.vpc.name
  direction     = "INGRESS"
  source_ranges = var.allowed_http_cidrs
  target_tags   = [local.name]

  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }
}

resource "google_compute_firewall" "ssh_iap" {
  count = local.vm

  name      = "${local.name}-allow-ssh-iap"
  network   = google_compute_network.vpc.name
  direction = "INGRESS"
  # 35.235.240.0/20: rango de Identity-Aware Proxy (túnel SSH sin exponer el puerto 22).
  source_ranges = concat(["35.235.240.0/20"], var.ssh_source_ranges)
  target_tags   = [local.name]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

# ---------------------------------------------------------------------------
# Cuenta de servicio de la VM (mínimo privilegio: solo lee su paquete y sus secretos)
# ---------------------------------------------------------------------------
resource "google_service_account" "vm" {
  count = local.vm

  account_id   = "${local.name}-vm"
  display_name = "CyberGuard VM"

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------------------
# Paquete de la aplicación (bucket privado en la región europea)
# ---------------------------------------------------------------------------
data "archive_file" "app" {
  count = local.vm

  type        = "tar.gz"
  source_dir  = var.app_source_dir
  output_path = "${path.module}/cyberguard-app.tar.gz"

  excludes = [
    ".git", ".git/**",
    "infra", "infra/**",
    ".env", "**/.env",
    "**/node_modules", "**/node_modules/**",
    "**/__pycache__", "**/__pycache__/**",
    "**/.venv", "**/.venv/**",
    "**/.vite", "**/.vite/**",
    "**/dist", "**/dist/**",
    "**/app/grpc_gen", "**/app/grpc_gen/**",
    "**/*.pyc",
  ]
}

resource "google_storage_bucket" "releases" {
  count = local.vm

  name                        = "${var.project_id}-${local.name}-releases"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels

  lifecycle_rule {
    condition {
      age = 30
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_object" "app" {
  count = local.vm

  name   = local.app_object
  bucket = google_storage_bucket.releases[0].name
  source = data.archive_file.app[0].output_path
}

resource "google_storage_bucket_iam_member" "vm_reads_releases" {
  count = local.vm

  bucket = google_storage_bucket.releases[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.vm[0].email}"
}

# ---------------------------------------------------------------------------
# Secretos (Secret Manager, replicados SOLO en la región europea elegida)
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

resource "google_secret_manager_secret_iam_member" "vm_reads_nvidia" {
  count = local.vm

  secret_id = google_secret_manager_secret.nvidia.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.vm[0].email}"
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

resource "google_secret_manager_secret_iam_member" "vm_reads_nvd" {
  count     = local.use_nvd_key && var.enable_vm ? 1 : 0
  secret_id = google_secret_manager_secret.nvd[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.vm[0].email}"
}

# ---------------------------------------------------------------------------
# Disco de datos (MongoDB y Qdrant) con copia diaria en la UE
# ---------------------------------------------------------------------------
resource "google_compute_disk" "data" {
  count = local.vm

  name   = "${local.name}-data"
  type   = var.data_disk_type
  zone   = local.zone
  size   = var.data_disk_gb
  labels = local.labels

  depends_on = [google_project_service.apis]
}

resource "google_compute_resource_policy" "daily_snapshots" {
  count = local.vm

  name   = "${local.name}-daily-snapshots"
  region = var.region

  snapshot_schedule_policy {
    schedule {
      daily_schedule {
        days_in_cycle = 1
        start_time    = "03:00"
      }
    }
    retention_policy {
      max_retention_days = 7
    }
    snapshot_properties {
      storage_locations = [var.region]
    }
  }
}

resource "google_compute_disk_resource_policy_attachment" "data" {
  count = local.vm

  name = google_compute_resource_policy.daily_snapshots[0].name
  disk = google_compute_disk.data[0].name
  zone = local.zone
}

# ---------------------------------------------------------------------------
# La VM
# ---------------------------------------------------------------------------
resource "google_compute_instance" "vm" {
  count = local.vm

  name                      = local.name
  machine_type              = var.machine_type
  zone                      = local.zone
  tags                      = [local.name]
  labels                    = local.labels
  allow_stopping_for_update = true

  boot_disk {
    initialize_params {
      image  = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size   = var.boot_disk_gb
      type   = "pd-balanced"
      labels = local.labels
    }
  }

  attached_disk {
    source      = google_compute_disk.data[0].id
    device_name = "cyberguard-data"
  }

  network_interface {
    subnetwork = google_compute_subnetwork.subnet.id

    access_config {
      nat_ip = google_compute_address.ip[0].address
    }
  }

  service_account {
    email  = google_service_account.vm[0].email
    scopes = ["cloud-platform"]
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  # La configuración no secreta viaja en los metadatos. Los secretos NO: la VM los lee
  # de Secret Manager en cada despliegue. `app-version` cambia cuando cambia el código:
  # la VM lo detecta y redespliega sola (ver scripts/deploy.sh).
  metadata = {
    enable-oslogin         = "TRUE"
    startup-script         = file("${path.module}/../CyberGuard/scripts/startup.sh")
    deploy-script          = file("${path.module}/../CyberGuard/scripts/deploy.sh")
    app-version            = local.release_id
    app-bucket             = google_storage_bucket.releases[0].name
    app-object             = google_storage_bucket_object.app[0].name
    secret-nvidia          = google_secret_manager_secret.nvidia.secret_id
    secret-nvd             = local.use_nvd_key ? google_secret_manager_secret.nvd[0].secret_id : "none"
    nvidia-embedding-model = var.nvidia_embedding_model
    nvd-backfill-years     = var.nvd_backfill_years
    sync-interval-hours    = tostring(var.sync_interval_hours)
    public-url             = local.public_url
    site-address           = local.site_address
  }

  # La VM lee estos recursos al arrancar: deben existir y tener permisos antes.
  depends_on = [
    google_secret_manager_secret_version.nvidia,
    google_secret_manager_secret_version.nvd,
    google_secret_manager_secret_iam_member.vm_reads_nvidia,
    google_secret_manager_secret_iam_member.vm_reads_nvd,
    google_storage_bucket_iam_member.vm_reads_releases,
    google_compute_firewall.web,
    google_compute_firewall.ssh_iap,
  ]
}

# ---------------------------------------------------------------------------
# Los recursos de la VM pasaron a depender de var.enable_vm (count). Estos bloques
# indican a Terraform que son los mismos objetos ya desplegados: sin ellos, los
# destruiría y volvería a crear.
# ---------------------------------------------------------------------------
moved {
  from = google_compute_address.ip
  to   = google_compute_address.ip[0]
}

moved {
  from = google_compute_firewall.web
  to   = google_compute_firewall.web[0]
}

moved {
  from = google_compute_firewall.ssh_iap
  to   = google_compute_firewall.ssh_iap[0]
}

moved {
  from = google_service_account.vm
  to   = google_service_account.vm[0]
}

moved {
  from = google_storage_bucket.releases
  to   = google_storage_bucket.releases[0]
}

moved {
  from = google_storage_bucket_object.app
  to   = google_storage_bucket_object.app[0]
}

moved {
  from = google_storage_bucket_iam_member.vm_reads_releases
  to   = google_storage_bucket_iam_member.vm_reads_releases[0]
}

moved {
  from = google_secret_manager_secret_iam_member.vm_reads_nvidia
  to   = google_secret_manager_secret_iam_member.vm_reads_nvidia[0]
}

moved {
  from = google_compute_disk.data
  to   = google_compute_disk.data[0]
}

moved {
  from = google_compute_resource_policy.daily_snapshots
  to   = google_compute_resource_policy.daily_snapshots[0]
}

moved {
  from = google_compute_disk_resource_policy_attachment.data
  to   = google_compute_disk_resource_policy_attachment.data[0]
}

moved {
  from = google_compute_instance.vm
  to   = google_compute_instance.vm[0]
}
