output "workload_identity_provider" {
  description = "Valor del secreto GCP_WORKLOAD_IDENTITY_PROVIDER en GitHub."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "service_account" {
  description = "Valor del secreto GCP_SERVICE_ACCOUNT en GitHub."
  value       = google_service_account.cd.email
}

output "github_setup_commands" {
  description = "Comandos de GitHub CLI para configurar los secretos y variables del CD (los TF_VAR_* se piden por teclado)."
  value       = <<-EOT
    gh secret set GCP_WORKLOAD_IDENTITY_PROVIDER --repo ${var.github_repository} --body "${google_iam_workload_identity_pool_provider.github.name}"
    gh secret set GCP_SERVICE_ACCOUNT --repo ${var.github_repository} --body "${google_service_account.cd.email}"
    gh secret set TF_VAR_NVIDIA_API_KEY --repo ${var.github_repository}
    gh secret set TF_VAR_NVD_API_KEY --repo ${var.github_repository}
    gh secret set TF_VAR_MONGODB_URI --repo ${var.github_repository}
    gh secret set TF_VAR_QDRANT_API_KEY --repo ${var.github_repository}
    gh variable set GCP_PROJECT_ID --repo ${var.github_repository} --body "${var.project_id}"
    gh variable set GCP_REGION --repo ${var.github_repository} --body "${var.region}"
    gh variable set TF_STATE_BUCKET --repo ${var.github_repository} --body "${var.state_bucket}"
    gh variable set QDRANT_URL --repo ${var.github_repository} --body "<endpoint de Qdrant Cloud>"
  EOT
}
