# STUB module postgres (ClawHunt #3171, S2-INFRA-016).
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

variable "instance_class" {
  description = "Database instance class."
  type        = string
}

variable "ha" {
  description = "Whether the database runs primary/standby."
  type        = bool
}

variable "deletion_protection" {
  description = "Deletion protection switch."
  type        = bool
}

variable "backup_retention" {
  description = "Database backup retention in days."
  type        = number
}

variable "availability_zones" {
  description = "Availability zones for primary/standby."
  type        = list(string)
}

variable "log_retention_days" {
  description = "Log retention in days."
  type        = number
}

variable "alert_enabled" {
  description = "Whether alerts are enabled."
  type        = bool
}

variable "alert_target" {
  description = "Alert notification target group."
  type        = string
}

variable "vpc_id" {
  description = "VPC id from the network module."
  type        = string
}
