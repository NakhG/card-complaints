#!/usr/bin/env bash
# Publish the built site/ to the gh-pages branch as one fresh commit. Run build.sh first.
set -euo pipefail
cd "$(dirname "$0")/.."
repo="$PWD"
test -f site/index.html || { echo "site/ is missing: run build.sh first" >&2; exit 1; }
src_commit="$(git rev-parse --short HEAD)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cp -r site/. "$tmp/"
touch "$tmp/.nojekyll"
cd "$tmp"
git init -q -b gh-pages
git add -A
git -c user.name="$(git -C "$repo" config user.name)" -c user.email="$(git -C "$repo" config user.email)" \
    commit -q -m "Site built from main at $src_commit"
git push -q --force "$(git -C "$repo" remote get-url origin)" gh-pages:gh-pages
echo "published gh-pages from $src_commit"
