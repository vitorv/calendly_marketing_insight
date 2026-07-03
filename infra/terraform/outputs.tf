output "webhook_url" {
  description = "Public Calendly webhook URL. Send this to the SME to create the subscription."
  # $default stage invoke_url ends with "/"; trim it so we don't emit "//webhooks".
  value = "${trimsuffix(aws_apigatewayv2_stage.default.invoke_url, "/")}/webhooks/calendly"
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
