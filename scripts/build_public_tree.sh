#!/usr/bin/env bash
# Build the public repository from the private development repository (README "Reproducibility").
#
#   bash scripts/build_public_tree.sh <path-to-private-repo> <new-output-folder>
#
# 1. Clones the private repo's committed history (main and tags only; nothing untracked comes along).
# 2. Removes one file from one commit: data/results/trades_public.parquet in the first-results commit 442d8e7
#    (a 12.4 MB table; the next commit adds the 2 MB version). Every other file in every commit is unchanged.
# 3. Checks the result: prereg tags and the run commit keep their hashes, and the rewritten commits get exactly the
#    hashes the README lists. Stops if anything differs.
# 4. Adds one commit that removes the internal working notes from the published tree and ignores them.
# It never pushes and never touches the private repo.
set -euo pipefail

SRC=$(cd "${1:?private repo path}" && pwd)
OUT=${2:?output folder}
[ -e "$OUT" ] && { echo "refusing: $OUT already exists"; exit 1; }

FIRST_RESULTS=442d8e7
BLOB=data/results/trades_public.parquet
# old (private) -> new (public) hashes, as listed in README "Reproducibility"
EXPECTED="442d8e7:2689742 34325e0:bd58585 6bc3126:3690e8f 63fbc1b:c56f407 9d31772:9f1ff35"
UNCHANGED="prereg-v1 prereg-v2 prereg-v2.1 prereg-v2.2 prereg-v2.3 7972fd9"
INTERNAL_NOTES="notes/STATUS.md notes/DEPLOY.md notes/SUBMIT_FORM.md notes/X_POST.md notes/DEMO_SCRIPT.md
notes/PUBLIC_CUTOVER_STEPS.md notes/00_rules_2026-12-09.md"

git clone --quiet --no-local --branch main "$SRC" "$OUT"
cd "$OUT"
git remote remove origin
src_rev() { git -C "$SRC" rev-parse --short=7 "$1^{commit}"; }

FULL=$(git rev-parse "$FIRST_RESULTS^{commit}")
FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch --index-filter \
  "if [ \"\$GIT_COMMIT\" = $FULL ]; then git rm -q --cached --ignore-unmatch $BLOB; fi" \
  --tag-name-filter cat -- --all >/dev/null 2>&1
git for-each-ref --format='%(refname)' refs/original | xargs -n1 git update-ref -d
git reflog expire --expire=now --all
git gc --quiet --prune=now

fail=0
for ref in $UNCHANGED; do
  a=$(src_rev "$ref"); b=$(git rev-parse --short=7 "$ref^{commit}")
  [ "$a" = "$b" ] && echo "unchanged  $ref $b" || { echo "CHANGED    $ref $a -> $b"; fail=1; }
done
for pair in $EXPECTED; do
  old=${pair%%:*}; want=${pair##*:}
  key=$(git -C "$SRC" log -1 --format='%at %s' "$old")
  got=$(git log --all --format='%h %at %s' --abbrev=7 | grep -F " $key" | head -1 | cut -d' ' -f1)
  [ "$got" = "$want" ] && echo "rewritten  $old -> $got" || { echo "MISMATCH   $old -> $got (README says $want)"; fail=1; }
done
big=$(git rev-list --objects --all | git cat-file --batch-check='%(objecttype) %(objectsize) %(rest)' \
      | awk '$1 == "blob" && $2 > 5000000 {print $3, $2}')
[ -z "$big" ] && echo "no blob above 5 MB in any commit" || { echo "BLOB ABOVE 5 MB: $big"; fail=1; }
[ "$fail" = 0 ] || { echo "stopped: the rewrite does not match the README"; exit 1; }

# shellcheck disable=SC2086
git rm -q --ignore-unmatch $INTERNAL_NOTES
cat >> .gitignore <<'EOF'

# internal working notes (kept in the private development repo)
notes/STATUS.md
notes/DEPLOY.md
notes/SUBMIT_FORM.md
notes/X_POST.md
notes/DEMO_SCRIPT.md
notes/PUBLIC_CUTOVER_STEPS.md
notes/00_rules_*.md
notes/FABLE_*
EOF
git add .gitignore
git commit -q -m "Public release tree: remove internal working notes

The history up to here is the private development history with one file removed from one commit
(README, Reproducibility; scripts/build_public_tree.sh).

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
echo "built $OUT at $(git rev-parse --short HEAD) from private main $(src_rev main)"
