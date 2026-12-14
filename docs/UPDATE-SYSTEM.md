# Update system

ACM 1.3.0 adds signed self-updates so desks no longer need to re-download and
unzip `acm-tool.zip` for every release.

## Release site protocol

The release site is expected at `https://acm-tool-ext.pages.dev` (Cloudflare
Pages direct upload). `/etc/acm/update-url` on each desk can override it; the
file is created/seeded by `install.sh` and is root-owned.

The site has three files:

| File | Purpose |
|---|---|
| `latest.json` | `{ "version", "sha256", "file", "published" }`. `sha256` is the SHA-256 of the zip; `file` is the package filename (e.g. `acm-tool.zip`). |
| `latest.json.sig` | Detached RSA-SHA256 signature of the exact bytes of `latest.json`. |
| `acm-tool.zip` | The installable ACM package (`acm/` directory at zip root). |

Signing key:

- Private: `acm-release/keys/acm-release-key.pem` (mode 0600, **gitignored**,
  never commit or paste into a session).
- Public: `acm/release-pub.pem`, installed to
  `/usr/local/lib/acm/release-pub.pem`.

If the private key is lost, deployed 1.3.0 clients cannot trust a new key
without a manual reinstall of a build with the new public key.

## Building a release

From the repository root (macOS dev machine or any Linux/macOS with bash,
python3, openssl, zip):

```bash
# 1. edit acm/VERSION, e.g. 1.3.0 -> 1.3.1
./acm-release/release.sh
```

The script:

1. Verifies required source files and that `release-pub.pem` matches the
   private key.
2. Zips regular files in `acm/` under `acm/` (excludes dotfiles and a
   `release/` directory).
3. Computes the zip SHA-256 and writes `acm-release/site/latest.json`.
4. Signs the manifest with `openssl dgst -sha256 -sign` to
   `latest.json.sig` and verifies the signature with the public key.
5. Builds `acm-release/acm-site.zip` containing `latest.json`,
   `latest.json.sig`, and `acm-tool.zip`.
6. Copies the package to `acm-tool.zip` at the repo root for manual installs.

All generated artifacts (`acm-release/site/`, `acm-release/acm-site.zip`,
`*.zip`) are gitignored.

## Publishing to Cloudflare Pages

1. Log in to the Cloudflare account that owns `booking-helper-ext.pages.dev`
   (the same account used for the Booking Helper release site).
2. Workers & Pages → Create → Pages → **Direct Upload**.
3. Project name: **`acm-tool-ext`**; upload
   `acm-release/acm-site.zip` (Create deployment → Production).
4. Verify:

```bash
curl -fsSL https://acm-tool-ext.pages.dev/latest.json
curl -fsSL https://acm-tool-ext.pages.dev/latest.json.sig -o /tmp/latest.json.sig
curl -fsSL https://acm-tool-ext.pages.dev/latest.json -o /tmp/latest.json
openssl dgst -sha256 -verify acm/release-pub.pem \
    -signature /tmp/latest.json.sig /tmp/latest.json
```

The new project is **not created or uploaded yet** as of 2026-12-14. The
local Wrangler OAuth login on the Mac is expired and no `wrangler` CLI was
found on PATH; use the Cloudflare dashboard direct upload, or re-authenticate
the CLI first.

## On-desk update flow

The GUI header shows `v<version>` and a **Check for updates** button.

1. `on_update_clicked` runs `sudo -A /usr/local/lib/acm/acm-helper update-check`
   in a background thread.
2. `acm-helper` fetches `latest.json` and `latest.json.sig` with curl (timeouts
   and retries), verifies the detached signature using `release-pub.pem`,
   validates the JSON fields, and prints:
   - `Installed ACM version: ...`
   - `Available version:     ...`
   - either `UPDATE_AVAILABLE current=<cur> latest=<new>` or
     `Already up to date.`
3. The GUI parses `UPDATE_AVAILABLE` and prompts "Download and install now?".
4. On OK it runs `self-update`:
   - Refuses if the manifest version is not newer (no downgrades; numeric
     component comparison via Python).
   - Downloads the zip with curl and checks SHA-256 against the signed manifest.
   - Extracts with unzip or `python3 -m zipfile -e`.
   - Finds `install.sh` at depth ≤ 2 and runs `bash install.sh` as root.
   - Logs `self-update: <old> -> <new>` and tells the user to restart the app.
5. `install.sh` replaces installed programs atomically (`.new` + `mv -f`),
   refreshes `VERSION` and `release-pub.pem`, and leaves `/etc/acm` state
   untouched.

CLI equivalents as admin:

```bash
sudo /usr/local/lib/acm/acm-helper update-check
sudo /usr/local/lib/acm/acm-helper self-update
```

## Bootstrap and rollback

- The one-time install of 1.3.0 must still use the old manual install
  (`unzip` + `sudo bash install.sh`). After that, updates are in-place.
- If the release site is unreachable, check downloads fail harmlessly; the
  existing installation continues to work.
- There is no downgrade path in the updater; to roll back, manually install an
  older package with `sudo bash install.sh`.
- State in `/etc/acm` (allowlists, download level, update URL, etc.) is not
  touched by updates.

## Local tests performed (1.3.0)

On the dev Mac (no Ubuntu desktop available locally):

- `bash -n` on `acm-helper`, `acm-askpass`, `install.sh`, and
  `acm-release/release.sh` passed.
- `python3` AST/compile check on `admin-control-manager.py` passed.
- A local HTTP fixture with a signed manifest and fake installer verified:
  - `update-check` reports `UPDATE_AVAILABLE 1.2.0 -> 9.9.9`;
  - `self-update` downloads, checks SHA-256, and runs the installer;
  - a tampered manifest fails signature verification and is refused.
- Real GUI/Ubuntu functional testing and Cloudflare publishing remain to be
  done on a Ubuntu test machine.
