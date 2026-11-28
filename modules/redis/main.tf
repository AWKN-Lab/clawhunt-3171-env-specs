# STUB module redis (ClawHunt #3171, S2-INFRA-016).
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
    replicas = var.replicas,
    availability_zones = var.availability_zones,
    log_retention_days = var.log_retention_days,
    vpc_id = var.vpc_id
  }
}
