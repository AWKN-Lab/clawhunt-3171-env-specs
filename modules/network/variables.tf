# STUB module network (ClawHunt #3171, S2-INFRA-016).
# Minimal usable interface only: real variable declarations and
# outputs so envs can compose and validate. This is NOT the
# production implementation; production modules are not yet
# connected and must replace this stub before apply.

variable "prefix" {
  description = "Resource name prefix."
  type        = string
}

variable "env" {
  description = "Environment name: dev, test or prod."
  type        = string
}

variable "vpc_cidr" {
  description = "VPC CIDR block."
  type        = string
}
