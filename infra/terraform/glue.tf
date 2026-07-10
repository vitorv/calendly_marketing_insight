# ---------------------------------------------------------------------------
# Glue (FR2/FR3) — Bronze ingestion jobs + shared libs + catalog database.
# Scripts are uploaded to the artifacts bucket; the shared `common` package is
# shipped as glue_libs.zip via --extra-py-files. Delta is enabled per-job with
# --datalake-formats=delta.
# ---------------------------------------------------------------------------

data "archive_file" "glue_libs" {
  type        = "zip"
  source_dir  = "${path.module}/../../src/ingestion/glue"
  output_path = "${path.module}/build/glue_libs.zip"
  excludes = [
    "__pycache__",
    "spend_ingest.py",
    "invitees_landing_to_bronze.py",
  ]
}

resource "aws_s3_object" "glue_libs" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/glue_libs.zip"
  source = data.archive_file.glue_libs.output_path
  # source_hash (not etag): artifacts bucket is SSE-KMS — see known-issue #8 and the
  # matching note in glue_transform.tf. Avoids a phantom diff once this object is KMS-encrypted.
  source_hash = data.archive_file.glue_libs.output_md5
}

resource "aws_s3_object" "spend_ingest_script" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/spend_ingest.py"
  source      = "${path.module}/../../src/ingestion/glue/spend_ingest.py"
  source_hash = filemd5("${path.module}/../../src/ingestion/glue/spend_ingest.py")
}

resource "aws_s3_object" "invitees_bronze_script" {
  bucket = aws_s3_bucket.this["artifacts"].id
  key    = "glue/invitees_landing_to_bronze.py"
  source      = "${path.module}/../../src/ingestion/glue/invitees_landing_to_bronze.py"
  source_hash = filemd5("${path.module}/../../src/ingestion/glue/invitees_landing_to_bronze.py")
}

resource "aws_glue_catalog_database" "medallion" {
  name = var.glue_database_name
  # A non-empty location_uri is required for `CREATE TABLE ... USING DELTA
  # LOCATION` registration to resolve a path (known-issue #1). Tables still set
  # their own explicit LOCATION; this is only the database default.
  location_uri = local.glue_warehouse_uri
}

locals {
  artifacts_bucket = aws_s3_bucket.this["artifacts"].id

  glue_common_args = {
    "--job-language"                     = "python"
    "--datalake-formats"                 = "delta"
    "--enable-glue-datacatalog"          = "true" # register Bronze Delta tables in the catalog
    "--extra-py-files"                   = "s3://${local.artifacts_bucket}/${aws_s3_object.glue_libs.key}"
    "--TempDir"                          = "s3://${local.artifacts_bucket}/glue/tmp/"
    "--enable-continuous-cloudwatch-log" = "true"
    "--enable-metrics"                   = "true"
    "--glue_database"                    = aws_glue_catalog_database.medallion.name
  }
}

# FR2 — marketing spend -> bronze.spend
resource "aws_glue_job" "spend_ingest" {
  name              = "${local.name_prefix}-spend-ingest"
  role_arn          = aws_iam_role.glue.arn
  glue_version      = var.glue_version
  worker_type       = var.glue_worker_type
  number_of_workers = var.glue_number_of_workers

  command {
    name            = "glueetl"
    python_version  = "3"
    script_location = "s3://${local.artifacts_bucket}/${aws_s3_object.spend_ingest_script.key}"
  }

  default_arguments = merge(local.glue_common_args, {
    "--bronze_path" = local.bronze_spend_path
    "--mode"        = "latest"
  })
}

# FR1/FR3 — landed webhook JSON -> bronze.calendly_invitees
resource "aws_glue_job" "invitees_bronze" {
  name              = "${local.name_prefix}-invitees-bronze"
  role_arn          = aws_iam_role.glue.arn
  glue_version      = var.glue_version
  worker_type       = var.glue_worker_type
  number_of_workers = var.glue_number_of_workers

  command {
    name            = "glueetl"
    python_version  = "3"
    script_location = "s3://${local.artifacts_bucket}/${aws_s3_object.invitees_bronze_script.key}"
  }

  default_arguments = merge(local.glue_common_args, {
    "--landing_path" = local.landing_invitees_uri
    "--bronze_path"  = local.bronze_invitees_path
  })
}
