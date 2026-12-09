#!/usr/bin/env bash
# Pre-push / pre-commit safety check: no secrets, no .env, no large or cached data in git.
# Usage: scripts/prepush_check.sh   (exit 1 on any problem)
set -u
cd "$(git rev-parse --show-toplevel)"
fail=0
files=$(git ls-files; git diff --cached --name-only --diff-filter=AM)
files=$(printf '%s\n' "$files" | sort -u | grep -v '^$')

if printf '%s\n' "$files" | grep -E '(^|/)\.env($|\.)' | grep -v '\.env\.example$'; then
  echo "FAIL: .env-like file tracked/staged"; fail=1; fi
if printf '%s\n' "$files" | grep -E '^data/(cache|raw)/'; then
  echo "FAIL: cache data tracked/staged"; fail=1; fi
if printf '%s\n' "$files" | grep -E 'secrets\.toml$'; then
  echo "FAIL: streamlit secrets tracked"; fail=1; fi
# large files (> 5 MB)
while IFS= read -r f; do
  [ -f "$f" ] || continue
  sz=$(wc -c < "$f")
  if [ "$sz" -gt 5242880 ]; then echo "FAIL: large file $f ($sz bytes)"; fail=1; fi
done <<< "$files"
# key-like strings: CoinGecko keys start with CG-; also generic assignments with a value
# -l prints file names only, never the matching text
if printf '%s\n' "$files" | grep -vE '^(\.env\.example|scripts/prepush_check\.sh)$' \
   | xargs grep -lIE 'CG-[A-Za-z0-9]{16,}|COINGECKO_API_KEY=[^[:space:]$]+' 2>/dev/null; then
  echo "FAIL: possible API key in the files listed above"; fail=1; fi
# the key value from the environment, if loaded, must not appear anywhere tracked
if [ -n "${COINGECKO_API_KEY:-}" ]; then
  if printf '%s\n' "$files" | xargs grep -lIF -- "$COINGECKO_API_KEY" 2>/dev/null; then
    echo "FAIL: env key value found in files listed above"; fail=1; fi
fi
[ "$fail" -eq 0 ] && echo "prepush_check: OK" || echo "prepush_check: FAILED"
exit $fail
