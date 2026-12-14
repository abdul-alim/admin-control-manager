#!/usr/bin/env bash
# ---------------------------------------------------------------------------
#  Build, sign and package an Admin Control Manager release.
#  Run from the folder that contains acm/ and acm-release/, then publish with
#  ./acm-release/publish.sh (pushes the gh-pages branch).
#
#      ./acm-release/release.sh
#
#  Outputs:
#    acm-release/site/acm-tool.zip        the app package (what desks install)
#    acm-release/site/latest.json         version + sha256 manifest
#    acm-release/site/latest.json.sig     RSA signature of the manifest
#    acm-release/acm-site.zip             all-in-one copy of the above three
#    acm-tool.zip                         manual-install copy (workspace root)
# ---------------------------------------------------------------------------
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
APP="$ROOT/acm"
KEY="${ACM_RELEASE_KEY:-$HERE/keys/acm-release-key.pem}"
PUB="$APP/release-pub.pem"
SITE="$HERE/site"
ZIP="$SITE/acm-tool.zip"
SITE_ZIP="$HERE/acm-site.zip"
VERSION="$(tr -d '[:space:]' < "$APP/VERSION")"

for f in acm-helper admin-control-manager.py acm-askpass install.sh README.md ui-preview.html VERSION release-pub.pem; do
    [ -f "$APP/$f" ] || { echo "missing $APP/$f" >&2; exit 1; }
done
[ -f "$KEY" ] || { echo "release signing key missing: $KEY" >&2; exit 1; }
if ! openssl rsa -in "$KEY" -pubout 2>/dev/null | cmp -s - "$PUB"; then
    echo "release public key acm/release-pub.pem does not match $KEY" >&2
    exit 1
fi

mkdir -p "$SITE"
rm -f "$SITE/acm-tool.zip" "$SITE/latest.json" "$SITE/latest.json.sig" "$SITE_ZIP"

python3 - "$APP" "$ZIP" <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("acm/", "")
    for name in sorted(os.listdir(src)):
        if name.startswith(".") or name == "release":
            continue
        p = os.path.join(src, name)
        if os.path.isfile(p):
            z.write(p, "acm/" + name)
PY

SHA="$(python3 - "$ZIP" <<'PY'
import hashlib, sys
h = hashlib.sha256()
with open(sys.argv[1], "rb") as fh:
    for chunk in iter(lambda: fh.read(1 << 20), b""):
        h.update(chunk)
print(h.hexdigest())
PY
)"

python3 - "$VERSION" "$SHA" "$SITE/latest.json" <<'PY'
import datetime, json, sys
ver, sha, out = sys.argv[1:4]
doc = {
    "version": ver,
    "sha256": sha,
    "file": "acm-tool.zip",
    "published": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(doc, fh, indent=2)
    fh.write("\n")
PY

openssl dgst -sha256 -sign "$KEY" -out "$SITE/latest.json.sig" "$SITE/latest.json"
openssl dgst -sha256 -verify "$PUB" -signature "$SITE/latest.json.sig" "$SITE/latest.json" >/dev/null

python3 - "$SITE" "$SITE_ZIP" <<'PY'
import os, sys, zipfile
site, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for name in ("latest.json", "latest.json.sig", "acm-tool.zip"):
        z.write(os.path.join(site, name), name)
PY
cp "$ZIP" "$ROOT/acm-tool.zip"

echo "Built ACM $VERSION"
echo "  package : $ZIP"
echo "  manifest: $SITE/latest.json"
echo "  sha256  : $SHA"
echo "  publish : ./acm-release/publish.sh   (gh-pages branch -> GitHub Pages)"
echo
echo "After publishing verify:"
echo "  curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json"
echo "  curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json.sig -o /tmp/latest.json.sig"
echo "  curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json -o /tmp/latest.json"
echo "  openssl dgst -sha256 -verify acm/release-pub.pem -signature /tmp/latest.json.sig /tmp/latest.json"
