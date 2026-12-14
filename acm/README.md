# Admin Control Manager

A GTK control panel for locking down Ubuntu desktops that are used only for
browsing. Point and click — no terminal commands to remember.

Built for a small office: no MDM, no server, no subscription. Runs as you, asks
for the admin password per action via PolicyKit, and keeps a state table you
can verify at a glance.

---

## Install

One line. It downloads the latest signed release, verifies its signature and
SHA-256 before running anything, then installs:

```bash
curl -fsSL https://abdul-alim.github.io/admin-control-manager/get.sh | sudo bash
```

Offline or air-gapped alternative — copy `acm-tool.zip` over first:

```bash
unzip acm-tool.zip && cd acm
sudo bash install.sh
```

Launch **Admin Control Manager** from the applications menu.

Needs Ubuntu Desktop (any recent LTS). `install.sh` adds `python3-gi` and GTK3
if they're missing.

---

## Updates (no more manual download + unzip)

The app checks a signed release published on GitHub Pages
(`https://abdul-alim.github.io/admin-control-manager/`). On the Overview header,
click **Check for updates**. If a newer version exists it asks to install it;
**Download and install now** downloads the zip, verifies the RSA signature on
the manifest and the SHA-256 of the zip, replaces the installed files
atomically, and asks you to restart the app. Your `/etc/acm` state (allowlists,
download level, DNS, accounts) is untouched.

Command line equivalent, run as the admin:

```bash
sudo /usr/local/lib/acm/acm-helper update-check
sudo /usr/local/lib/acm/acm-helper self-update
```

How a release is published (from the developer Mac, in the folder that has
`acm/` and `acm-release/`):

1. Bump `acm/VERSION` (e.g. `1.3.1` -> `1.3.2`) and add a `CHANGELOG.md` entry.
2. Run `./acm-release/release.sh`. It builds and signs the package.
3. Run `./acm-release/publish.sh`. It re-verifies the signature and zip hash
   and pushes the files to the `gh-pages` branch, which GitHub Pages serves.
   If you host the files somewhere else instead, write that URL to
   `/etc/acm/update-url` on each desk once:
   `echo https://<host>/<path> | sudo tee /etc/acm/update-url`.
4. Verify `https://abdul-alim.github.io/admin-control-manager/latest.json`
   shows the new version and that the downloaded zip's sha256 matches
   `latest.json`.

Files in the Pages site: `latest.json` (version, sha256, file), `latest.json.sig`
(detached RSA-SHA256 signature), `acm-tool.zip`. The public key is shipped in
the app (`/usr/local/lib/acm/release-pub.pem`); the private signing key lives
outside the app folder at `acm-release/keys/acm-release-key.pem` and must never
be published or committed. The updater refuses a release whose manifest
signature or zip hash does not verify. It only ever upgrades, never downgrades.

The one-time install of the version that *contains* this updater still uses
the manual `unzip` + `sudo bash install.sh`; every release after that is
in-place from the GUI.

---

## First five minutes

1. **Accounts** tab → **+ New account** → username + password (12 chars minimum).
   The account is created as Standard and removed from `sudo`, `adm` and `disk`.
2. On the **sysadmin** row, untick **Show on login**. It disappears from the greeter;
   you sign in with *"Not listed?"* or `su - sysadmin` from a staff session.
3. **Verify separation** (top right) — must report exactly one admin account.
4. On each staff row, open the **⋯** menu → **noexec on ~/Downloads**.
5. **Overview** → **Apply all hardening**.
6. **Overview** → **Write report**.
7. Log out, log in as staff, open a terminal:

   ```bash
   sudo -l        # must say: not allowed to run sudo
   ```

   If it prints rules, the lockdown isn't complete.

Each account is one row: name, role, a **Show on login** checkbox, and a **⋯** menu
holding the rarer actions. State is shown as state — the checkbox reflects whether the
account appears at the greeter, rather than making you guess between "hide" and "show"
buttons. Destructive actions sit inside the menu, below a divider.

