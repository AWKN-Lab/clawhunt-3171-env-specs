# STUB module postgres outputs (see variables.tf header).

output "endpoint" {
  description = "Database endpoint (stub value)."
  value       = "${var.prefix}-${var.env}-postgres.fictional"
}

output "name" {
  description = "Database resource name."
  value       = "${var.prefix}-${var.env}-postgres"
}
