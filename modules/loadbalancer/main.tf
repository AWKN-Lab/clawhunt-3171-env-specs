# STUB module loadbalancer (ClawHunt #3171, S2-INFRA-016).
# No real cloud resources are created here. terraform_data only
# records the inputs so `terraform validate` can check the
# composition; production modules are not yet connected.

terraform {
  required_version = ">= 1.5.0"
}

resource "terraform_data" "stub" {
  input = {
    prefix = var.prefix,
    env = var.env,
    node_count = var.node_count,
    availability_zones = var.availability_zones,
    alert_enabled = var.alert_enabled,
    alert_target = var.alert_target,
    public_access = var.public_access
  }
}
