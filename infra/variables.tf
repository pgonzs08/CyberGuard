# ---------------------------------------------------------------------------
# Proyecto y ubicación
# ---------------------------------------------------------------------------
variable "project_id" {
  description = "ID del proyecto de GCP (no el nombre ni el número)."
  type        = string

  validation {
    condition     = length(var.project_id) > 0
    error_message = "project_id no puede estar vacío."
  }
}

variable "region" {
  description = "Región de GCP. Debe ser europea: todos los recursos (VM, discos, copias, bucket y secretos) se crean en ella."
  type        = string
  default     = "europe-west1" # Bélgica. Alternativa más cercana a España: europe-southwest1 (Madrid).

  validation {
    condition     = startswith(var.region, "europe-")
    error_message = "La región debe ser europea (europe-...), para que los datos no salgan de la UE."
  }
}

variable "zone" {
  description = "Zona dentro de la región. Si es null se usa <region>-b."
  type        = string
  default     = null

  validation {
    condition     = var.zone == null || startswith(coalesce(var.zone, ""), "europe-")
    error_message = "La zona debe ser europea (europe-...)."
  }
}

# ---------------------------------------------------------------------------
# Tamaño de la máquina
# ---------------------------------------------------------------------------
variable "machine_type" {
  description = "Tipo de máquina. e2-standard-2 (2 vCPU, 8 GB) deja margen para construir las imágenes en la propia VM."
  type        = string
  default     = "e2-standard-2"
}

variable "boot_disk_gb" {
  description = "Tamaño del disco de arranque (sistema, Docker e imágenes)."
  type        = number
  default     = 40
}

variable "data_disk_gb" {
  description = "Tamaño del disco de datos (MongoDB y Qdrant). Sobrevive a la recreación de la VM."
  type        = number
  default     = 50
}

variable "data_disk_type" {
  description = "Tipo del disco de datos. Qdrant guarda los vectores en disco: se recomienda SSD."
  type        = string
  default     = "pd-balanced"
}

# ---------------------------------------------------------------------------
# Acceso web
# ---------------------------------------------------------------------------
variable "domain" {
  description = "Dominio que apunta a la IP de la VM. Con dominio, Caddy obtiene un certificado HTTPS automáticamente. Vacío = sin dominio propio."
  type        = string
  default     = ""
}

variable "use_sslip_domain" {
  description = "Si no tienes dominio, usa <ip>.sslip.io (servicio de DNS gratuito de terceros) para poder servir HTTPS."
  type        = bool
  default     = false
}

variable "allowed_http_cidrs" {
  description = "Orígenes que pueden acceder a los puertos 80 y 443. Con HTTPS automático, el puerto 80 debe estar abierto a todo Internet."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "ssh_source_ranges" {
  description = "Rangos adicionales con acceso SSH directo. Por defecto solo se accede por IAP (sin SSH abierto a Internet)."
  type        = list(string)
  default     = []
}

# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------
variable "app_source_dir" {
  description = "Directorio raíz del proyecto CyberGuard (el que contiene compose.yml), relativo a este directorio."
  type        = string
  default     = "../CyberGuard"
}

variable "nvidia_api_key" {
  description = "Clave de NVIDIA NIM. Pásala con TF_VAR_nvidia_api_key, nunca en un archivo."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.nvidia_api_key) > 0
    error_message = "nvidia_api_key no puede estar vacía (exporta TF_VAR_nvidia_api_key)."
  }
}

variable "nvidia_embedding_model" {
  description = "Modelo de embeddings de NVIDIA NIM. Debe ser el mismo en toda la vida de la base vectorial."
  type        = string
  default     = "nvidia/nemotron-3.5-embed-8b"
}

variable "nvd_api_key" {
  description = "Clave del NVD (opcional, gratuita). Sin ella el límite de peticiones es muy bajo. Pásala con TF_VAR_nvd_api_key."
  type        = string
  sensitive   = true
  default     = ""
}

variable "nvd_backfill_years" {
  description = "Años de CVEs que se cargan en la primera sincronización. \"all\" carga todo el histórico (muchas horas de embeddings)."
  type        = string
  default     = "2"
}

