#!/usr/bin/env bash
# Build the browser app's Lambda bundle from the repo sources. Output: build/ui.zip
# The bundle needs PyJWT with its crypto extra built for Linux x86_64 (see docs/DEPLOYMENT.md).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/build/ui"
mkdir -p "$root/build"
rm -rf "$out" "$root/build/ui.zip"
mkdir -p "$out"
cp "$root/web/app.py" "$root/web/index.html" "$root/lambda/travel_tools/lambda_function.py" "$out/"
(cd "$out" && zip -q -r "$root/build/ui.zip" .)
echo "built $root/build/ui.zip"
