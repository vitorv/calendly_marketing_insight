output "webhook_url" {
  # CONSOLE-MANAGED API (known-issue #7) — static string, not derived from TF state.
  # The Calendly subscription delivers here as of the 2026-07-10 SME meeting.
  description = "Public Calendly webhook URL (console-managed API mh1ew9i7a3; see known-issue #7)."
  value       = "https://mh1ew9i7a3.execute-api.us-east-1.amazonaws.com/calendly-vitor"
}

output "signing_key_secret_arn" {
  description = "Secrets Manager ARN for the Calendly signing key. Set its value out-of-band."
  value       = aws_secretsmanager_secret.calendly_signing_key.arn
}

output "landing_bucket" {
  description = "Raw webhook landing bucket."
  value       = aws_s3_bucket.this["landing"].id
}

output "bronze_bucket" {
  description = "Bronze Delta bucket."
  value       = aws_s3_bucket.this["bronze"].id
}

output "silver_bucket" {
  description = "Silver Delta bucket."
  value       = aws_s3_bucket.this["silver"].id
}

output "gold_bucket" {
  description = "Gold Delta bucket (the 6 metric tables)."
  value       = aws_s3_bucket.this["gold"].id
}

output "webhook_dlq_url" {
  description = "SQS DLQ URL for failed webhook deliveries."
  value       = aws_sqs_queue.webhook_dlq.url
}

output "glue_database" {
  description = "Glue Data Catalog database for the medallion tables."
  value       = aws_glue_catalog_database.medallion.name
}

output "glue_jobs" {
  description = "Names of all Glue jobs (ingestion + transform)."
  value = {
    spend_ingest     = aws_glue_job.spend_ingest.name
    invitees_bronze  = aws_glue_job.invitees_bronze.name
    bronze_to_silver = aws_glue_job.bronze_to_silver.name
    silver_to_gold   = aws_glue_job.silver_to_gold.name
  }
}

# --- Phase 6: orchestration + dashboard hosting ------------------------------

output "state_machine_arn" {
  description = "Step Functions medallion-pipeline ARN. Start manually with input {\"run_spend\": true|false}."
  value       = aws_sfn_state_machine.medallion.arn
}

output "pipeline_alerts_topic_arn" {
  description = "SNS topic for pipeline-failure alerts. Confirm the email subscription to receive them."
  value       = aws_sns_topic.pipeline_alerts.arn
}

output "schedules" {
  description = "EventBridge Scheduler schedule names + states."
  value = {
    spend_daily       = "${aws_scheduler_schedule.spend_daily.name} (${var.spend_schedule_state})"
    bookings_frequent = "${aws_scheduler_schedule.bookings_frequent.name} (${var.bookings_schedule_state})"
  }
}

output "dashboard_ecr_repository_url" {
  description = "ECR repo to push the Streamlit dashboard image to."
  value       = aws_ecr_repository.dashboard.repository_url
}

output "dashboard_ecs" {
  description = "ECS cluster/service for the dashboard. Scale desired_count to 1 for an on-demand URL."
  value = {
    cluster = aws_ecs_cluster.this.name
    service = aws_ecs_service.dashboard.name
  }
}