variable "sync_interval_hours" {
  description = "Cada cuántas horas se sincroniza con el NVD y con MITRE ATT&CK."
  type        = number
  default     = 24
}

# ---------------------------------------------------------------------------
# Migración: VM (Docker Compose) -> Cloud Native (Cloud Run + servicios gestionados)
# ---------------------------------------------------------------------------
variable "enable_vm" {
  description = "Mantiene el despliegue antiguo en la VM. Ponlo a false cuando Cloud Run funcione: Terraform destruirá la VM, su disco de datos (MongoDB y Qdrant locales), los snapshots y el bucket de paquetes."
  type        = bool
  default     = true
}

variable "enable_cloud_run" {
  description = "Crea el despliegue Cloud Native: Cloud Run, Artifact Registry, Cloud Scheduler y Cloud NAT, conectado a MongoDB Atlas y Qdrant Cloud."
  type        = bool
  default     = true
}

# ---------------------------------------------------------------------------
# Cloud Run
# ---------------------------------------------------------------------------
variable "docker_host" {
  description = "Daemon de Docker con el que se construyen las imágenes. null = DOCKER_HOST o el valor por defecto. Windows con Docker Desktop: npipe:////./pipe/dockerDesktopLinuxEngine"
  type        = string
  default     = null
}

variable "backend_max_instances" {
  description = "Máximo de instancias del backend (Cloud Run escala de 0 a este valor)."
  type        = number
  default     = 3
}

variable "frontend_max_instances" {
  description = "Máximo de instancias del frontend."
  type        = number
  default     = 3
}

variable "qdrant_service_max_instances" {
  description = "Máximo de instancias de qdrant_service (búsquedas por gRPC)."
  type        = number
  default     = 3
}

variable "serverless_subnet_cidr" {
  description = "Rango de la subred de salida de Cloud Run (Direct VPC egress). Google recomienda al menos /26."
  type        = string
  default     = "10.10.1.0/24"
}

variable "sync_schedule" {
  description = "Cuándo se lanza la sincronización con el NVD y MITRE ATT&CK (formato cron, zona horaria sync_time_zone)."
  type        = string
  default     = "0 3 * * *"
}

variable "sync_time_zone" {
  description = "Zona horaria de sync_schedule."
  type        = string
  default     = "Europe/Madrid"
}

variable "sync_timeout" {
  description = "Duración máxima de una sincronización. La primera carga (nvd_backfill_years) puede tardar horas; el límite de Cloud Run Jobs es 24 h."
  type        = string
  default     = "86400s"
}

# ---------------------------------------------------------------------------
# MongoDB Atlas (sustituye al contenedor de MongoDB)
# ---------------------------------------------------------------------------
variable "mongodb_uri" {
  description = "Cadena de conexión de MongoDB Atlas (mongodb+srv://usuario:contraseña@...), con la contraseña ya puesta y codificada para URL. Pásala con TF_VAR_mongodb_uri, nunca en un archivo."
  type        = string
  sensitive   = true
  default     = ""
}

variable "mongodb_database" {
  description = "Base de datos de Atlas que usa el backend, si la cadena de conexión no indica ninguna."
  type        = string
  default     = "cyberguard"
}

# ---------------------------------------------------------------------------
# Qdrant Cloud (sustituye al contenedor de Qdrant)
# ---------------------------------------------------------------------------
variable "qdrant_url" {
  description = "Endpoint del clúster de Qdrant Cloud (https://xxxx.<región>.cloud.qdrant.io). Si no incluye puerto se usa el 6333."
  type        = string
  default     = ""

  validation {
    condition     = var.qdrant_url == "" || startswith(var.qdrant_url, "https://")
    error_message = "qdrant_url debe empezar por https://."
  }
}

variable "qdrant_api_key" {
  description = "API key del clúster de Qdrant Cloud. Pásala con TF_VAR_qdrant_api_key, nunca en un archivo."
  type        = string
  sensitive   = true
  default     = ""
}
