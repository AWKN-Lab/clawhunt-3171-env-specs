# STUB module security_group outputs (see variables.tf header).

output "security_group_id" {
  description = "Security group id (stub value)."
  value       = "${var.prefix}-${var.env}-security-group"
}

output "name" {
  description = "Security group resource name."
  value       = "${var.prefix}-${var.env}-security-group"
}
