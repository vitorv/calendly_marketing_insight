terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # Remote state (recommended). Fill in and uncomment when a state bucket exists.
  # backend "s3" {
  #   bucket         = "calendly-mktg-tfstate"
  #   key            = "ingestion/terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "calendly-mktg-tflock"
  #   encrypt        = true
  # }
}
