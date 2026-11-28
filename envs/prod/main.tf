# ClawHunt #3171 (S2-INFRA-016) — prod environment composition.
# Combines the nine existing modules (network, security_group, postgres,
# redis, oss, kms, bastion, compute, loadbalancer). Module sources are
# local stubs under modules/<name> (STUB: production modules not yet
# connected); values come from terraform.tfvars.example.
# State file for this env is kept separate: terraform-prod.tfstate.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    # Provider is supplied by the deployment account; no third-party
    # data-exfiltration SDK is introduced here.
    random = {
      source  = "hashicorp/random"
      version = ">= 3.0"
    }
  }
  backend "local" {
    path = "terraform-prod.tfstate"
  }
}

variable "prefix" {
  type    = string
  default = "msp"
}

variable "env" {
  type    = string
  default = "prod"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "availability_zones" {
  type    = list(string)
  default = ["fictional-az-a", "fictional-az-b"]
}

variable "db_instance" {
  type    = string
  default = "db.fictional-large"
}

variable "db_ha" {
  type    = bool
  default = true
}

variable "deletion_protection" {
  type    = bool
  default = true
}

variable "public_access" {
  type    = bool
  default = false
}

variable "backup_retention_days" {
  type    = number
  default = 30
}

variable "redis_replicas" {
  type    = number
  default = 2
}

variable "node_count" {
  type    = number
  default = 2
}

variable "log_retention_days" {
  type    = number
  default = 180
}

variable "alert_enabled" {
  type    = bool
  default = true
}

variable "alert_target" {
  type    = string
  default = "prod-oncall-group-fictional"
}

variable "ram_account" {
  type    = string
  default = "ram-msp-prod-fictional"
}

# prod rule, enforced in every env so a bad value can never slip into
# prod by copy-paste: prod must keep deletion protection on.
check "prod_deletion_protection" {
  assert {
    condition     = var.env != "prod" || var.deletion_protection == true
    error_message = "prod deletion_protection must be true"
  }
  assert {
    condition     = var.env != "prod" || var.public_access == false
    error_message = "prod must not enable any public access switch"
  }
}

module "network" {
  source   = "../../modules/network"
  prefix   = var.prefix
  env      = var.env
  vpc_cidr = var.vpc_cidr
}

module "security_group" {
  source        = "../../modules/security_group"
  prefix        = var.prefix
  env           = var.env
  vpc_id        = module.network.vpc_id
  public_access = var.public_access
}

module "postgres" {
  source              = "../../modules/postgres"
  prefix              = var.prefix
  env                 = var.env
  instance_class      = var.db_instance
  ha                  = var.db_ha
  deletion_protection = var.deletion_protection
  backup_retention    = var.backup_retention_days
  availability_zones  = var.availability_zones
  log_retention_days  = var.log_retention_days
  alert_enabled       = var.alert_enabled
  alert_target        = var.alert_target
  vpc_id              = module.network.vpc_id
}

module "redis" {
  source             = "../../modules/redis"
  prefix             = var.prefix
  env                = var.env
  replicas           = var.redis_replicas
  availability_zones = var.availability_zones
  log_retention_days = var.log_retention_days
  vpc_id             = module.network.vpc_id
}

module "oss" {
  source = "../../modules/oss"
  prefix = var.prefix
  env    = var.env
}

module "kms" {
  source = "../../modules/kms"
  prefix = var.prefix
  env    = var.env
}

module "bastion" {
  source   = "../../modules/bastion"
  prefix   = var.prefix
  env      = var.env
  vpc_id   = module.network.vpc_id
  ram_user = var.ram_account
}

module "compute" {
  source             = "../../modules/compute"
  prefix             = var.prefix
  env                = var.env
  node_count         = var.node_count
  availability_zones = var.availability_zones
  log_retention_days = var.log_retention_days
  alert_enabled      = var.alert_enabled
  alert_target       = var.alert_target
  vpc_id             = module.network.vpc_id
}

module "loadbalancer" {
  source             = "../../modules/loadbalancer"
  prefix             = var.prefix
  env                = var.env
  node_count         = var.node_count
  availability_zones = var.availability_zones
  alert_enabled      = var.alert_enabled
  alert_target       = var.alert_target
  public_access      = var.public_access
}

output "vpc_cidr" {
  value = var.vpc_cidr

  # M17: hard Terraform preconditions on the real prod variables (bound
  # from the real tfvars at plan time). A failed precondition fails
  # `terraform plan` outright — unlike the check block, which only warns.
  # Module blocks cannot carry lifecycle in Terraform 1.5.7 ("lifecycle"
  # is a reserved block type there), so the prod outputs host the
  # preconditions, and the postgres / security_group / loadbalancer stub
  # resources carry matching lifecycle preconditions (see modules/*/main.tf).
  precondition {
    condition     = var.env == "prod"
    error_message = "prod environment identity must be prod"
  }
  precondition {
    condition     = var.deletion_protection == true
    error_message = "prod deletion_protection must be true"
  }
  precondition {
    condition     = var.public_access == false
    error_message = "prod public_access must be false"
  }
}

output "resource_names" {
  precondition {
    condition     = var.env == "prod"
    error_message = "prod environment identity must be prod"
  }
  precondition {
    condition     = var.deletion_protection == true
    error_message = "prod deletion_protection must be true"
  }
  precondition {
    condition     = var.public_access == false
    error_message = "prod public_access must be false"
  }

  value = [
    "${var.prefix}-${var.env}-vpc",
    "${var.prefix}-${var.env}-postgres",
    "${var.prefix}-${var.env}-redis",
    "${var.prefix}-${var.env}-compute",
    "${var.prefix}-${var.env}-loadbalancer",
    "${var.prefix}-${var.env}-oss",
    "${var.prefix}-${var.env}-kms",
    "${var.prefix}-${var.env}-bastion",
    "${var.prefix}-${var.env}-security-group",
  ]
}
