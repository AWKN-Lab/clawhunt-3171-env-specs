# STUB module oss outputs (see variables.tf header).

output "bucket_name" {
  description = "OSS bucket name (stub value)."
  value       = "${var.prefix}-${var.env}-oss"
}

output "name" {
  description = "OSS resource name."
  value       = "${var.prefix}-${var.env}-oss"
}
