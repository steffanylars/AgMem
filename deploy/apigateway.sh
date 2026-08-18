#!/usr/bin/env bash
# Put the deployed Lambda behind a public API Gateway HTTP API.
#
# Some (esp. brand-new) AWS accounts block PUBLIC Lambda *function URLs* — an
# anonymous request returns 403 AccessDeniedException even with a correct
# resource policy. API Gateway HTTP API is the standard public alternative and
# is what we actually used for the live demo.
#
# Usage:  deploy/apigateway.sh   (run after deploy/lambda.sh)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"; cd "$REPO"
set -a; [ -f .env ] && . ./.env; set +a
R="${AWS_REGION:-us-east-1}"; F="${LAMBDA_FUNCTION:-torre-de-control}"
ACC="$(aws sts get-caller-identity --query Account --output text)"

LAMBDA_ARN="$(aws lambda get-function --function-name "$F" --region "$R" --query Configuration.FunctionArn --output text)"

# reuse an existing API named $F if present, else create one integrated with the Lambda
API_ID="$(aws apigatewayv2 get-apis --region "$R" --query "Items[?Name=='$F'].ApiId | [0]" --output text)"
if [ "$API_ID" = "None" ] || [ -z "$API_ID" ]; then
  API_ID="$(aws apigatewayv2 create-api --name "$F" --protocol-type HTTP \
    --target "$LAMBDA_ARN" --region "$R" --query ApiId --output text)"
fi

aws lambda add-permission --function-name "$F" --statement-id apigw-invoke \
  --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:${R}:${ACC}:${API_ID}/*/*" --region "$R" >/dev/null 2>&1 || true

ENDPOINT="$(aws apigatewayv2 get-api --api-id "$API_ID" --region "$R" --query ApiEndpoint --output text)"
echo
echo "PUBLIC API: $ENDPOINT"
echo "test:  curl ${ENDPOINT}/health"
echo "then:  deploy/frontend.sh $ENDPOINT"
