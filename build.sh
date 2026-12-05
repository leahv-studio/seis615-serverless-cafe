#!/usr/bin/env bash
# =============================================================================
# build.sh - Packages the café Lambda function into a deployment zip
#
# Run this script from the cafe-serverless/ directory:
#   cd /path/to/cafe-serverless
#   bash build.sh
#
# Output: build/cafe-app.zip
#
# What goes into the zip:
#   lambda_function.py        - the Lambda handler
#   images/                   - all café images served by the function
#
# boto3 and the entire Python standard library are already built into the
# Lambda execution environment, so no pip install step is needed.
# =============================================================================

set -e   # stop immediately if any command fails

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"   # absolute path to this script's folder
BUILD_DIR="$SCRIPT_DIR/build"
ZIP_FILE="$BUILD_DIR/cafe-app.zip"
STAGE_DIR="$BUILD_DIR/stage"

echo "==> Cleaning previous build..."
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"

echo "==> Copying Lambda function..."
cp "$SCRIPT_DIR/lambda_function.py" "$STAGE_DIR/"

echo "==> Copying images..."
# Images live in reference/cafe/images/ in this repo.
# They are copied into images/ at the zip root so the function can find them
# at /var/task/images/ inside Lambda.
mkdir -p "$STAGE_DIR/images"
cp "$SCRIPT_DIR/reference/cafe/images/"* "$STAGE_DIR/images/"

echo "==> Creating zip..."
mkdir -p "$BUILD_DIR"
# -j would strip paths; we use -r to preserve the images/ subdirectory
cd "$STAGE_DIR"
zip -r "$ZIP_FILE" .

echo ""
echo "==> Done!  Deployment package:"
ls -lh "$ZIP_FILE"
echo ""
echo "Upload this file when creating/updating your Lambda function in the console."
echo "Handler: lambda_function.lambda_handler"
