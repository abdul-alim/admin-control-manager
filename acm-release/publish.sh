#!/usr/bin/env bash
# ---------------------------------------------------------------------------
#  Publish the already-built, signed release to the gh-pages branch.
#  GitHub Pages serves that branch at
#      https://abdul-alim.github.io/admin-control-manager/
#  which is what /etc/acm/update-url points at.
#
#      ./acm-release/release.sh     # build + sign first
#      ./acm-release/publish.sh     # then publish
#
#  Safety: refuses to publish unless the manifest, signature and zip hash all
#  verify and the manifest version matches acm/VERSION. Builds the commit with
#  a throwaway index, so the working tree and current branch are untouched.
# ---------------------------------------------------------------------------
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SITE="$HERE/site"
PUB="$ROOT/acm/release-pub.pem"
VERSION="$(tr -d '[:space:]' < "$ROOT/acm/VERSION")"
BRANCH="${PAGES_BRANCH:-gh-pages}"
REMOTE="${PAGES_REMOTE:-origin}"

for f in latest.json latest.json.sig acm-tool.zip; do
    [ -f "$SITE/$f" ] || { echo "missing $SITE/$f — run ./acm-release/release.sh first" >&2; exit 1; }
done
[ -f "$HERE/get.sh" ] || { echo "missing $HERE/get.sh" >&2; exit 1; }

# --- verify the artifacts before anything leaves the machine -----------------
openssl dgst -sha256 -verify "$PUB" -signature "$SITE/latest.json.sig" "$SITE/latest.json" >/dev/null \
    || { echo "REFUSING: manifest signature does not verify" >&2; exit 1; }

MV="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$SITE/latest.json")"
MS="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$SITE/latest.json")"
[ "$MV" = "$VERSION" ] || { echo "REFUSING: manifest version $MV != acm/VERSION $VERSION" >&2; exit 1; }
ACTUAL="$(python3 - "$SITE/acm-tool.zip" <<'PY'
import hashlib, sys
h = hashlib.sha256()
with open(sys.argv[1], "rb") as fh:
    for chunk in iter(lambda: fh.read(1 << 20), b""):
        h.update(chunk)
print(h.hexdigest())
PY
)"
[ "$ACTUAL" = "$MS" ] || { echo "REFUSING: zip hash $ACTUAL != signed manifest $MS" >&2; exit 1; }

# get.sh pins the public key inline so verification works before anything is
# downloaded; a stale copy after key rotation would break every fresh install.
python3 - "$HERE/get.sh" "$PUB" <<'PY' || exit 1
import sys, re
script = open(sys.argv[1], encoding="utf-8").read()
pem = open(sys.argv[2], encoding="utf-8").read().strip()
m = re.search(r"<<'PEM'\n(.*?)\nPEM", script, re.S)
if not m:
    raise SystemExit("REFUSING: get.sh has no embedded PEM block")
if m.group(1).strip() != pem:
    raise SystemExit("REFUSING: get.sh embedded key does not match acm/release-pub.pem")
PY

cd "$ROOT"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "not a git repository" >&2; exit 1; }
git remote get-url "$REMOTE" >/dev/null 2>&1 || {
    echo "no git remote '$REMOTE' — add one first, e.g." >&2
    echo "  git remote add origin git@github.com:abdul-alim/admin-control-manager.git" >&2
    exit 1
}

# --- build the commit off-branch --------------------------------------------
TMPIDX="$(mktemp -d)/index"
export GIT_INDEX_FILE="$TMPIDX"
# start from the current branch tip so archive/<version>/ accumulates instead of
# being rebuilt from scratch; the live files are overwritten below anyway
if git fetch --quiet "$REMOTE" "$BRANCH" 2>/dev/null; then
    PARENT_SHA="$(git rev-parse FETCH_HEAD)"
    git read-tree "$PARENT_SHA"
else
    PARENT_SHA=""
    git read-tree --empty
fi

add_file() { # path-in-tree  path-on-disk  mode
    local blob
    blob="$(git hash-object -w "$2")"
    git update-index --add --cacheinfo "$3,$blob,$1"
}
add_file get.sh                    "$HERE/get.sh"          100755
add_file latest.json               "$SITE/latest.json"     100644
add_file latest.json.sig           "$SITE/latest.json.sig" 100644
add_file acm-tool.zip              "$SITE/acm-tool.zip"    100644
add_file ".nojekyll"               "/dev/null"             100644
add_file "archive/${VERSION}/acm-tool.zip" "$SITE/acm-tool.zip" 100644

TREE="$(git write-tree)"
unset GIT_INDEX_FILE

# bash 3.2 on macOS chokes on empty "${arr[@]}" under set -u, so branch instead
if [ -n "$PARENT_SHA" ]; then
    COMMIT="$(git commit-tree "$TREE" -p "$PARENT_SHA" -m "Publish ACM $VERSION")"
else
    COMMIT="$(git commit-tree "$TREE" -m "Publish ACM $VERSION")"
fi
git push --quiet "$REMOTE" "$COMMIT:refs/heads/$BRANCH"

BASE="https://abdul-alim.github.io/admin-control-manager"
echo "Published ACM $VERSION to $REMOTE/$BRANCH (commit ${COMMIT:0:12})"
echo
echo "Pages can take ~1 minute. Then verify from the repo root:"
cat <<EOF
  curl -fsSL $BASE/latest.json
  curl -fsSL $BASE/latest.json.sig -o /tmp/latest.json.sig
  curl -fsSL $BASE/latest.json -o /tmp/latest.json
  openssl dgst -sha256 -verify acm/release-pub.pem \\
      -signature /tmp/latest.json.sig /tmp/latest.json
EOF
echo
echo "Note: GitHub Pages must be enabled once for branch '$BRANCH' (Settings -> Pages)."
