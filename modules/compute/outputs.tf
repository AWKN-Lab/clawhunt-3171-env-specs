# STUB module compute outputs (see variables.tf header).

output "instance_ids" {
  description = "Compute instance ids (stub value)."
  value       = ["${var.prefix}-${var.env}-compute"]
}

output "name" {
  description = "Compute resource name."
  value       = "${var.prefix}-${var.env}-compute"
}
