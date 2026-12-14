# Changelog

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
