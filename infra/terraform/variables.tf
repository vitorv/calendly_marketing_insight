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

# --- Orchestration & scheduling (Phase 6, FR4) -------------------------------

variable "alert_email" {
  description = "Email to subscribe to the pipeline-failure SNS topic. Empty = no subscription created. Set in terraform.tfvars (gitignored). AWS sends a confirmation link that must be clicked."
  type        = string
  default     = ""
}

variable "spend_schedule_cron" {
  description = "EventBridge Scheduler expression for the daily spend pipeline run (UTC). Default ~after the 06:00 EST spend publish."
  type        = string
  default     = "cron(0 12 * * ? *)"
}

variable "spend_schedule_state" {
  description = "ENABLED/DISABLED for the daily spend schedule. Cheap (~1 run/day)."
  type        = string
  default     = "ENABLED"
}

variable "bookings_schedule_rate" {
  description = "EventBridge Scheduler rate expression for the frequent bookings pipeline run."
  type        = string
  default     = "rate(30 minutes)"
}

variable "bookings_schedule_state" {
  description = "ENABLED/DISABLED for the frequent bookings schedule. DISABLED by default: running the full Glue pipeline every 30 min is ~$190/mo. Enable once real bookings flow."
  type        = string
  default     = "DISABLED"
}

# --- Dashboard hosting (Phase 6, FR6) ----------------------------------------

variable "dashboard_desired_count" {
  description = "ECS service desired task count. 0 = Terraform-ready but nothing running (no standing cost). Set to 1 for an on-demand hosted URL."
  type        = number
  default     = 0
}

variable "dashboard_image_tag" {
  description = "ECR image tag the ECS task definition points at."
  type        = string
  default     = "latest"
}

variable "dashboard_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU)."
  type        = string
  default     = "256"
}

variable "dashboard_memory" {
  description = "Fargate task memory (MiB)."
  type        = string
  default     = "512"
}

variable "dashboard_allowed_cidr" {
  description = "CIDR allowed to reach the dashboard on 8501. Default is open; restrict to your IP for a real deployment."
  type        = string
  default     = "0.0.0.0/0"
}
