# Development guide

## Environment

- Editing/development happens on macOS in this repo.
- The target runtime is Ubuntu Desktop (recent LTS) with `python3-gi`/GTK3,
  bash, sudo/sudo-rs, systemd, udev, openssl, curl, and apt.
- No Node/npm build is required for ACM. No Python third-party packages are
  required beyond the distro GTK bindings.

## Local checks (on macOS)

```bash
bash -n acm/install.sh acm/acm-helper acm/acm-askpass acm-release/release.sh
python3 -m py_compile acm/admin-control-manager.py
```

The GUI cannot be launched meaningfully on macOS without GTK; use
`acm/ui-preview.html` for visual review, or test in an Ubuntu VM/desktop.

## Packaging and release

```bash
# bump acm/VERSION and CHANGELOG.md first
./acm-release/release.sh
./acm-release/publish.sh
```

`release.sh` creates generated artifacts under `acm-release/` and repo-root
`acm-tool.zip`; all are gitignored on `main`. `publish.sh` verifies them and
pushes `latest.json`, `latest.json.sig` and the zip to the `gh-pages` branch,
which GitHub Pages serves. See [`UPDATE-SYSTEM.md`](UPDATE-SYSTEM.md).
Never commit `acm-release/keys/`.

## Changing behavior

- GUI code: `acm/admin-control-manager.py`. Keep it unprivileged; perform
  privileged work through `acm-helper` using `sudo -A`/`pkexec` patterns.
- Root actions: add an action branch in `acm/acm-helper` (around the `case`
  dispatch after line ~350), call `need_root`/`ensure_state` as appropriate,
  and keep output human-readable.
- Policy changes: `policy_rebuild` in `acm/acm-helper` generates
  `/etc/opt/chrome/policies/managed/office.json` and related files.
- Installer changes: `acm/install.sh`. Keep replacements atomic (`.new` +
  `mv -f`), keep `/etc/acm` state persistent, and keep the desktop entry and
  systemd units consistent.
- User-facing documentation: update `acm/README.md` (operator manual) and, if
  relevant, root `README.md`/`CHANGELOG.md`.

## Testing checklist before a release

1. `bash -n` all shell scripts; `python3 -m py_compile` the GUI.
2. Confirm `acm/VERSION` matches `latest.json` after `release.sh`.
3. Verify signature: `openssl dgst -sha256 -verify acm/release-pub.pem
   -signature acm-release/site/latest.json.sig acm-release/site/latest.json`.
4. Verify zip hash matches `latest.json`.
5. On an Ubuntu test VM/machine: install with `sudo bash install.sh`, launch
   the GUI, and exercise Accounts, Overview, Extensions, Network, Download
   dropdown, report, and update check.
6. Verify `/etc/acm` state survives an update and that no old files remain in
   `/usr/local/lib/acm` that are no longer in the package.
7. Update `CHANGELOG.md` and commit.
