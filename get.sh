#!/bin/bash
# ---------------------------------------------------------------------------
#  Admin Control Manager — one-line installer
#
#      curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash
#
#  Downloads the latest signed release, verifies the manifest signature and the
#  package SHA-256 (so a tampered host or archive is refused), then runs the
#  installer. The public key is embedded below, so verification does not depend
#  on anything fetched at the same moment as the payload.
#
#  Safe to re-run: install.sh replaces files atomically and leaves /etc/acm
#  state alone.
# ---------------------------------------------------------------------------
set -euo pipefail

BASE="${ACM_BASE:-https://abdul-alim.github.io/admin-control-manager}"

PUBKEY="$(mktemp)"
T="$(mktemp -d)"
cleanup() { rm -rf "${T:-}" "${PUBKEY:-}"; }
trap cleanup EXIT

cat > "$PUBKEY" <<'PEM'
-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEA57FZZqtm6G5d67pMQy8V
TUg4roKGgt+HwD+JXh1ND3vSTrvorkrWEsUd22Tdp3eYI5qb1T0mzvBdN9n9RGMB
JVlc51aWzXCViCLC9QcmJRSJ/A7pih87kO5LCQH0KZkGNHiW7ercpmEvPFZnyFvH
JhuPB3BGeufdMnbFRBodilZZuIg0zMYerTkI7QEvuNQ/p3nWHs9Knc1PUIKK9URi
30afg6J4DXqRmgf5fb4HDxfIvfTTVoUwlu/wpGqtuO89eG8OWwPXBovwPDZ5vU6t
kEnUzXmQKsBdsKgY3Io18UEtYzlpVGRVhadux10sHOad10ncfySRsmps3KYwlzto
CWq/eR25VJQdIr9DNfSFjBi6hbaeQE3PRrIoYQNXc2Rbu3SbmMCR81MSg3P1bS9I
SWD+iX70ld7GvTnCItBM3xBIgPQGLYCHh0hGQt6SgHy9d3uS35ATaQafP3lNMXq7
QSJ32SS+G5Gf03BI+5O78a+dakrnPH8tisn7rAg7eebrAgMBAAE=
-----END PUBLIC KEY-----
PEM

say() { echo "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || HAVE_SUDO=1

for c in curl openssl python3; do
    command -v "$c" >/dev/null 2>&1 || die "$c is required"
done

say "== fetching release manifest"
curl -fsSL --retry 2 --connect-timeout 10 --max-time 30 -o "$T/latest.json" "$BASE/latest.json" \
    || die "could not reach $BASE/latest.json"
curl -fsSL --retry 2 --connect-timeout 10 --max-time 30 -o "$T/latest.json.sig" "$BASE/latest.json.sig" \
    || die "could not reach $BASE/latest.json.sig"

say "== verifying signature"
openssl dgst -sha256 -verify "$PUBKEY" -signature "$T/latest.json.sig" "$T/latest.json" >/dev/null \
    || die "manifest is not signed by the ACM release key"

read -r VER SHA FILE < <(python3 - "$T/latest.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
print(str(d["version"]), str(d["sha256"]).lower(), str(d.get("file", "acm-tool.zip")))
PY
) || die "malformed manifest"

say "== downloading ACM $VER"
curl -fsSL --retry 2 --connect-timeout 10 --max-time 180 -o "$T/pkg.zip" "$BASE/$FILE" \
    || die "could not download $BASE/$FILE"

ACTUAL="$(python3 - "$T/pkg.zip" <<'PY'
import hashlib, sys
h = hashlib.sha256()
with open(sys.argv[1], "rb") as fh:
    for b in iter(lambda: fh.read(1 << 20), b""):
        h.update(b)
print(h.hexdigest())
PY
)"
[ "$ACTUAL" = "$SHA" ] || die "package hash mismatch (got $ACTUAL, signed $SHA)"

say "== extracting"
python3 -m zipfile -e "$T/pkg.zip" "$T/x" || die "could not extract package"
INSTALL="$(find "$T/x" -maxdepth 2 -name install.sh | head -n1)"
[ -n "$INSTALL" ] || die "package has no install.sh"

say "== installing $VER"
if [ "${HAVE_SUDO:-0}" -eq 1 ] && [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null 2>&1 || die "sudo is required"
    sudo bash "$INSTALL"
else
    bash "$INSTALL"
fi