### Renaming an account

`⋯` → **Rename account…**

- **Account is not logged in** → applied immediately: login name, group of the same name,
  home directory, greeter record, crontab and mail spool.
- **Account is logged in** (including the one you are using) → a running account cannot be
  renamed in place, so it is **staged**. The tool writes `/etc/acm/pending-rename`, enables
  `acm-rename.service`, and the rename runs on the next boot **before the login screen**,
  then disables itself. Reboot and sign in with the new name.

Cancel a staged rename at any time:

```bash
sudo rm /etc/acm/pending-rename
```

`sudo` membership survives the rename — `usermod` rewrites the group membership, so an
admin account stays an admin.

### Pendrives — one switch: allowed / not allowed

The **Pendrives** row has a single switch.

**Off (default, blocked).** The `usb-storage` driver is disabled by
`/etc/modprobe.d/acm-usb-storage.conf`:

```
blacklist usb-storage
install usb-storage /bin/true
```

A pendrive or external USB disk plugged in simply does not appear — it cannot be
mounted, read or executed. Keyboards, mice, printers and scanners keep working,
because they use `usbhid`, `usblp` and `usbfs`, not `usb-storage`.

**On (allowed).** The block is removed, `usb-storage` loads, and sticks mount
normally with execution permitted. Meant to be temporary; the drift log records an
unlocked machine as `WARN: pendrives allowed (temporary?)`.

Verify:

```bash
lsmod | grep usb_storage          # nothing = blocked
# plug a stick in: it should not appear in the file manager
```

Two notes:

- If a stick is mounted when you block, the driver can't unload until it is
  unmounted. Unplug it, or reboot once, for the block to take full effect.
- While blocked, nothing can be *read* from a stick either — that is the point,
  but it also means no copying a file off one without switching the toggle on
  first.

### The two-account model

- **sysadmin** — in `sudo`, installs everything, has no browser history worth stealing.
  Password known only to the sysadmin.
- **staff accounts** — Standard, no `sudo`, browser + downloads only.

The rule that makes it work: **never browse in the sysadmin account.** An infostealer
running there owns the machine, and the split was pointless.

The tool refuses to remove the last account that has `sudo`, so you cannot lock yourself
out of all five machines with one click.

Account creation writes the password to a `0600` temp file for `chpasswd` (so it never
appears in the process list) and the helper deletes it immediately.

---

## Passwords — one prompt, not one per click

The tool asks for your password **once, when it opens**, then stops asking for 15 minutes.

That works because the helper is invoked with `sudo -A` instead of `pkexec`. `pkexec`
deliberately forgets you after every call; `sudo` caches an authorisation for a while.
The askpass helper (`acm-askpass`) shows the password dialog, since the GUI has no terminal.

The cache is scoped so it is not a general "sudo without password":

```
Defaults!/usr/local/lib/acm/acm-helper timestamp_type=global, timestamp_timeout=15
```

Only that one command benefits. Running `sudo apt install …` in a terminal still asks, as
normal.

**Lock admin** on the Overview tab drops the cache immediately. It also expires on its own
after 15 minutes.

The trade-off, stated plainly: while the window is open, actions from this tool do not
re-prompt. Combined with the rule that you never browse in the admin session, that is a
reasonable trade. If it makes you uneasy, press **Lock admin** after each batch of changes
and accept one prompt per batch.

If no password dialog appears at launch, `zenity` is missing:

```bash
sudo apt install zenity
```



Do the first machine completely, use it for a day, then repeat. Do not convert
all five in one evening.

### 0. Prepare (before you touch a machine)

- Cloudflare: create the `office` Gateway location, note its **DoT hostname**,
  and add one DNS policy — Security Categories: Malware, Phishing, Command and
  Control, Cryptomining, Newly Registered Domains → **Block**
- Allowlist your booking portals, GDS, payment gateways and banks
- Build your extension as a CRX with a saved `.pem`, host it, note its ID
- Ubuntu LTS ISO on a stick, and `acm-tool.zip` reachable

