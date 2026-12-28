#!/bin/bash
# Commit and push the private data repo. Used by the GitHub job.
#   save_data.sh DATA_DIR
set -euo pipefail
cd "$1"
git config user.name "daily-arxiv"
git config user.email "daily-arxiv@users.noreply.github.com"
git add -A
if git diff --cached --quiet; then
  echo "No data changes"
  exit 0
fi
git commit -q -m "Update data"
for attempt in 1 2 3 4 5; do
  if git push -q; then
    echo "Data saved"
    exit 0
  fi
  # A new submission arrived meanwhile. It is a separate file, so rebasing cannot conflict.
  git pull -q --rebase
done
echo "Could not push the data" >&2
exit 1
