# STUB module security_group (ClawHunt #3171, S2-INFRA-016).
# No real cloud resources are created here. terraform_data only
# records the inputs so `terraform validate` can check the
# composition; production modules are not yet connected.

terraform {
  required_version = ">= 1.5.0"
}

resource "terraform_data" "stub" {
  # M17: hard lifecycle precondition on the real public-access switch
  # (guard form: dev/test pass vacuously, prod is enforced).
  lifecycle {
    precondition {
      condition     = var.env != "prod" || var.public_access == false
      error_message = "prod public_access must be false"
    }
  }
  input = {
    prefix = var.prefix,
    env = var.env,
    vpc_id = var.vpc_id,
    public_access = var.public_access
  }
}
