# Update system

ACM 1.3.0 adds signed self-updates so desks no longer need to re-download and
unzip `acm-tool.zip` for every release.

## Release site protocol

The release site is served by **GitHub Pages** from the `gh-pages` branch of
this repository, at `https://abdul-alim.github.io/admin-control-manager/`.
`/etc/acm/update-url` on each desk can override it; the file is created/seeded
by `install.sh` and is root-owned.

The updater does not care who hosts the files: it fetches `$BASE/<name>` over
HTTPS and trusts only the signature, so moving hosts later is a URL change, not
a code change. The URL is baked into `/etc/acm/update-url` on every installed
desk, though, so changing it means editing that file as root on each desk.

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

If the private key is lost, already-deployed clients cannot trust a new key
without a manual reinstall of a build with the new public key.

## Building a release

From the repository root (macOS dev machine or any Linux/macOS with bash,
python3, openssl, zip):

```bash
# 1. edit acm/VERSION, e.g. 1.3.0 -> 1.3.1, and add a CHANGELOG entry
./acm-release/release.sh
```

Then publish it with `./acm-release/publish.sh` (see the GitHub Pages section).
`release.sh` only builds local files; nothing is pushed by it.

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

## Publishing to GitHub Pages

The repository is **public**: GitHub Pages on a private repo needs a paid plan,
and the source is not sensitive (only the private key is, and it stays out of
git).

One-time setup:

1. Create the GitHub repo `abdul-alim/admin-control-manager` and push `main`.
2. Settings → Pages → Source **Deploy from a branch** → Branch `gh-pages`,
   folder `/ (root)`. The branch is created by the first publish.
3. Confirm `https://abdul-alim.github.io/admin-control-manager/latest.json`
   responds.

Every release after that:

```bash
# 1. bump acm/VERSION, update CHANGELOG.md, commit
./acm-release/release.sh     # build + sign
./acm-release/publish.sh     # verify, commit to gh-pages, push
```

`publish.sh` refuses to run unless the manifest signature verifies, the
manifest version equals `acm/VERSION`, the zip hash equals the signed
`sha256`, and the public key embedded in `get.sh` still matches
`acm/release-pub.pem` (a stale embedded key would break every fresh install). It builds the commit with a throwaway index, so your working tree and
current branch are untouched, and it keeps old packages under
`archive/<version>/` on `gh-pages`.

Verify the live site after the push (Pages takes ~1 minute):

```bash
curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json
curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json.sig -o /tmp/latest.json.sig
curl -fsSL https://abdul-alim.github.io/admin-control-manager/latest.json -o /tmp/latest.json
openssl dgst -sha256 -verify acm/release-pub.pem \
    -signature /tmp/latest.json.sig /tmp/latest.json
```

The branch holds `.nojekyll` so Pages serves the files verbatim. GitHub Pages
is public and unauthenticated — anyone can read the manifest and package, which
is fine: they are public by design, and the signature is what makes them
trustworthy.

## Alternative hosts

Cloudflare Pages (free, private-upload) or any static host works by writing its
base URL into `/etc/acm/update-url`. GitHub Pages is the current choice because
it needs no extra account and keeps releases next to the code.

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

- One-line bootstrap, verifying before anything runs:
  `curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash`
  — `get.sh` verifies the manifest against an embedded copy of the public key
  and the package SHA-256, then runs `install.sh`. Manual
  (`unzip` + `sudo bash install.sh`) still works offline. After the first
  install, updates are in-place from the GUI.
- If the release site is unreachable, check downloads fail harmlessly; the
  existing installation continues to work.
- There is no downgrade path in the updater; to roll back, manually install an
  older package with `sudo bash install.sh`.
- State in `/etc/acm` (allowlists, download level, update URL, etc.) is not
  touched by updates.

## Local tests performed (1.3.0–1.3.2)

On the dev Mac (no Ubuntu desktop available locally):

- `bash -n` on `acm-helper`, `acm-askpass`, `install.sh`, and
  `acm-release/release.sh` passed.
- `python3` AST/compile check on `admin-control-manager.py` passed.
- A local HTTP fixture with a signed manifest and fake installer verified:
  - `update-check` reports `UPDATE_AVAILABLE 1.2.0 -> 9.9.9`;
  - `self-update` downloads, checks SHA-256, and runs the installer;
  - a tampered manifest fails signature verification and is refused.
- 1.3.1/1.3.2 additionally verified: live `gh-pages` manifest fetch, signature
  and zip-hash verification, `update-check` and `self-update` download path
  against the real URL, and rejection of a tampered manifest served locally.
  `self-update` stops at the root guard on macOS, as expected.
- Real GUI/Ubuntu functional testing remains to be done on an Ubuntu test
  machine.
