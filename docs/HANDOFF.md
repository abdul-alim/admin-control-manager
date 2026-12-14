# Handoff — current state (2026-12-14)

Read this first when picking up the project in a new session. Then read
[`ARCHITECTURE.md`](ARCHITECTURE.md) and the operator manual at
[`../acm/README.md`](../acm/README.md).

## Current state

- **Version:** `1.3.5` (`acm/VERSION`).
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
  - `acm-release/publish.sh`: verifies signature/version/hash, then publishes
    to `gh-pages`.
- **Release hosting:** **GitHub Pages** from the `gh-pages` branch of
  `abdul-alim/admin-control-manager`, i.e.
  `https://abdul-alim.github.io/admin-control-manager/`. The repo is public
  (Pages on a private repo needs a paid plan). Trust is unchanged: the
  signature against `release-pub.pem` is what matters, not the host.
- **Release artifacts (generated, ignored on `main`):**
  - `acm-release/site/latest.json`
  - `acm-release/site/latest.json.sig`
  - `acm-release/site/acm-tool.zip`
  - `acm-release/acm-site.zip`
  - latest package SHA-256 on 2026-12-14 (1.3.5):
    `71d6b074eaf30777e00def55ba7afcf1444011710090e0a8d35782e205058128`
    (rebuild after any further change; `publish.sh` recomputes and checks it).
- **Private key:** `acm-release/keys/acm-release-key.pem` exists locally,
  mode 0600, **gitignored**. Do not commit, print, or share. Back it up
  securely outside the repo.
- **Public key:** `acm/release-pub.pem` (committed).
- **Git:** `origin` = `git@github.com:abdul-alim/admin-control-manager.git`.
  `main` and `gh-pages` are both pushed. Pages is enabled on `gh-pages` and
  serving (`server: GitHub.com`, correct content types, 404 for missing files).

## Environment notes (dev Mac)

- Corporate HTTP proxy at `127.0.0.1:3128` (0Trust). Plain SSH to
  `github.com:22` **fails** through it (`nc: Proxy error: 503`). Use port 443:
  add to `~/.ssh/config`, above the managed `Host *` ProxyCommand block, or
  pass it per-command:
  ```
  ssh -p 443 -T git@ssh.github.com
  ```
  An `Host github.com` → `HostName ssh.github.com` / `Port 443` block works
  because the proxy allows CONNECT to 443 and the `Host *` ProxyCommand still
  applies.
- No `gh` CLI and no `wrangler`; `cloudflared` exists but is a tunnel client,
  not a deployer. Publishing is plain git.
- `python3 -m py_compile` needs `PYTHONPYCACHEPREFIX=/tmp/acm-pycache` — the
  default `~/Library/Caches/com.apple.python` path is not writable here.
- The GUI cannot run on macOS (no GTK); Ubuntu testing is still outstanding.

## Not done yet / open items

1. **Bootstrap one desk with 1.3.5, then exercise the updater there.**
   - One-liner: `curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash`
     (manual `unzip` + `sudo bash install.sh` is the offline fallback).
   - Run `sudo /usr/local/lib/acm/acm-helper update-check` (expect "Already up
     to date.") and a real `self-update` from a lower version; confirm
     `/usr/local/lib/acm` is replaced cleanly and `/etc/acm` is untouched.
   - This is the part the live site does not prove: the site verifies, but no
     root-run updater has touched a real Ubuntu install yet.
   - `get.sh` has only been tested against a local HTTP fixture, never by a
     real desktop; the first run on Ubuntu is also the first real test of it.
   - Never let a desk keep a build that predates 1.3.1 (old Cloudflare URL) or a
     1.3.1 build (the `T: unbound variable` trap bug).
2. **Test on real Ubuntu desktop/VM.**
   - Local Mac checks covered shell syntax, Python compile, signature/hash
     verification and a local signed manifest/installer fixture.
   - Still test: GUI launch, button flow, actual `install.sh` update from
     `/usr/local/lib/acm`, Chrome policy application, download dropdown,
     noexec, accounts, USB, DNS, and report.
3. **Keep the two branches in step.**
   - A release needs `main` (source) and `gh-pages` (payload). Publishing only
     the branch pointing at different source is fine for delivery, but `main`
     must carry the matching `VERSION`, so never commit a bump without building
     and publishing it.
4. **Optional hardening/improvements.**
   - Consider a GitHub Actions workflow to build/sign; the signing key must
     stay local or go in a secure secret, so current flow is local signing.
   - Confirm whether `acm-askpass`/sudo credential-cache behavior is desired
     on target Ubuntu images (install.sh has fallbacks for sudo variants).
   - Consider signing the `gh-pages` commits or tagging releases for audit.

## Important paths

- Repo: `/Users/abdul-4280/Documents/admin-control-manager`
- App source: `acm/` (GUI `admin-control-manager.py`, helper `acm-helper`)
- Release tools: `acm-release/release.sh`, `acm-release/publish.sh`
- Signing key: `acm-release/keys/acm-release-key.pem` (ignored)
- Public key: `acm/release-pub.pem`
- Operator manual: `acm/README.md`
- Related extension repo: `~/WebstormProjects/booking-helper` (hosted on
  Cloudflare Pages at `booking-helper-ext.pages.dev`, extension ID
  `inpchnfcngecfdcaalcfnpokeacahdpe`). It is a separate project with its own
  release flow; only that one still uses Cloudflare.

## How to resume in another session

Suggested first message:

> Read `/Users/abdul-4280/Documents/admin-control-manager/README.md`,
> `docs/HANDOFF.md`, `docs/ARCHITECTURE.md`, and `docs/UPDATE-SYSTEM.md`.
> Check `git status` and `git log --oneline`. Continue from the open items:
> bootstrap a desk with 1.3.2 and test it on Ubuntu.

Then run:

```bash
cd "/Users/abdul-4280/Documents/admin-control-manager"
git status
git log --oneline
bash -n acm/install.sh acm/acm-helper acm/acm-askpass acm-release/release.sh acm-release/publish.sh
PYTHONPYCACHEPREFIX=/tmp/acm-pycache python3 -m py_compile acm/admin-control-manager.py
```

Do not commit `acm-release/keys/`, `*.zip`, or `acm-release/site/` on `main`.
