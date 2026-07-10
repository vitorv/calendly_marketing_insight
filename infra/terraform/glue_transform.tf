# ---------------------------------------------------------------------------
# Glue transform jobs (Phase 4, FR3/FR5): Bronze -> Silver -> Gold.
# Shares the artifacts bucket + Glue role + catalog database from glue.tf.
# The transform shared package is `transform_common` (distinct from ingestion's
# `common`) shipped via --extra-py-files.
# ---------------------------------------------------------------------------

data "archive_file" "transform_libs" {
  type        = "zip"
  source_dir  = "${path.module}/../../src/transform/glue"
  output_path = "${path.module}/build/transform_libs.zip"
  excludes = [
    "__pycache__",
    "bronze_to_silver.py",
    "silver_to_gold.py",
  ]
}

resource "aws_s3_object" "transform_libs" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/transform_libs.zip"
  source = data.archive_file.transform_libs.output_path
  # source_hash (not etag): the artifacts bucket is SSE-KMS, whose S3 ETag is not the
  # content MD5, so etag=filemd5()/output_md5 would show a phantom diff on every plan
  # (known-issue #8). source_hash detects real content changes without touching the ETag.
  source_hash = data.archive_file.transform_libs.output_md5
}

resource "aws_s3_object" "bronze_to_silver_script" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/bronze_to_silver.py"
  source      = "${path.module}/../../src/transform/glue/bronze_to_silver.py"
  source_hash = filemd5("${path.module}/../../src/transform/glue/bronze_to_silver.py")
}

resource "aws_s3_object" "silver_to_gold_script" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/silver_to_gold.py"
  source      = "${path.module}/../../src/transform/glue/silver_to_gold.py"
  source_hash = filemd5("${path.module}/../../src/transform/glue/silver_to_gold.py")
}

locals {
  transform_common_args = {
    "--job-language"                     = "python"
    "--datalake-formats"                 = "delta"
    "--enable-glue-datacatalog"          = "true"
    "--extra-py-files"                   = "s3://${local.artifacts_bucket}/${aws_s3_object.transform_libs.key}"
    "--TempDir"                          = "s3://${local.artifacts_bucket}/glue/tmp/"
    "--enable-continuous-cloudwatch-log" = "true"
    "--enable-metrics"                   = "true"
    "--glue_database"                    = aws_glue_catalog_database.medallion.name
  }
}

# FR3 — Bronze -> Silver
resource "aws_glue_job" "bronze_to_silver" {
  name              = "${local.name_prefix}-bronze-to-silver"
  role_arn          = aws_iam_role.glue.arn
  glue_version      = var.glue_version
  worker_type       = var.glue_worker_type
  number_of_workers = var.glue_number_of_workers

  command {
    name            = "glueetl"
    python_version  = "3"
    script_location = "s3://${local.artifacts_bucket}/${aws_s3_object.bronze_to_silver_script.key}"
  }

  default_arguments = merge(local.transform_common_args, {
    "--bronze_invitees_path" = local.bronze_invitees_path
    "--bronze_spend_path"    = local.bronze_spend_path
    "--silver_path"          = local.silver_base_path
    "--email_hash_salt"      = var.email_hash_salt
  })
}

# FR5 — Silver -> Gold (the 6 metric tables)
resource "aws_glue_job" "silver_to_gold" {
  name              = "${local.name_prefix}-silver-to-gold"
  role_arn          = aws_iam_role.glue.arn
  glue_version      = var.glue_version
  worker_type       = var.glue_worker_type
  number_of_workers = var.glue_number_of_workers

  command {
    name            = "glueetl"
    python_version  = "3"
    script_location = "s3://${local.artifacts_bucket}/${aws_s3_object.silver_to_gold_script.key}"
  }

  default_arguments = merge(local.transform_common_args, {
    "--silver_path" = local.silver_base_path
    "--gold_path"   = local.gold_base_path
  })
}
