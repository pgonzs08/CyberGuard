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
  description = "Región de GCP. Debe ser europea: todos los recursos (Cloud Run, imágenes, red y secretos) se crean en ella."
  type        = string
  default     = "europe-west1" # Bélgica. Alternativa más cercana a España: europe-southwest1 (Madrid).

  validation {
    condition     = startswith(var.region, "europe-")
    error_message = "La región debe ser europea (europe-...), para que los datos no salgan de la UE."
  }
}

# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------
variable "app_source_dir" {
  description = "Directorio con el código de los servicios (backend, frontend, qdrant_service), relativo a este directorio."
  type        = string
  default     = "../app"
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

# ---------------------------------------------------------------------------
# Despliegue Cloud Native (Cloud Run + servicios gestionados)
# ---------------------------------------------------------------------------
variable "enable_cloud_run" {
  description = "Crea el despliegue Cloud Native: Cloud Run, Artifact Registry, Cloud Scheduler y Cloud NAT, conectado a MongoDB Atlas y Qdrant Cloud."
  type        = bool
  default     = true
}

# ---------------------------------------------------------------------------
# Cloud Run
# ---------------------------------------------------------------------------
variable "images" {
  description = "Imágenes ya publicadas (las del pipeline de CD), por servicio: backend, frontend y qdrant-service. Referencia por digest (...@sha256:...). Los servicios que no estén aquí se construyen con el Docker local."
  type        = map(string)
  default     = {}

  validation {
    condition = alltrue([
      for k, v in var.images : contains(["backend", "frontend", "qdrant-service"], k) && can(regex("@sha256:[0-9a-f]{64}$", v))
    ])
    error_message = "images solo admite backend, frontend y qdrant-service, con referencias inmutables (...@sha256:<digest>)."
  }
}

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
