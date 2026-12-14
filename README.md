# Admin Control Manager (ACM)

A GTK control panel for locking down small-office Ubuntu desktops that are used
for browsing, with a signed self-update channel.

Current version: **1.3.4**

> **Status:** source complete; releases are served from GitHub Pages
> (`https://abdul-alim.github.io/admin-control-manager/`, `gh-pages` branch).
> Install once with the one-liner in *Quick install*; after that, updates
> happen from the GUI's **Check for updates** button.

## Repository layout

```
admin-control-manager/
├── acm/                      # application source (what gets installed on Ubuntu)
│   ├── admin-control-manager.py   # GTK3 GUI, runs unprivileged
│   ├── acm-helper            # bash helper, the only root-elevated code
│   ├── acm-askpass           # zenity password prompt for sudo -A
│   ├── install.sh            # installer
│   ├── VERSION               # version string used by the updater
│   ├── release-pub.pem       # public key that verifies release manifests
│   ├── README.md             # detailed user/operations manual
│   └── ui-preview.html       # standalone visual preview of the UI
├── acm-release/
│   ├── release.sh            # build + sign + package a release
│   ├── site/                 # generated site files (ignored by git)
│   ├── acm-site.zip          # generated all-in-one upload copy (ignored)
│   ├── publish.sh            # verify + push a release to gh-pages
│   ├── get.sh                # served one-line installer (ships on gh-pages)
│   └── keys/                 # PRIVATE signing key (ignored by git — never share)
├── docs/
│   ├── ARCHITECTURE.md       # how the pieces fit together
│   ├── UPDATE-SYSTEM.md      # release signing, publishing and update flow
│   ├── DEVELOPMENT.md        # local checks, packaging and coding rules
│   └── HANDOFF.md            # current state and next steps for another session
├── CHANGELOG.md
└── .gitignore
```

`acm/README.md` is the end-user/operator manual (install, tabs, chrome policy,
DNS, extensions, uninstall). The docs in `docs/` are for developers and for
continuing the project in another session.

## Quick install (Ubuntu Desktop)

One line — it downloads the latest signed release, verifies the signature and
package hash, then installs:

```bash
curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash
```

Read it first if you prefer: `curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | less`.
Offline fallback: `unzip acm-tool.zip && cd acm && sudo bash install.sh`.

Requires a recent Ubuntu LTS desktop (`install.sh` installs `python3-gi` and
GTK3 if missing). Use Chrome from the **.deb**, not the snap — the snap ignores
the system Chrome policy.

## What the tool does

- **Accounts** — create Standard staff accounts, remove sudo, hide/show at the
  greeter, rename (immediate or staged on next boot), verify admin separation.
- **Hardening** — Chrome/Firefox policies, download restrictions dropdown,
  approved extension list + force-installed defaults, approved software list,
  noexec on `~/Downloads`, USB storage policy, encrypted DNS (Cloudflare
  Gateway DoT), drift timer.
- **Reports** — writes `/var/log/acm-report.txt` for auditing.
- **Updates** — manual or GUI-triggered update from a signed manifest on
  GitHub Pages.

## Updating (day-to-day)

Publish from a development Mac in the repo root:

1. Bump `acm/VERSION` and add a `CHANGELOG.md` entry.
2. Run `./acm-release/release.sh` to build and sign.
3. Run `./acm-release/publish.sh` to verify and push the `gh-pages` branch
   (GitHub Pages serves it).
4. On each desk: **Admin Control Manager → Check for updates**.

See [`docs/UPDATE-SYSTEM.md`](docs/UPDATE-SYSTEM.md) for the full process,
signing-key rules and verification commands.

## Security notes

- The private signing key lives at `acm-release/keys/acm-release-key.pem` and
  is **gitignored**. Back it up securely and never commit it or paste it into
  a chat/session log. Losing it means existing installs cannot accept a new
  update signed with a replacement key without a manual reinstall.
- The app installs only signed manifests whose SHA-256 matches the downloaded
  zip. The updater never downgrades and never touches `/etc/acm` state.
- `install.sh` replaces installed files atomically and keeps `/etc/acm` state
  (allowlists, download level, DNS, accounts) intact.

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Update system](docs/UPDATE-SYSTEM.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Handoff / current status](docs/HANDOFF.md)
- [Changelog](CHANGELOG.md)
- [Application manual](acm/README.md)
