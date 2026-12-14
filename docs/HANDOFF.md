# Handoff — current state (2026-12-14)

Read this first when picking up the project in a new session. Then read
[`ARCHITECTURE.md`](ARCHITECTURE.md) and the operator manual at
[`../acm/README.md`](../acm/README.md).

## Current state

- **Version:** `1.3.0` (`acm/VERSION`).
- **Code:** ACM GTK control panel + root helper + installer complete in this
  repo. Earlier features include Google Chrome download-level dropdown
  (`DownloadRestrictions` 0–3), account controls, USB policy, DNS, extension
  and software allowlists, reports, drift timer.
- **Update mechanism:** implemented and locally tested:
  - `acm/acm-helper`: `update-check` and `self-update` actions.
  - `acm/admin-control-manager.py`: version label and **Check for updates**
    button/dialog in the Overview header.
  - `acm/install.sh`: installs `VERSION` and `release-pub.pem`, atomic file
    replacement, seeds `/etc/acm/update-url`.
  - `acm-release/release.sh`: builds/signs `latest.json` and packages
    `acm-site.zip`.
- **Release artifacts (generated, ignored):**
  - `acm-release/site/latest.json`
  - `acm-release/site/latest.json.sig`
  - `acm-release/site/acm-tool.zip`
  - `acm-release/acm-site.zip`
  - latest package SHA-256 on 2026-12-14:
    `6de972d46ac5593c7f937b2918b0063a70e0f39adf258f530ac07e455fe5b30f`
    (rebuild after any further change).
- **Private key:** `acm-release/keys/acm-release-key.pem` exists locally,
  mode 0600, **gitignored**. Do not commit, print, or share. Back it up
  securely outside the repo.
- **Public key:** `acm/release-pub.pem` (committed).
- **Git:** local repo initialized with initial commit; **no remote configured
  yet** and nothing pushed. See “Next steps”.

## Not done yet / open items

1. **Create Cloudflare Pages project and publish the release site.**
   - Project name: `acm-tool-ext` (expected URL
     `https://acm-tool-ext.pages.dev`).
   - Use the Cloudflare account that owns `booking-helper-ext.pages.dev`.
   - Upload `acm-release/acm-site.zip` via dashboard direct upload (Workers &
     Pages → Pages → Direct Upload → Production).
   - The local Wrangler CLI OAuth token was expired on 2026-12-14; re-login
     if using CLI. No `wrangler` binary was found on PATH during handoff.
   - Verify `latest.json`, signature, zip hash with commands in
     `docs/UPDATE-SYSTEM.md`.

2. **Bootstrap desks manually once with 1.3.0.**
   - Copy/unzip `acm-tool.zip` and run `sudo bash install.sh`.
   - After that, **Check for updates** in the GUI updates in place.

3. **Test on real Ubuntu desktop/VM.**
   - Local Mac checks covered shell syntax, Python compile, and a local signed
     manifest/installer fixture (update check, self-update, tampered manifest
     rejection).
   - Still test: GUI launch, button flow, actual `install.sh` update from
     `/usr/local/lib/acm`, Chrome policy application, download dropdown,
     noexec, accounts, USB, DNS, and report.

4. **Publish to git remote.**
   - No remote is configured yet. Decide host/account (e.g. GitHub
     `abdul-alim`, where `booking-helper` lives, or GitLab) and push.
   - A `.gitignore` already excludes generated releases and the private key.

5. **Optional hardening/improvements.**
   - Consider having the release script also update/check the deploy target,
     or a GitHub Actions workflow to build/sign? Signing key must never be
     stored in CI without a secure secret; current flow is local signing.
   - Confirm whether `acm-askpass`/sudo credential-cache behavior is desired
     on target Ubuntu images (install.sh has fallbacks for sudo variants).

## Important paths

- Repo: `/Users/abdul-4280/Downloads/untitled folder/admin-control-manager`
- App source: `acm/` (GUI `admin-control-manager.py`, helper `acm-helper`)
- Release tool: `acm-release/release.sh`
- Signing key: `acm-release/keys/acm-release-key.pem` (ignored)
- Public key: `acm/release-pub.pem`
- Operator manual: `acm/README.md`
- Related extension repo: `~/WebstormProjects/booking-helper` (hosted at
  `booking-helper-ext.pages.dev`, extension ID
  `inpchnfcngecfdcaalcfnpokeacahdpe`)

## How to resume in another session

Suggested first message:

> Read `/Users/abdul-4280/Downloads/untitled folder/admin-control-manager/README.md`,
> `docs/HANDOFF.md`, `docs/ARCHITECTURE.md`, and `docs/UPDATE-SYSTEM.md`.
> Check `git status` and `git log --oneline`. Continue from the open items:
> publish the Cloudflare Pages project / git remote and test on Ubuntu.

Then run:

```bash
cd "/Users/abdul-4280/Downloads/untitled folder/admin-control-manager"
git status
git log --oneline
bash -n acm/install.sh acm/acm-helper acm/acm-askpass acm-release/release.sh
python3 -m py_compile acm/admin-control-manager.py
```

Do not commit `acm-release/keys/`, `*.zip`, or `acm-release/site/`.
