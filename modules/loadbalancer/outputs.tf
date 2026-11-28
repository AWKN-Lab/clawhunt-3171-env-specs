# STUB module loadbalancer outputs (see variables.tf header).

output "dns_name" {
  description = "Load balancer DNS name (stub value)."
  value       = "${var.prefix}-${var.env}-loadbalancer.fictional"
}

output "name" {
  description = "Load balancer resource name."
  value       = "${var.prefix}-${var.env}-loadbalancer"
}