### 1. Install Ubuntu

- **Tick full-disk encryption (LUKS)**
- One admin account (you) and one **Standard** staff account
- No auto-login; screen lock at 5 minutes

### 2. Install Google Chrome from the .deb — **not the snap**

This is the one that matters most. `/etc/opt/chrome/policies/managed/` is read by
the **deb** package. The Chromium **snap** is confined and reads a different
path, so every policy in this tool would silently do nothing.

```bash
wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install ./google-chrome-stable_current_amd64.deb
```

Then open `chrome://policy` on each machine and confirm the policies from
`office.json` appear. If that page is empty, the browser isn't reading policy and
nothing else here matters.

Firefox has the same problem — it ships as a snap on recent Ubuntu and ignores
`/etc/firefox/policies/`. Standardise on Chrome.

### 3. Install the tool

```bash
unzip acm-tool.zip && cd acm && sudo bash install.sh
```

### 4. Configure, in this order

1. **Network** → paste the Gateway location's DoT hostname → **Apply**, confirm
   "DNS over TLS: ACTIVE"
2. **Accounts** → staff user → **Remove from sudo**, then **noexec on ~/Downloads**
3. **Overview** → **Apply all hardening**
4. **Extensions** → approve what's needed, force-install your own
5. **Overview** → **Write report**; keep `/var/log/acm-report.txt` per machine

### 5. Verify on the machine

```bash
sudo -l                                  # "not allowed to run sudo"
resolvectl status | grep -i protocols    # +DNSOverTLS
mount | grep Downloads                   # noexec
```

Plus `chrome://policy` showing your policies. Then browse something and confirm
the query lands in the Gateway `office` location log — that's the end-to-end
proof that filtering is live.

### 6. Print before you wipe the next machine

Keep one Windows machine alive until printing works under Ubuntu:

- network printers: usually found via driverless IPP, no driver needed
- USB printers/scanners: test the specific model
- **label and barcode printers are the likely blocker** — confirm Linux drivers
  exist for that model before committing the desk

`noexec` on removable media does not affect printing; USB device access is
untouched.

---

## The tabs

### Overview
Status of every control — PASS / WARN / FAIL — plus apply-all, report, and a
manual drift check. Refreshes after every action, so you see the effect.

**Chrome downloads** has a dropdown for Chrome's `DownloadRestrictions` policy:

| Level | Meaning |
|---|---|
| No restrictions | All downloads allowed |
| Block dangerous | Dangerous downloads blocked |
| Block dangerous + potentially dangerous | Default — tickets/PDFs still download; risky file types are blocked |
| Block all | Nothing downloads |

The choice is saved in `/etc/acm/download-level`, written into the Chrome
policy, and drift-checked. Restart Chrome to apply it.

### Extensions
Paste a Chrome Web Store link or the 32-character ID → the tool downloads the
package and shows **name, version, every permission, host permissions and
content-script access** before you approve. That permission list is the actual
decision; a search box isn't.

Approved extensions go into `/etc/acm/ext-allow.txt`; force-installed ones into
`/etc/acm/ext-force.txt`. The policy is regenerated from those two files, so the
list is the source of truth.

### Software
The approved-package catalogue. **Install approved** runs `apt-get install` for
exactly those names and nothing else.

This is a catalogue and an audit trail, not the enforcement — staff can't install
anything because they aren't in `sudo`. The tool makes it convenient for you and
records what went in.

### Accounts
Remove a user from `sudo` (and delete any `/etc/sudoers.d/<user>`), and set
`noexec` on that user's `~/Downloads`.

PDFs and tickets still open normally. A downloaded program can no longer be run.

### Network
Points this machine at a DNS-over-TLS resolver — Cloudflare Gateway's location
hostname, NextDNS, Quad9, or your own.

Pick the provider, paste the hostname, **Apply**. The tool writes
`/etc/systemd/resolved.conf.d/90-acm-dns.conf`, restarts `systemd-resolved`,
flushes the cache, and shows you the live resolver state. **Verify** re-reads it;
**Reset to DHCP** removes the config.

