# STUB module kms outputs (see variables.tf header).

output "key_id" {
  description = "KMS key id (stub value)."
  value       = "${var.prefix}-${var.env}-kms"
}

output "name" {
  description = "KMS resource name."
  value       = "${var.prefix}-${var.env}-kms"
}
