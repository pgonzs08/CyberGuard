terraform {
  required_version = ">= 1.5.0"

  # Mismo bucket (europeo) que el stack principal, con otro prefijo:
  #   terraform -chdir=infra/bootstrap init -backend-config="bucket=<bucket>"
  backend "gcs" {
    prefix = "cyberguard/bootstrap"
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.40, < 8.0"
    }
  }
}

# Este stack lo aplica UNA vez una persona con permisos de propietario del proyecto
# (gcloud auth application-default login). El pipeline de CD no tiene acceso a él.
provider "google" {
  project = var.project_id
  region  = var.region
}
