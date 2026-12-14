# ---------------------------------------------------------------------------
# Despliegue Cloud Native (enable_cloud_run)
# ---------------------------------------------------------------------------
output "cloud_run_url" {
  description = "Dirección pública de CyberGuard en Cloud Run (frontend)."
  value       = one(google_cloud_run_v2_service.frontend[*].uri)
}

output "cloud_run_services" {
  description = "Servicios internos (solo aceptan tráfico interno)."
  value = var.enable_cloud_run ? {
    backend        = google_cloud_run_v2_service.backend[0].uri
    qdrant_service = google_cloud_run_v2_service.qdrant_service[0].uri
  } : null
}

output "nat_ip" {
  description = "IP pública de salida de Cloud Run. Autorízala en MongoDB Atlas (Network Access, <ip>/32) y, si quieres, en los IP permitidos del clúster de Qdrant Cloud."
  value       = one(google_compute_address.nat[*].address)
}

output "sync_run_command" {
  description = "Lanza la sincronización con el NVD y MITRE ATT&CK sin esperar a Cloud Scheduler."
  value       = var.enable_cloud_run ? "gcloud run jobs execute ${google_cloud_run_v2_job.sync[0].name} --region ${var.region} --project ${var.project_id}" : null
}

output "data_location" {
  description = "Región de GCP (Cloud Run, Artifact Registry y secretos). MongoDB Atlas y Qdrant Cloud están en la región elegida al crear cada clúster."
  value       = var.region
}
