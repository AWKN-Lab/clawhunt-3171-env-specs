# STUB module network outputs (see variables.tf header).

output "vpc_id" {
  description = "VPC id (stub value)."
  value       = "${var.prefix}-${var.env}-vpc"
}

output "vpc_cidr" {
  description = "VPC CIDR block."
  value       = var.vpc_cidr
}

output "name" {
  description = "VPC resource name."
  value       = "${var.prefix}-${var.env}-vpc"
}
