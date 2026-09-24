#!/usr/bin/env bash
# Installs the pre-commit secret scan hook into .git/hooks/
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
cp "$repo_root/scripts/pre-commit-secret-scan.sh" "$repo_root/.git/hooks/pre-commit"
chmod +x "$repo_root/.git/hooks/pre-commit"
echo "Installed pre-commit secret scan."