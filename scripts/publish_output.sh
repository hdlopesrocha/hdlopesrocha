#!/usr/bin/env bash
# Publish generated heatmap artifacts to a dedicated branch without triggering
# another push workflow run (the workflow only triggers on the default branch).
set -euo pipefail

SRC_DIR="${1:-dist}"
BRANCH="${2:-output}"

if [ ! -d "$SRC_DIR" ]; then
  echo "error: source directory '$SRC_DIR' does not exist" >&2
  exit 1
fi

for required in heatmap.svg hourly-90d.svg data.json index.html; do
  if [ ! -s "$SRC_DIR/$required" ]; then
    echo "error: required artifact '$SRC_DIR/$required' is missing or empty" >&2
    exit 1
  fi
done

REPO_ROOT="$(git rev-parse --show-toplevel)"
case "$SRC_DIR" in
  /*) ;;
  *) SRC_DIR="$REPO_ROOT/$SRC_DIR" ;;
esac
STAGING_PARENT="${RUNNER_TEMP:-/tmp}"
STAGING="$(mktemp -d "$STAGING_PARENT/heatmap-publish.XXXXXX")"

cleanup() {
  cd "$REPO_ROOT" >/dev/null 2>&1 || true
  if git worktree list --porcelain 2>/dev/null | grep -Fq "worktree $STAGING"; then
    git worktree remove --force "$STAGING" >/dev/null 2>&1 || true
  fi
  rm -rf "$STAGING"
  git worktree prune >/dev/null 2>&1 || true
}
trap cleanup EXIT

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
  echo "Updating existing branch '$BRANCH'..."
  git fetch --depth=1 origin "refs/heads/$BRANCH"
  git worktree add --detach "$STAGING" FETCH_HEAD
  cd "$STAGING"
  git rm -rf --quiet .
else
  echo "Creating orphan branch '$BRANCH'..."
  git worktree add --detach "$STAGING" HEAD
  cd "$STAGING"
  git checkout --quiet --orphan "$BRANCH"
  git rm -rf --quiet .
fi

# Remove any leftover untracked files (other than the worktree .git pointer).
find . -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf -- {} +

cp "$SRC_DIR/heatmap.svg" .
cp "$SRC_DIR/hourly-90d.svg" .
cp "$SRC_DIR/data.json" .
cp "$SRC_DIR/index.html" .
if [ -f "$SRC_DIR/.nojekyll" ]; then
  cp "$SRC_DIR/.nojekyll" .
else
  : > .nojekyll
fi

git add -A
if git diff --cached --quiet; then
  echo "No changes to publish on '$BRANCH'."
  exit 0
fi

git commit --quiet -m "Update contribution heatmap"
git push --quiet origin "HEAD:refs/heads/$BRANCH"
echo "Published to branch '$BRANCH'."
