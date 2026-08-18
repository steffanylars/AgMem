#!/usr/bin/env bash
# Publish the static UI to S3 website hosting, wired to the Lambda function URL.
# Usage:  deploy/frontend.sh <LAMBDA_FUNCTION_URL>
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
set -a; [ -f .env ] && . ./.env; set +a
: "${AWS_REGION:?set AWS_REGION in .env}"

API_URL="${1:-}"
[ -z "$API_URL" ] && { echo "usage: deploy/frontend.sh <lambda-function-url>"; exit 1; }
API_URL="${API_URL%/}"
BUCKET="${FRONTEND_BUCKET:-torre-de-control-web-$(aws sts get-caller-identity --query Account --output text)}"

echo "• ensuring bucket $BUCKET"
aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || \
  aws s3api create-bucket --bucket "$BUCKET" --region "$AWS_REGION" \
    $([ "$AWS_REGION" != "us-east-1" ] && echo "--create-bucket-configuration LocationConstraint=$AWS_REGION")
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false
aws s3 website "s3://$BUCKET" --index-document index.html

echo "• injecting API_BASE and uploading"
tmp="$(mktemp -d)"
sed "s#const API_BASE = \"\";#const API_BASE = \"$API_URL\";#" web/index.html > "$tmp/index.html"
aws s3 cp "$tmp/index.html" "s3://$BUCKET/index.html" --content-type text/html

aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{
  \"Version\":\"2012-10-17\",
  \"Statement\":[{\"Sid\":\"PublicRead\",\"Effect\":\"Allow\",\"Principal\":\"*\",
    \"Action\":\"s3:GetObject\",\"Resource\":\"arn:aws:s3:::$BUCKET/*\"}]}"

echo
echo "FRONTEND: http://${BUCKET}.s3-website.${AWS_REGION}.amazonaws.com"
