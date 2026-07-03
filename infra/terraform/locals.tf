data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  name_prefix = "${var.project}-${var.environment}"
  account_id  = data.aws_caller_identity.current.account_id

  # Bucket names are globally unique; suffix with the account id.
  landing_bucket_name   = "${local.name_prefix}-landing-${local.account_id}"
  bronze_bucket_name    = "${local.name_prefix}-bronze-${local.account_id}"
  silver_bucket_name    = "${local.name_prefix}-silver-${local.account_id}"
  gold_bucket_name      = "${local.name_prefix}-gold-${local.account_id}"
  artifacts_bucket_name = "${local.name_prefix}-artifacts-${local.account_id}"

  # Delta table locations. Bronze (Phase 3) + Silver/Gold base paths (Phase 4).
  bronze_spend_path    = "s3://${local.bronze_bucket_name}/spend"
  bronze_invitees_path = "s3://${local.bronze_bucket_name}/calendly_invitees"
  landing_invitees_uri = "s3://${local.landing_bucket_name}/${var.landing_prefix}"
  silver_base_path     = "s3://${local.silver_bucket_name}"
  gold_base_path       = "s3://${local.gold_bucket_name}"

  # Non-empty Glue database warehouse location (fixes known-issue #1 — Delta
  # table registration fails when the database has no location_uri).
  glue_warehouse_uri = "s3://${local.artifacts_bucket_name}/glue-warehouse/"
}
