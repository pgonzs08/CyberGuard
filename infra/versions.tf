terraform {
  required_version = ">= 1.5.0"

  # Estado remoto en un bucket de GCS (europeo), compartido con el pipeline de CD.
  # Configuración parcial: el bucket se pasa en `terraform init -backend-config=...`.
  backend "gcs" {}

  required_providers {
    google = {
      source = "hashicorp/google"
      # >= 6.40: invoker_iam_disabled en Cloud Run.
      version = ">= 6.40, < 8.0"
    }
    # Construye las imágenes con el Docker local y las sube a Artifact Registry.
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 4.7"
    }
  }
}

# La autenticación NO se escribe en ningún archivo: el proveedor lee el token de la
# variable de entorno GOOGLE_OAUTH_ACCESS_TOKEN (o, si no existe, de las credenciales
# de `gcloud auth application-default login`). Ver README.md.
provider "google" {
  project = var.project_id
  region  = var.region
}

# Token de corta duración de la identidad con la que se ejecuta Terraform: sirve para
# subir las imágenes a Artifact Registry sin guardar credenciales de Docker.
data "google_client_config" "current" {}

provider "docker" {
  # null = DOCKER_HOST o la configuración por defecto. En Windows con Docker Desktop:
  # docker_host = "npipe:////./pipe/dockerDesktopLinuxEngine"
  host = var.docker_host

  registry_auth {
    address  = "${var.region}-docker.pkg.dev"
    username = "oauth2accesstoken"
    password = data.google_client_config.current.access_token
  }
}