Why DoT and not DoH: `systemd-resolved` speaks DoT natively. System-level DoH on
Ubuntu needs `dnscrypt-proxy` or `cloudflared` in front of it — one more daemon to
keep running. Same encryption, one less moving part.

The chain after this, end to end:

```
browser -> systemd-resolved -> DoT -> Gateway location -> policy -> answer
```

Browser DoH is disabled by the Chrome and Firefox policies, so browsers cannot
skip the OS resolver.

**Not tied to your public IP.** Because the location is identified by its unique
DoT hostname rather than by IP, this works on a dynamic address and behind CGNAT —
no static IP required.

#### As configured (5 Dec 2026)

| | |
|---|---|
| Zero Trust team | `flyseries` |
| Plan | Free (50 seats, 24-hour log retention) |
| Location | `office` |
| **DoT hostname** | **`td4yhzz4mm.cloudflare-gateway.com`** |
| DoH URL | `https://td4yhzz4mm.cloudflare-gateway.com/dns-query` |
| IPv4 resolvers | `172.64.36.1`, `172.64.36.2` |
| Policy | **Block security risks** — Block, all 15 security categories, enabled |
| Source-IP filtering | On, pinned to the office IP at creation. Not editable on Free |

The DoT hostname is pre-filled in the Network tab, so applying it is one click.

The IPv4 address pair is what you would put on the router — but because the location's
source-IP filter is pinned and your public IP is dynamic, the router method will stop
matching when the ISP rotates the address. The DoT-per-machine method doesn't care.

---

## The booking-helper extension

The booking-helper has a fixed identity, derived from its signing key:

```
inpchnfcngecfdcaalcfnpokeacahdpe
```

