# STUB module redis outputs (see variables.tf header).

output "endpoint" {
  description = "Redis endpoint (stub value)."
  value       = "${var.prefix}-${var.env}-redis.fictional"
}

output "name" {
  description = "Redis resource name."
  value       = "${var.prefix}-${var.env}-redis"
}
