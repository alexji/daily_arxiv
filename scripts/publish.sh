#!/bin/bash
# Replace the gh-pages branch of the public repo with a built site. Used by the GitHub job.
#   publish.sh PUBLIC_REPO_CHECKOUT SITE_DIR
# The branch always holds a single commit, so old versions do not pile up.
set -euo pipefail
site=$(cd "$2" && pwd)
cd "$1"
test -f "$site/index.html"
export GIT_INDEX_FILE="$site.index"
export GIT_AUTHOR_NAME="daily-arxiv" GIT_AUTHOR_EMAIL="daily-arxiv@users.noreply.github.com"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
rm -f "$GIT_INDEX_FILE"
git --work-tree="$site" add -A -f .
tree=$(git write-tree)
rm -f "$GIT_INDEX_FILE"
if git fetch -q --depth 1 origin gh-pages 2>/dev/null; then
  old=$(git rev-parse "FETCH_HEAD^{tree}")
  if [ "$old" = "$tree" ]; then
    echo "Website unchanged"
    exit 0
  fi
fi
commit=$(git commit-tree "$tree" -m "Publish website")
git push -q --force origin "$commit:refs/heads/gh-pages"
echo "Website published"
