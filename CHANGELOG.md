# Changelog

## 1.3.5 — 2026-12-14

- **Fix: the app did not start on Ubuntu 24.04** — `RepositoryError: Requiring
  namespace 'Gdk' version '3.0', but '4.0' is already loaded`. 1.3.4 imported
  `Gdk` for the stylesheet but only pinned `Gtk` to 3.0, so the importer pulled
  GTK4's typelib. `gi.require_version("Gdk", "3.0")` is now called next to the
  `Gtk` pin.

## 1.3.4 — 2026-12-14

- Overview redesign, after the first real-desk screenshot:
  - the USB switch no longer stretches to fill the row — pinned to 42×22 and
    right-aligned with the download-level dropdown, so both controls line up;
  - status words are tinted pills instead of bare coloured text, so the column
    scans at a glance;
  - one consistent table: 150 px control column, wrapping detail column, fixed
    status pill column;
  - header rebuilt (title + version, action on the right), "Apply all
    hardening" is now the single primary action, page margins normalised
    across all tabs, extension tags use the same pill treatment;
  - all styling lives in one small inline stylesheet (`CSS` in
    `admin-control-manager.py`), tinted over the theme so light and dark both
    stay legible.
- `acm/ui-preview.html` rewritten as a faithful mirror of the real Overview.

## 1.3.3 — 2026-12-14

- One-line installer, nvm-style:
  `curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash`
  - `acm-release/get.sh` fetches the manifest, verifies it against an **embedded**
    copy of the public key, checks the package SHA-256, extracts, and runs
    `install.sh`. Nothing is executed before both checks pass.
  - `publish.sh` ships `get.sh` and refuses to publish if its embedded key
    drifts from `acm/release-pub.pem`.
- Manual `unzip` + `sudo bash install.sh` still works and is still the fallback.

## 1.3.2 — 2026-12-14

- Fix `update-check`/`self-update` printing `T: unbound variable` from their
  EXIT trap under `set -u`, which also leaked a temp directory on every check.
  Trap now uses `${T:-}`.

## 1.3.1 — 2026-12-14

- Release channel moved from a Cloudflare Pages project to a GitHub Pages
  `gh-pages` branch of this repository
  (`https://abdul-alim.github.io/admin-control-manager/`). The signature chain
  is unchanged: trust comes from `release-pub.pem`, not from the host.
- `DEFAULT_UPDATE_BASE` and the `/etc/acm/update-url` seed now point at that
  URL. No Cloudflare account or Pages project is needed any more.
- Added `acm-release/publish.sh`: verifies manifest signature, version and zip
  hash, then publishes `latest.json`, `latest.json.sig` and the zip to
  `gh-pages` without touching the working tree. Old packages are kept under
  `archive/<version>/` on that branch.
- Nothing else changed; the package contents are 1.3.0 plus the URL change.

## 1.3.0 — 2026-12-14

- Added signed self-update mechanism:
  - RSA-SHA256 signed `latest.json` manifest plus SHA-256 zip verification.
  - `acm-helper` actions `update-check` and `self-update`.
  - GUI header version label and **Check for updates** button/dialog.
  - `install.sh` installs `VERSION`/`release-pub.pem`, atomic file
    replacement, and seeds `/etc/acm/update-url`.
  - Added `acm-release/release.sh` to build/sign/package releases.
- Documented install, update, architecture, development and handoff in repo
  markdown files.

## Earlier (pre-1.3.0)

- ACM GTK control panel for Ubuntu browsing desks.
- Chrome/Firefox policies, download restriction level dropdown, extension
  allowlist and default force-installed extensions (uBlock Origin Lite,
  Zoho Vault, Zoho Annotator, Google Translate, Booking Helper), software
  allowlist, account admin/noexec controls, staged rename, USB policy,
  Cloudflare Gateway encrypted DNS, drift timer, and reports.
- Booking Helper extension is a separate project/release site.
