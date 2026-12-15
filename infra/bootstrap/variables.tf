variable "project_id" {
  description = "ID del proyecto de GCP (el mismo que en infra/terraform.tfvars)."
  type        = string
}

variable "region" {
  description = "Región europea donde está desplegado CyberGuard (la misma que en el stack principal)."
  type        = string
  default     = "europe-west1"

  validation {
    condition     = startswith(var.region, "europe-")
    error_message = "La región debe ser europea (europe-...), para que los datos no salgan de la UE."
  }
}

variable "github_repository" {
  description = "Repositorio de GitHub (propietario/nombre) cuyo pipeline de CD puede desplegar."
  type        = string
  default     = "pgonzs08/CyberGuard"

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository debe tener el formato propietario/nombre."
  }
}

variable "deploy_branch" {
  description = "Única rama desde la que el CD puede obtener credenciales."
  type        = string
  default     = "main"
}

variable "cd_workflow_path" {
  description = "Único workflow que puede obtener credenciales (ruta dentro del repositorio)."
  type        = string
  default     = ".github/workflows/cd.yml"
}

variable "state_bucket" {
  description = "Bucket de GCS con el estado de Terraform (debe estar en la UE)."
  type        = string
}

variable "app_secret_ids" {
  description = "Secretos de Secret Manager que gestiona el stack principal: la cuenta de CD solo puede administrar estos."
  type        = list(string)
  default = [
    "cyberguard-nvidia-api-key",
    "cyberguard-nvd-api-key",
    "cyberguard-mongodb-uri",
    "cyberguard-qdrant-api-key",
  ]
}
