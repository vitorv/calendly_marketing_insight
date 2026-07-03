variable "project" {
  description = "Project slug, used as a name prefix for all resources."
  type        = string
  default     = "calendly-mktg"
}

variable "environment" {
  description = "Deployment environment (dev/stg/prod)."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "AWS region. Must be us-east-1 to match the public spend bucket."
  type        = string
  default     = "us-east-1"
}

variable "tags" {
  description = "Extra tags merged into the provider default_tags."
  type        = map(string)
  default     = {}
}

# --- Webhook receiver (FR1) --------------------------------------------------

variable "landing_prefix" {
  description = "S3 key prefix under the landing bucket for raw invitee objects."
  type        = string
  default     = "invitees"
}

variable "lambda_log_level" {
  description = "Log level for the receiver Lambda."
  type        = string
  default     = "INFO"
}

variable "signature_tolerance_seconds" {
  description = "Reject webhook signatures whose timestamp is older than this (0 disables)."
  type        = number
  default     = 300
}

variable "verify_signature" {
  description = "Verify the Calendly HMAC signature. Keep true outside local dev."
  type        = bool
  default     = true
}

# --- Glue (FR2/FR3) ----------------------------------------------------------

variable "glue_version" {
  description = "AWS Glue version (4.0 = Spark 3.3/Py3.10, 5.0 = Spark 3.5/Py3.11). SME to confirm."
  type        = string
  default     = "4.0"
}

variable "glue_worker_type" {
  description = "Glue worker type."
  type        = string
  default     = "G.1X"
}

variable "glue_number_of_workers" {
  description = "Number of Glue workers per job (small data volume => 2)."
  type        = number
  default     = 2
}

variable "glue_database_name" {
  description = "Glue Data Catalog database for the medallion tables."
  type        = string
  default     = "calendly_mktg"
}

variable "email_hash_salt" {
  description = "Salt for the Silver invitee_email_hash (non-critical surrogate). For production, move to Secrets Manager and have the job fetch it."
  type        = string
  default     = "calendly-mktg-dev-change-me"
  sensitive   = true
}
