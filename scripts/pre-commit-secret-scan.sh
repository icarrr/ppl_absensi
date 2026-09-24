#!/usr/bin/env bash
# Pre-commit secret scan — runs on staged changes only, zero dependencies.
# Install: scripts/install-hooks.sh
set -euo pipefail

patterns=(
  'gj48fkk39sPpLq2wEe9mZx7vT6uYbNc'
  'super-secret-key'
  'AKIA[0-9A-Z]{16}'
  'ASIA[0-9A-Z]{16}'
  'ghp_[A-Za-z0-9]{30,}'
  'github_pat_[A-Za-z0-9_]{30,}'
  'sk-[A-Za-z0-9]{20,}'
  'xox[bap]-[A-Za-z0-9-]{10,}'
  '-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----'
  '(postgres(ql)?|mysql|redis|amqp|mongodb)://[^@\s:]+:[^@\s]+@'
)

regex=$(IFS='|'; echo "${patterns[*]}")

# Only added lines (^+ but not +++) — a secret removed in the same diff is not a leak.
# Exclude this script's own file: its pattern array intentionally duplicates the
# historical leaked strings as regression tests, which would otherwise self-flag.
hits=$(git diff --cached -U0 --no-color -- . ':(exclude)scripts/pre-commit-secret-scan.sh' | grep '^\+[^+]' | grep -nE "$regex" || true)

if [ -n "$hits" ]; then
  echo "SECRET SCAN FAILED: possible credential in staged changes:"
  echo "$hits"
  echo "Refusing to commit. Remove the secret and use env vars / .env instead."
  exit 1
fi