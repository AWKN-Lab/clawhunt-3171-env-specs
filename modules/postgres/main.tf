# STUB module postgres (ClawHunt #3171, S2-INFRA-016).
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
    instance_class = var.instance_class,
    ha = var.ha,
    deletion_protection = var.deletion_protection,
    backup_retention = var.backup_retention,
    availability_zones = var.availability_zones,
    log_retention_days = var.log_retention_days,
    alert_enabled = var.alert_enabled,
    alert_target = var.alert_target,
    vpc_id = var.vpc_id
  }
}
