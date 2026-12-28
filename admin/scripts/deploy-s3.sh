#!/usr/bin/env bash
# deploy-s3.sh — Build the Admin UI and sync the output to an S3 static-website bucket.
#
# Required environment variables (never hardcode these — set them in your shell,
# CI secrets, or an AWS credentials profile):
#
#   AWS_ACCESS_KEY_ID       — IAM access key with s3:PutObject / s3:DeleteObject
#   AWS_SECRET_ACCESS_KEY   — Matching secret key
#   AWS_DEFAULT_REGION      — e.g. us-east-1
#   S3_BUCKET               — Bucket name, e.g. deceptiscan-admin
#
#   VITE_API_BASE           — Public address of the API, e.g. https://api.example.com
#                             (never put ADMIN_API_KEY in a VITE_ variable: those are public)
#
# Optional:
#   S3_PREFIX               — Key prefix inside the bucket (default: empty → root)
#   CLOUDFRONT_DIST_ID      — If set, a CloudFront cache invalidation is triggered
#
# Usage:
#   export AWS_ACCESS_KEY_ID=...
#   export AWS_SECRET_ACCESS_KEY=...
#   export AWS_DEFAULT_REGION=us-east-1
#   export S3_BUCKET=your-bucket-name
#   bash admin/scripts/deploy-s3.sh

set -euo pipefail

# ── Validate required env vars ─────────────────────────────────────────────
: "${AWS_ACCESS_KEY_ID:?AWS_ACCESS_KEY_ID must be set}"
: "${AWS_SECRET_ACCESS_KEY:?AWS_SECRET_ACCESS_KEY must be set}"
: "${AWS_DEFAULT_REGION:?AWS_DEFAULT_REGION must be set}"
: "${S3_BUCKET:?S3_BUCKET must be set}"
: "${VITE_API_BASE:?VITE_API_BASE must be set}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ADMIN_DIR="$(dirname "$SCRIPT_DIR")"   # admin/
DIST_DIR="$ADMIN_DIR/dist"

# ── Build ──────────────────────────────────────────────────────────────────
echo "▶ Building Admin UI…"
cd "$ADMIN_DIR"
npm ci --silent
npm run build

echo "▶ Build output: $DIST_DIR"

# ── Sync to S3 ─────────────────────────────────────────────────────────────
S3_TARGET="s3://${S3_BUCKET}/${S3_PREFIX:-}"

echo "▶ Syncing to $S3_TARGET …"

# Long-lived assets (JS/CSS bundles carry content hashes → safe to cache hard)
aws s3 sync "$DIST_DIR" "$S3_TARGET" \
  --delete \
  --cache-control "public,max-age=31536000,immutable" \
  --exclude "index.html" \
  --exclude "*.txt"

# index.html and other entry points must never be stale
aws s3 cp "$DIST_DIR/index.html" "${S3_TARGET}index.html" \
  --cache-control "no-cache,no-store,must-revalidate" \
  --content-type "text/html"

echo "✅ Sync complete."

# ── Optional: CloudFront invalidation ────────────────────────────────────
if [[ -n "${CLOUDFRONT_DIST_ID:-}" ]]; then
  echo "▶ Invalidating CloudFront distribution $CLOUDFRONT_DIST_ID …"
  aws cloudfront create-invalidation \
    --distribution-id "$CLOUDFRONT_DIST_ID" \
    --paths "/*"
  echo "✅ Invalidation triggered."
fi

echo ""
echo "🌐 Website URL: http://${S3_BUCKET}.s3-website-${AWS_DEFAULT_REGION}.amazonaws.com"