Host its `update.xml` and `.crx` (see that project's README), then force-install it
on every desk:

```bash
sudo /usr/local/lib/acm/acm-helper ext-force \
  inpchnfcngecfdcaalcfnpokeacahdpe https://booking-helper-ext.pages.dev/update.xml
```

It is part of the defaults, so `Apply all hardening` installs it on every machine
without any further step. Staff cannot remove it. Delete its line from
`/etc/acm/ext-force.txt` to stop installing it on new machines.

#### Does the tool update extensions?

No — and it doesn't need to. A force-installed extension carries an
`update_url`, and **Chrome polls it itself** on startup and every few hours.
Ship a new `.crx` and bump the version in `update.xml`, and every desk picks it
up without anyone touching the tool.

What the tool does:

| Job | Where |
|---|---|
| Write the force-install policy once | `Apply all hardening` |
| Keep the policy present | the daily drift check |
| Flag it if the policy disappears | `FAIL: extensions approved but not force-installed` |

To make an update land immediately on a desk, restart Chrome — it checks for
extension updates at startup.

## Your own extension: develop unpacked, deploy as CRX

Developer mode is fine for development, but it is **not** a deployment method:

- unpacked extensions are *loaded*, not installed, so `ExtensionSettings`
  blocklists don't apply to them;
- the developer-mode toggle is per profile, in `chrome://extensions`, where any
  user can flip it and load any folder.

So a production desk with developer mode on has the same bypass you do. Deploy
a CRX instead:

```bash
# once, keep the key safe — it determines the extension ID
openssl genrsa -out extension-key.pem 2048
google-chrome --pack-extension=./ext --pack-extension-key=./extension-key.pem
```

Host `ext.crx` and a three-line manifest:

```xml
<?xml version='1.0' encoding='UTF-8'?>
<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>
  <app appid='<YOUR_EXTENSION_ID>'>
    <updatecheck codebase='https://ext.example.com/ext.crx' version='1.4.2' />
  </app>
</gupdate>
```

GitHub Pages (this repository's release channel) or any static host works for
this.

Then in the tool's **Extensions** tab:

- ID: your extension ID
- Update URL: `https://ext.example.com/update.xml`
- **Force-install**

Force-installed extensions are greyed out for staff — they can't disable or
remove them — and they auto-update when you bump the version in `update.xml`.
Your own desk can stay on unpacked with the same key, so the ID matches and you
develop against the real policy.

---

## Default extensions — installed by the policy itself

`Apply all hardening` writes a Chrome policy that **force-installs** four
extensions from the Chrome Web Store. Chrome downloads them on its next launch
and greys them out — staff cannot remove or disable them, and nobody has to
click "Add to Chrome". Each ID was verified against the store:

`Settings > Extensions`, or `chrome://extensions`, will show them as
"Installed by your administrator".

| Extension | ID | Note |
|---|---|---|
| uBlock Origin Lite | `ddkjiahejlhfcafbddmgiahcphecmpfh` | MV3; uBlock Origin (MV2) is retired |
| Zoho Vault | `igkpcodhieompeloncfnbekccinhapdb` | password manager; Chrome's vault is disabled |
| Zoho Annotator | `dmlmcpcjndojhbflolmdgfpojnjfdlbj` | screenshot + annotate; `storage` only |
| Google Translate | `aapbdbdomjkkjkaonfhkkikfgjllcleb` | sends page text to Google — a deliberate trade |
| **Booking Helper** (in-house) | `inpchnfcngecfdcaalcfnpokeacahdpe` | our own extension, served from Cloudflare Pages |

The source of truth is `/etc/acm/ext-force.txt` — one `ID|update-url` per line.
Delete a line to stop installing that extension; add a line to force-install
another. `Apply all hardening` rewrites the Chrome policy from that file every
time, so the list is what matters, not the preset.

`/etc/acm/ext-allow.txt` is the softer list: extensions a user may install
themselves, which stay removable.

To add something new, use the **Extensions** tab: paste a store link or the
32-character ID, the tool fetches the package and shows every permission it
requests before you approve it.



`Apply all hardening` installs a daily systemd timer that re-runs every check:

```
/var/log/acm-drift.log        the result
systemctl list-timers acm-drift.timer
systemctl --failed            a non-zero check shows up here
```

This is the control that matters most in practice. The incident that prompted
this tool wasn't caused by a clever attacker — it was caused by protection that
silently stopped working and nobody noticed for eleven weeks. A check that runs
without anyone opening a window is the fix for that.

---

## What this deliberately does not do

- **Block USB storage.** You need printers and scanners. Removable *storage* is
  mounted non-executable instead, and every insertion is logged to the journal
  (`journalctl -t acm-usb`).
- **Block downloads by default.** Staff download boarding passes and tickets all
  day. The default Chrome level blocks dangerous and potentially dangerous
  downloads; the Overview dropdown can switch levels (allow all, block
  dangerous, block all) if a site's downloads get caught by policy. `noexec`
  handles the rest.
- **Per-app AppArmor profiles, usbguard, MDM.** Real controls, disproportionate
  for a handful of desks, and each adds a failure mode you'd debug alone.
- **Stop a determined user.** Someone with the admin password can undo all of it.
  The lock is your discipline about not adding staff to `sudo`.

---

## Reports

`Write report` produces `/var/log/acm-report.txt`: users and their sudo state,
the generated Chrome policy, approved and force-installed extensions, approved
software, mount options, update status, encryption, and the last drift entries.
That's the file to keep per machine and to hand to an insurer or auditor.

---

## Uninstall

```bash
sudo rm -rf /usr/local/lib/acm /etc/acm \
            /usr/share/applications/admin-control-manager.desktop
sudo rm -f /etc/opt/chrome/policies/managed/office.json \
           /etc/firefox/policies/policies.json \
           /etc/udisks2/mount_options.conf \
           /etc/udev/rules.d/99-acm-usb.rules
sudo systemctl disable --now acm-drift.timer
sudo rm -f /etc/systemd/system/acm-drift.*
# then remove the bind-mount lines for ~/Downloads from /etc/fstab
```

Chrome and Firefox pick up policy changes on next launch.
