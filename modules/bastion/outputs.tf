# STUB module bastion outputs (see variables.tf header).

output "bastion_id" {
  description = "Bastion host id (stub value)."
  value       = "${var.prefix}-${var.env}-bastion"
}

output "name" {
  description = "Bastion resource name."
  value       = "${var.prefix}-${var.env}-bastion"
}
