#!/usr/bin/env python3
"""
Admin Control Manager — GTK panel for locking down an Ubuntu desktop that is
used only for browsing.

Runs unprivileged. Every action shells out to acm-helper through pkexec, so
you get one PolicyKit password prompt per action and nothing else is elevated.

Tabs
  Overview   status of every control, apply-all, report
  Extensions approve / deny / force-install, with a permission preview
  Software   approved package list; installs only what is on it
  Accounts   remove from sudo, noexec on ~/Downloads
"""

import getpass
import io
import json
import os
import re
import subprocess
import threading
import urllib.request
import zipfile

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

HELPER = "/usr/local/lib/acm/acm-helper"
ASKPASS = "/usr/local/lib/acm/acm-askpass"
if os.path.exists(ASKPASS):
    os.environ.setdefault("SUDO_ASKPASS", ASKPASS)
CHROME_POLICY = "/etc/opt/chrome/policies/managed/office.json"
FF_POLICY = "/etc/firefox/policies/policies.json"
UDISKS_CONF = "/etc/udisks2/mount_options.conf"
EXT_ALLOW = "/etc/acm/ext-allow.txt"
EXT_FORCE = "/etc/acm/ext-force.txt"
SW_ALLOW = "/etc/acm/sw-allow.txt"
DOWNLOAD_STATE = "/etc/acm/download-level"
ACM_VERSION_FILE = "/usr/local/lib/acm/VERSION"
DOT_CONF = "/etc/systemd/resolved.conf.d/90-acm-dns.conf"

# Cloudflare Gateway — Zero Trust team "flyseries", location "office".
# Matched by hostname, so it keeps working on a dynamic public IP.
GATEWAY_DOT = "td4yhzz4mm.cloudflare-gateway.com"
GATEWAY_DOH = "https://td4yhzz4mm.cloudflare-gateway.com/dns-query"
GATEWAY_IPV4 = ("172.64.36.1", "172.64.36.2")

# the in-house extension, hosted on Cloudflare Pages
BOOKING_HELPER_ID = "inpchnfcngecfdcaalcfnpokeacahdpe"
BOOKING_HELPER_URL = "https://booking-helper-ext.pages.dev/update.xml"

# Friendly names for the extensions we ship. Anything else is looked up from the
# store once and cached in ~/.config/acm/ext-names.json.
KNOWN_EXTENSIONS = {
    "ddkjiahejlhfcafbddmgiahcphecmpfh": "uBlock Origin Lite",
    "igkpcodhieompeloncfnbekccinhapdb": "Zoho Vault",
    "dmlmcpcjndojhbflolmdgfpojnjfdlbj": "Zoho Annotator",
    "aapbdbdomjkkjkaonfhkkikfgjllcleb": "Google Translate",
    BOOKING_HELPER_ID: "Booking Helper (in-house)",
}

NAME_CACHE = os.path.expanduser("~/.config/acm/ext-names.json")

# Chrome DownloadRestrictions levels exposed in the Overview tab.
DOWNLOAD_LEVELS = {
    0: "No restrictions — allow all downloads",
    1: "Block dangerous downloads",
    2: "Block dangerous + potentially dangerous (default)",
    3: "Block all downloads",
}


def load_name_cache():
    try:
        with open(NAME_CACHE, encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_name_cache(cache):
    try:
        os.makedirs(os.path.dirname(NAME_CACHE), exist_ok=True)
        with open(NAME_CACHE, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, indent=2)
    except OSError:
        pass


def extension_name(ext_id):
    return KNOWN_EXTENSIONS.get(ext_id) or load_name_cache().get(ext_id) or ""

CRX_URL = ("https://clients2.google.com/service/update2/crx"
           "?response=redirect&prodversion=131.0&acceptformat=crx2,crx3"
           "&x=id%3D{id}%26uc")

ID_RE = re.compile(r"\b([a-p]{32})\b")


# --------------------------------------------------------------------------
def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def human_users():
    users = []
    try:
        with open("/etc/passwd", encoding="utf-8") as fh:
            for line in fh:
                p = line.strip().split(":")
                if len(p) < 7:
                    continue
                try:
                    uid = int(p[2])
                except ValueError:
                    continue
                if 1000 <= uid < 65534:
                    users.append(p[0])
    except OSError:
        pass
    return users


def in_sudo(user):
    rc, out = run(["id", "-nG", user])
    return rc == 0 and "sudo" in out.split()


def tool_version():
    try:
        with open(ACM_VERSION_FILE, encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


def download_level():
    """Current Chrome DownloadRestrictions level (0..3)."""
    try:
        with open(DOWNLOAD_STATE, encoding="utf-8") as fh:
            n = int(fh.read().strip() or "2")
        if n in DOWNLOAD_LEVELS:
            return n
    except (OSError, ValueError):
        pass
    try:
        with open(CHROME_POLICY, encoding="utf-8") as fh:
            n = int(json.load(fh).get("DownloadRestrictions", 2))
        if n in DOWNLOAD_LEVELS:
            return n
    except (OSError, ValueError, TypeError):
        pass
    return 2


def extract_id(text):
    text = text.strip()
    m = ID_RE.search(text)
    return m.group(1) if m else None


def fetch_manifest(ext_id):
    """Download the CRX from Google's update endpoint and read its manifest."""
    req = urllib.request.Request(CRX_URL.format(id=ext_id),
                                 headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=25).read()
    off = data.find(b"PK\x03\x04")          # CRX2 and CRX3 both wrap a zip
    if off < 0:
        raise ValueError("not a CRX payload")
    zf = zipfile.ZipFile(io.BytesIO(data[off:]))
    return json.loads(zf.read("manifest.json").decode("utf-8", "replace"))


def manifest_summary(man, ext_id):
    name = man.get("name", ext_id)
    if name.startswith("__MSG_"):
        name = "(localised name — id %s)" % ext_id
    version = man.get("version", "?")
    perms = man.get("permissions", []) or []
    hosts = man.get("host_permissions", []) or []
    matches = []
    for cs in man.get("content_scripts", []) or []:
        matches.extend(cs.get("matches", []) or [])
    return name, version, perms, hosts, matches


def check_status():
    rows = []

    sudoers = [u for u in human_users() if in_sudo(u)]
    if len(sudoers) == 1:
        rows.append({"label": "Administrator",
                     "detail": "one admin account: %s" % sudoers[0],
                     "state": "ok"})
    elif not sudoers:
        rows.append({"label": "Administrator",
                     "detail": "no admin account — nobody can install or update",
                     "state": "bad"})
    else:
        rows.append({"label": "Administrator",
                     "detail": "%d admin accounts: %s" % (len(sudoers), ", ".join(sudoers)),
                     "state": "warn"})

    ok, detail = False, "absent"
    if os.path.exists(CHROME_POLICY):
        try:
            with open(CHROME_POLICY, encoding="utf-8") as fh:
                pol = json.load(fh)
            ok = pol.get("PasswordManagerEnabled") is False and pol.get("SyncDisabled") is True
            n_allow = len(pol.get("ExtensionInstallAllowlist", []))
            n_force = len(pol.get("ExtensionInstallForcelist", []))
            detail = "passwords off, sync off, %d allowed, %d forced" % (n_allow, n_force)
        except (OSError, ValueError):
            detail = "unreadable"
    rows.append({"label": "Chrome policy", "detail": detail, "state": "ok" if ok else "bad"})

    rc, _ = run(["dpkg", "-l", "gnome-software"])
    rows.append({"label": "GNOME Software",
                 "detail": "installed" if rc == 0 else "removed",
                 "state": "warn" if rc == 0 else "ok"})

    usb_blocked = os.path.exists("/etc/modprobe.d/acm-usb-storage.conf")
    rows.append({"label": "Pendrives",
                 "detail": "blocked — USB storage will not mount" if usb_blocked
                           else "allowed — anyone can plug in a stick",
                 "state": "ok" if usb_blocked else "warn"})

    dl_noexec = False
    rc_mnt, mnt_all = run(["mount"])
    for u in human_users():
        rc, ent = run(["getent", "passwd", u])
        parts = ent.strip().split(":")
        if len(parts) < 6:
            continue
        home = parts[5]
        for line in mnt_all.splitlines():
            if ("%s/Downloads" % home) in line and "noexec" in line:
                dl_noexec = True
    rows.append({"label": "Downloads",
                 "detail": "noexec" if dl_noexec else "executable — a downloaded program can run",
                 "state": "ok" if dl_noexec else "warn"})

    lvl = download_level()
    rows.append({"label": "Chrome downloads",
                 "detail": DOWNLOAD_LEVELS[lvl],
                 "state": "ok" if lvl in (1, 2) else "warn",
                 "download_level": lvl})

    rc, out = run(["systemctl", "is-enabled", "unattended-upgrades"])
    rows.append({"label": "Auto updates",
                 "detail": "enabled" if (rc == 0 and "enabled" in out) else "not enabled",
                 "state": "ok" if (rc == 0 and "enabled" in out) else "bad"})

    rc, out = run(["systemctl", "is-enabled", "acm-drift.timer"])
    drift = rc == 0 and "enabled" in out
    rows.append({"label": "Drift check",
                 "detail": "daily timer active" if drift else "not scheduled",
                 "state": "ok" if drift else "warn"})

    flat = shutil_which("flatpak")
    rows.append({"label": "Flatpak",
                 "detail": "installed — allows per-user installs without sudo" if flat
                           else "not installed",
                 "state": "warn" if flat else "ok"})

    dot_ok, dot_detail = False, "no encrypted DNS configured"
    if os.path.exists(DOT_CONF):
        rc, out = run(["resolvectl", "status"])
        dot_ok = "+DNSOverTLS" in out
        dot_detail = "DoT active — filtered and encrypted" if dot_ok else "configured but NOT active"
    rows.append({"label": "Encrypted DNS", "detail": dot_detail,
                 "state": "ok" if dot_ok else "warn"})

    rc, out = run(["lsblk", "-o", "FSTYPE"])
    rows.append({"label": "Disk encryption",
                 "detail": "LUKS present" if "crypto_LUKS" in out else "no LUKS",
                 "state": "ok" if "crypto_LUKS" in out else "warn"})
    return rows


# Small stylesheet so the panel reads as one tidy table instead of GTK's
# defaults: compact status pills, aligned controls, a fixed-size switch.
# Every colour is a tint over the theme background, so it stays legible in
# both light and dark themes.
CSS = b"""
.acm-head       { margin-bottom: 4px; }
.acm-title      { font-size: 15px; font-weight: 700; }
.acm-version    { font-size: 11px; opacity: 0.55; }
.acm-state      { border-radius: 4px; padding: 1px 8px; margin: 2px 0; }
.acm-state-ok   { background: alpha(#1a7f37, 0.14); color: #1a7f37; }
.acm-state-warn { background: alpha(#9a6700, 0.16); color: #9a6700; }
.acm-state-bad  { background: alpha(#b42318, 0.16); color: #b42318; }
.acm-key        { padding: 3px 0; }
.acm-detail     { opacity: 0.85; }
.acm-log        { padding: 6px 8px; }
.acm-primary    { background-image: none; background-color: #2f74d0;
                  border-color: #2765b6; color: #fff; font-weight: 600;
                  text-shadow: none; }
.acm-primary:hover { background-color: #2765b6; }
.acm-chip       { border-radius: 4px; padding: 1px 8px; }
.acm-chip-force { background: alpha(#1b5aa8, 0.14); color: #1b5aa8; }
.acm-chip-allow { background: alpha(#4b5158, 0.12); color: #454b52; }
switch          { min-width: 42px; min-height: 22px; }
switch slider   { min-width: 16px; min-height: 16px; }
"""


def apply_css():
    """Best-effort: a themeless GTK still works if this fails."""
    try:
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:  # noqa: BLE001
        pass


def shutil_which(name):
    for d in os.environ.get("PATH", "").split(":"):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


# --------------------------------------------------------------------------
class ACM(Gtk.Window):
    def __init__(self):
        apply_css()
        super().__init__(title="Admin Control Manager")
        self.set_default_size(920, 760)
        self.set_border_width(12)
        self.busy = False
        self._name_lookup_running = False

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(outer)

        head = Gtk.Box(spacing=10)
        head.get_style_context().add_class("acm-head")
        title = Gtk.Label()
        title.set_markup("Admin Control Manager")
        title.get_style_context().add_class("acm-title")
        title.set_xalign(0)
        head.pack_start(title, False, False, 0)
        ver = Gtk.Label(label="v%s" % tool_version())
        ver.get_style_context().add_class("acm-version")
        ver.set_valign(Gtk.Align.CENTER)
        head.pack_start(ver, False, False, 0)
        upd = Gtk.Button(label="Check for updates")
        upd.set_tooltip_text("Check the signed release channel for a newer ACM version")
        upd.set_valign(Gtk.Align.CENTER)
        upd.connect("clicked", self.on_update_clicked)
        head.pack_end(upd, False, False, 0)
        outer.pack_start(head, False, False, 0)

        self.nb = Gtk.Notebook()
        outer.pack_start(self.nb, True, True, 0)

        self.build_overview()
        self.build_extensions()
        self.build_software()
        self.build_network()
        self.build_accounts()

        lf = Gtk.Frame(label="Output")
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(170)
        self.log = Gtk.TextView()
        self.log.set_editable(False)
        self.log.set_monospace(True)
        self.log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log.get_style_context().add_class("acm-log")
        sw.add(self.log)
        lf.add(sw)
        outer.pack_start(lf, False, False, 0)
        self.buf = self.log.get_buffer()

        self.append("Ready.\n")
        if not os.path.exists(HELPER):
            self.append("!! %s not found — run install.sh\n" % HELPER)
        self.refresh()
        self.maybe_unlock()

    # ------------------------------------------------------------------ log
    def append(self, text):
        self.buf.insert(self.buf.get_end_iter(), text)
        mark = self.buf.create_mark(None, self.buf.get_end_iter(), False)
        self.log.scroll_mark_onscreen(mark)

    def log_line(self, text):
        self.append(text)
        return False

    # -------------------------------------------------------------- overview
    def build_overview(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
        self.nb.append_page(box, Gtk.Label(label="Overview"))

        frame = Gtk.Frame(label="Current state")
        self.grid = Gtk.Grid(column_spacing=14, row_spacing=6, margin=12)
        frame.add(self.grid)
        box.pack_start(frame, False, False, 0)

        bar = Gtk.Box(spacing=8)
        bar.set_margin_top(2)
        box.pack_start(bar, False, False, 0)

        b = Gtk.Button(label="Refresh / verify")
        b.connect("clicked", lambda *_: self.refresh())
        bar.pack_start(b, False, False, 0)

        b = Gtk.Button(label="Apply all hardening")
        b.get_style_context().add_class("acm-primary")
        b.set_tooltip_text("Policy, Firefox, USB noexec, updates, USB logging, drift timer")
        b.connect("clicked", self.on_action, "hardening-all",
                  "Apply all hardening steps? (accounts are not touched)", None)
        bar.pack_start(b, False, False, 0)

        b = Gtk.Button(label="Remove GNOME Software")
        b.connect("clicked", self.on_action, "remove-software-center",
                  "Remove the GUI package installer?", None)
        bar.pack_start(b, False, False, 0)

        b = Gtk.Button(label="Write report")
        b.connect("clicked", self.on_action, "report", None, None)
        bar.pack_start(b, False, False, 0)

        b = Gtk.Button(label="Run drift check now")
        b.connect("clicked", self.on_action, "drift", None, None)
        bar.pack_start(b, False, False, 0)

        b = Gtk.Button(label="Lock admin")
        b.set_tooltip_text("Forget the cached authorisation now")
        b.connect("clicked", self.on_lock)
        bar.pack_start(b, False, False, 0)

    def on_lock(self, _b):
        try:
            subprocess.run(["sudo", "-k"], capture_output=True, timeout=10)
            self.append("Admin locked — the next action will ask for the password.\n")
        except Exception as exc:  # noqa: BLE001
            self.append("lock failed: %s\n" % exc)

    def maybe_unlock(self):
        me = getpass.getuser()
        if not in_sudo(me):
            self.append("This account is not an administrator — actions will fail.\n")
            return
        if not os.path.exists(ASKPASS):
            self.append("No graphical password prompt installed — re-run install.sh.\n")
            return
        self.append("Unlocking admin: one password prompt, valid for 15 minutes...\n")
        threading.Thread(target=self._unlock_worker, daemon=True).start()

    def _unlock_worker(self):
        try:
            p = subprocess.run(["sudo", "-A", "-v"], capture_output=True,
                               text=True, timeout=120)
            if p.returncode == 0:
                GLib.idle_add(self.append,
                              "Admin unlocked — no further prompts for 15 minutes.\n")
            else:
                GLib.idle_add(self.append,
                              "Unlock cancelled — each action will ask for the password.\n")
        except Exception as exc:  # noqa: BLE001
            GLib.idle_add(self.append, "unlock failed: %s\n" % exc)
        return False

    def on_usb_switch(self, _sw, allowed):
        if self.busy:
            return False
        if allowed:
            self.on_action(None, "usb-allow",
                           "Allow pendrives on this machine?\n\n"
                           "USB storage will mount again, and files on it can be run. "
                           "Turn this back off when you've finished.", None)
        else:
            self.on_action(None, "usb-block", None, None)
        return False

    def on_download_level(self, combo):
        if self.busy:
            self.refresh()
            return
        lvl_id = combo.get_active_id()
        if lvl_id is None:
            return
        try:
            lvl = int(lvl_id)
        except ValueError:
            return
        if lvl == download_level():
            return
        if lvl in (0, 3):
            if lvl == 0:
                msg = ("Allow all downloads?\n\nThis removes the Chrome download "
                       "restriction policy. Continue?")
            else:
                msg = ("Block ALL downloads?\n\nBoarding passes and tickets cannot "
                       "be downloaded while this is on. Continue?")
            dlg = Gtk.MessageDialog(transient_for=self, flags=0,
                                    message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.OK_CANCEL, text=msg)
            resp = dlg.run()
            dlg.destroy()
            if resp != Gtk.ResponseType.OK:
                self.refresh()
                return
        self.on_action(None, "download-level", None, None, [str(lvl)])

    def refresh(self):
        for child in self.grid.get_children():
            self.grid.remove(child)
        rows = check_status()
        marks = {"ok": "PASS", "warn": "WARN", "bad": "FAIL"}
        for i, r in enumerate(rows):
            lab = Gtk.Label()
            lab.set_markup("%s" % GLib.markup_escape_text(r["label"]))
            lab.set_xalign(0)
            lab.set_size_request(150, -1)
            lab.set_valign(Gtk.Align.CENTER)
            lab.get_style_context().add_class("acm-key")
            self.grid.attach(lab, 0, i, 1, 1)

            # status pill, not just coloured text: the colour reads from a
            # glance across the whole table, the word reads on close look.
            st = Gtk.Label()
            st.set_markup('<span size="small" weight="bold">%s</span>' % marks[r["state"]])
            st.get_style_context().add_class("acm-state")
            st.get_style_context().add_class("acm-state-%s" % r["state"])
            st.set_valign(Gtk.Align.CENTER)
            st.set_halign(Gtk.Align.START)
            st.set_size_request(58, -1)
            self.grid.attach(st, 1, i, 1, 1)

            det = Gtk.Label(label="" if r["label"] == "Chrome downloads" else r["detail"])
            det.set_xalign(0)
            det.set_line_wrap(True)
            det.set_hexpand(True)
            det.set_valign(Gtk.Align.CENTER)
            det.get_style_context().add_class("acm-detail")
            self.grid.attach(det, 2, i, 1, 1)

            # one switch: pendrives allowed / not allowed
            if r["label"].startswith("Pendrive"):
                sw = Gtk.Switch()
                sw.set_active(r["state"] != "ok")     # active == allowed
                sw.set_valign(Gtk.Align.CENTER)
                sw.set_halign(Gtk.Align.END)
                sw.set_hexpand(False)
                sw.set_tooltip_text(
                    "Off: pendrives are blocked — nothing mounts.\n"
                    "On: pendrives work again. Meant to be temporary.")
                sw.connect("state-set", self.on_usb_switch)
                holder = Gtk.Box()
                holder.set_halign(Gtk.Align.END)
                holder.pack_start(sw, False, False, 0)
                self.grid.attach(holder, 3, i, 1, 1)

            if r["label"] == "Chrome downloads":
                combo = Gtk.ComboBoxText()
                for lvl in (0, 1, 2, 3):
                    combo.append(str(lvl), DOWNLOAD_LEVELS[lvl])
                combo.set_active_id(str(r["download_level"]))
                combo.set_valign(Gtk.Align.CENTER)
                combo.set_halign(Gtk.Align.END)
                combo.set_tooltip_text(
                    "Chrome DownloadRestrictions policy. "
                    "Restart Chrome to apply.")
                combo.connect("changed", self.on_download_level)
                holder = Gtk.Box()
                holder.set_halign(Gtk.Align.END)
                holder.pack_start(combo, False, False, 0)
                self.grid.attach(holder, 3, i, 1, 1)
        self.grid.show_all()

        bad = [r["label"] for r in rows if r["state"] == "bad"]
        self.append("Verify: %s\n" % ("all pass" if not bad else "needs attention → " + ", ".join(bad)))
        self.refresh_ext_list()
        self.refresh_sw_list()

    # ------------------------------------------------------------ extensions
    def build_extensions(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
        self.nb.append_page(box, Gtk.Label(label="Extensions"))

        info = Gtk.Label()
        info.set_markup(
            "<b>Adding an extension</b>\n"
            "Paste a Chrome Web Store link or the 32-character ID. The tool downloads\n"
            "the package and shows every permission it asks for before you approve it.")
        info.set_xalign(0)
        box.pack_start(info, False, False, 0)

        row = Gtk.Box(spacing=6)
        box.pack_start(row, False, False, 0)
        self.ext_entry = Gtk.Entry()
        self.ext_entry.set_placeholder_text("https://chromewebstore.google.com/detail/... or extension id")
        row.pack_start(self.ext_entry, True, True, 0)
        b = Gtk.Button(label="Look up")
        b.connect("clicked", self.on_lookup)
        row.pack_start(b, False, False, 0)

        self.ext_list = Gtk.ListBox()
        sf = Gtk.ScrolledWindow()
        sf.set_min_content_height(150)
        sf.add(self.ext_list)

        fr = Gtk.Frame(label="Allowed")
        fr.add(sf)
        box.pack_start(fr, True, True, 0)

        frow = Gtk.Box(spacing=6)
        box.pack_start(frow, False, False, 0)
        self.force_id = Gtk.Entry()
        self.force_id.set_placeholder_text("your extension id")
        self.force_url = Gtk.Entry()
        self.force_url.set_placeholder_text("https://ext.example.com/update.xml")
        frow.pack_start(self.force_id, False, False, 0)
        frow.pack_start(self.force_url, True, True, 0)
        b = Gtk.Button(label="Force-install")
        b.set_tooltip_text("Deploy your internal extension and keep it updated")
        b.connect("clicked", self.on_force)
        frow.pack_start(b, False, False, 0)

        internal = Gtk.Box(spacing=6)
        box.pack_start(internal, False, False, 0)
        b = Gtk.Button(label="Install booking-helper (in-house)")
        b.set_tooltip_text("Force-install our own extension and keep it updated")
        b.connect("clicked", self.on_install_booking_helper)
        internal.pack_start(b, False, False, 0)
        hint2 = Gtk.Label(label="installs from the policy; no developer mode needed")
        hint2.get_style_context().add_class("dim-label")
        internal.pack_start(hint2, False, False, 0)

        note = Gtk.Label()
        note.set_markup(
            "<i>Unpacked extensions loaded in developer mode are not affected by this list.\n"
            "Deploy your own extension as a CRX so it can be force-installed and locked.</i>")
        note.set_xalign(0)
        note.set_line_wrap(True)
        box.pack_start(note, False, False, 0)

    def refresh_ext_list(self):
        for child in self.ext_list.get_children():
            self.ext_list.remove(child)
        allowed = read_lines(EXT_ALLOW)
        forced = dict(
            (ln.split("|")[0].strip(), ln.split("|", 1)[1].strip())
            for ln in read_lines(EXT_FORCE) if "|" in ln
        )
        ids = sorted(set(allowed) | set(forced))
        if not ids:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="No extensions approved yet.", xalign=0))
            self.ext_list.add(row)
        for eid in ids:
            row = Gtk.ListBoxRow()
            hb = Gtk.Box(spacing=10, margin=4)

            name = extension_name(eid)
            title = Gtk.Label(xalign=0)
            title.set_markup("<b>%s</b>\n<span size=\"small\" foreground=\"#6b7280\">%s</span>"
                             % (GLib.markup_escape_text(name or "Unknown extension"), eid))
            hb.pack_start(title, True, True, 0)

            tag = "force-installed" if eid in forced else "allowed"
            chip = Gtk.Label()
            chip.set_markup('<span size="small" weight="bold">%s</span>' % tag)
            chip.get_style_context().add_class("acm-chip")
            chip.get_style_context().add_class(
                "acm-chip-force" if eid in forced else "acm-chip-allow")
            chip.set_valign(Gtk.Align.CENTER)
            hb.pack_start(chip, False, False, 0)

            btn = Gtk.Button(label="Remove")
            btn.connect("clicked", self.on_ext_remove, eid)
            hb.pack_start(btn, False, False, 0)
            row.add(hb)
            self.ext_list.add(row)
        self.ext_list.show_all()

        # look up the name of anything we don't recognise, once
        unknown = [i for i in ids if not extension_name(i)]
        if unknown and not self._name_lookup_running:
            self._name_lookup_running = True
            threading.Thread(target=self._fetch_names, args=(unknown,), daemon=True).start()

    def _fetch_names(self, ids):
        cache = load_name_cache()
        changed = False
        for eid in ids:
            try:
                man = fetch_manifest(eid)
                name = manifest_summary(man, eid)[0]
                if name and not name.startswith("("):
                    cache[eid] = name
                    changed = True
            except Exception:
                continue
        if changed:
            save_name_cache(cache)
            GLib.idle_add(self.refresh_ext_list)
        self._name_lookup_running = False
        return False

    def on_ext_remove(self, _b, eid):
        self.on_action(None, "ext-deny", "Remove %s?" % eid, eid)

    def on_install_booking_helper(self, _b):
        self.on_action(None, "ext-force",
                       "Force-install the booking-helper on this machine?\n\n"
                       "Chrome downloads it on next launch and updates it by itself.",
                       None, [BOOKING_HELPER_ID, BOOKING_HELPER_URL])

    def on_force(self, _b):
        eid = extract_id(self.force_id.get_text()) or self.force_id.get_text().strip()
        url = self.force_url.get_text().strip()
        if not eid or not url:
            self.append("Force-install needs both an ID and an update URL.\n")
            return
        self.on_action(None, "ext-force", "Force-install %s?" % eid, None, [eid, url])

    def on_lookup(self, _b):
        raw = self.ext_entry.get_text().strip()
        eid = extract_id(raw)
        if not eid:
            self.append("No valid extension ID found in: %s\n" % raw)
            return
        self.append("\nLooking up %s ...\n" % eid)

        def worker():
            try:
                man = fetch_manifest(eid)
                name, ver, perms, hosts, matches = manifest_summary(man, eid)
                GLib.idle_add(self.show_extension_dialog, eid, name, ver, perms, hosts, matches)
            except Exception as exc:  # noqa: BLE001
                GLib.idle_add(self.append, "Lookup failed: %s\n" % exc)

        threading.Thread(target=worker, daemon=True).start()

    def show_extension_dialog(self, eid, name, ver, perms, hosts, matches):
        dlg = Gtk.Dialog(title="Review extension", transient_for=self, flags=0)
        dlg.set_default_size(560, 420)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Allow", Gtk.ResponseType.OK)

        area = dlg.get_content_area()
        head = Gtk.Label()
        head.set_markup("<b>%s</b>\n<small>%s — version %s</small>"
                        % (GLib.markup_escape_text(str(name)), eid, ver))
        head.set_xalign(0)
        head.set_line_wrap(True)
        area.pack_start(head, False, False, 6)

        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_monospace(True)
        b = tv.get_buffer()

        def sect(title, items):
            b.insert(b.get_end_iter(), "%s\n" % title)
            if items:
                for it in items:
                    b.insert(b.get_end_iter(), "   - %s\n" % it)
            else:
                b.insert(b.get_end_iter(), "   (none)\n")
            b.insert(b.get_end_iter(), "\n")

        sect("Permissions", perms)
        sect("Host permissions", hosts)
        sect("Content-script access", sorted(set(matches)))
        if any(p in ("cookies", "<all_urls>", "debugger", "proxy") for p in list(perms) + list(hosts)):
            b.insert(b.get_end_iter(),
                     "This extension asks for broad access.\n"
                     "Approve only if you know why it needs that.\n")

        sw = Gtk.ScrolledWindow()
        sw.add(tv)
        area.pack_start(sw, True, True, 0)
        dlg.show_all()

        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK:
            cache = load_name_cache()
            cache[eid] = str(name)
            save_name_cache(cache)
            self.on_action(None, "ext-allow", "Approve %s?" % eid, eid)
        else:
            self.append("Not approved: %s\n" % eid)

    # -------------------------------------------------------------- software
    def build_software(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
        self.nb.append_page(box, Gtk.Label(label="Software"))

        info = Gtk.Label()
        info.set_markup(
            "<b>Approved software only</b>\n"
            "Staff cannot install anything — they are not in sudo. This list is the\n"
            "admin's catalogue: 'Install approved' runs apt for these packages and nothing else.")
        info.set_xalign(0)
        box.pack_start(info, False, False, 0)

        row = Gtk.Box(spacing=6)
        box.pack_start(row, False, False, 0)
        self.sw_entry = Gtk.Entry()
        self.sw_entry.set_placeholder_text("package name, e.g. keepassxc")
        row.pack_start(self.sw_entry, True, True, 0)
        b = Gtk.Button(label="Add to approved")
        b.connect("clicked", self.on_sw_add)
        row.pack_start(b, False, False, 0)
        b = Gtk.Button(label="Install approved")
        b.connect("clicked", self.on_sw_install)
        row.pack_start(b, False, False, 0)

        self.sw_list = Gtk.ListBox()
        fr = Gtk.Frame(label="Approved packages")
        sf = Gtk.ScrolledWindow()
        sf.set_min_content_height(180)
        sf.add(self.sw_list)
        fr.add(sf)
        box.pack_start(fr, True, True, 0)

    def refresh_sw_list(self):
        for child in self.sw_list.get_children():
            self.sw_list.remove(child)
        pkgs = read_lines(SW_ALLOW)
        if not pkgs:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="Nothing approved yet.", xalign=0))
            self.sw_list.add(row)
        for p in pkgs:
            row = Gtk.ListBoxRow()
            hb = Gtk.Box(spacing=8, margin=4)
            hb.pack_start(Gtk.Label(label=p, xalign=0), True, True, 0)
            btn = Gtk.Button(label="Remove")
            btn.connect("clicked", lambda _b, name=p: self.on_action(
                None, "sw-deny", "Remove %s from the approved list?" % name, name))
            hb.pack_start(btn, False, False, 0)
            row.add(hb)
            self.sw_list.add(row)
        self.sw_list.show_all()

    def on_sw_add(self, _b):
        pkg = self.sw_entry.get_text().strip()
        if not pkg:
            return
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", pkg):
            self.append("'%s' does not look like a package name.\n" % pkg)
            return
        self.on_action(None, "sw-allow", "Add %s to the approved list?" % pkg, pkg)
        self.sw_entry.set_text("")

    def on_sw_install(self, _b):
        self.on_action(None, "sw-install",
                       "Install only the approved packages listed here?", None)

    # --------------------------------------------------------------- network
    def build_network(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
        self.nb.append_page(box, Gtk.Label(label="Network"))

        info = Gtk.Label()
        info.set_markup(
            "<b>Encrypted, filtered DNS for this machine</b>\n"
            "Points systemd-resolved at a DNS-over-TLS hostname. This is not tied to your\n"
            "public IP, so it keeps working on a dynamic IP or behind CGNAT.\n"
            "Browser DoH is already disabled by the Chrome/Firefox policy, so browsers use this.")
        info.set_xalign(0)
        info.set_line_wrap(True)
        box.pack_start(info, False, False, 0)

        row = Gtk.Box(spacing=6)
        box.pack_start(row, False, False, 0)

        self.dns_kind = Gtk.ComboBoxText()
        for label in ("Cloudflare Gateway — office (flyseries)",
                      "Cloudflare Gateway (paste a hostname)",
                      "NextDNS (profile hostname)",
                      "Quad9",
                      "Custom hostname"):
            self.dns_kind.append_text(label)
        self.dns_kind.set_active(0)
        self.dns_kind.connect("changed", self.on_dns_kind)
        row.pack_start(self.dns_kind, False, False, 0)

        self.dns_entry = Gtk.Entry()
        self.dns_entry.set_placeholder_text(GATEWAY_DOT)
        self.dns_entry.set_text(GATEWAY_DOT)
        row.pack_start(self.dns_entry, True, True, 0)

        act = Gtk.Box(spacing=6)
        box.pack_start(act, False, False, 0)
        b = Gtk.Button(label="Apply")
        b.set_tooltip_text("Write the resolver config and restart systemd-resolved")
        b.connect("clicked", self.on_dns_apply)
        act.pack_start(b, False, False, 0)
        b = Gtk.Button(label="Verify")
        b.connect("clicked", self.on_action, "dns-status", None, None)
        act.pack_start(b, False, False, 0)
        b = Gtk.Button(label="Reset to DHCP")
        b.connect("clicked", self.on_action, "dns-reset",
                  "Remove the encrypted DNS config and go back to the router's DNS?", None)
        act.pack_start(b, False, False, 0)

        self.dns_view = Gtk.TextView()
        self.dns_view.set_editable(False)
        self.dns_view.set_monospace(True)
        fr = Gtk.Frame(label="Current resolver")
        sw = Gtk.ScrolledWindow()
        sw.set_min_content_height(180)
        sw.add(self.dns_view)
        fr.add(sw)
        box.pack_start(fr, True, True, 0)

        self.refresh_dns()

    def on_dns_kind(self, combo):
        kind = combo.get_active_text() or ""
        if kind.startswith("Cloudflare Gateway — office"):
            self.dns_entry.set_text(GATEWAY_DOT)
        elif kind.startswith("Cloudflare Gateway"):
            self.dns_entry.set_text("")
            self.dns_entry.set_placeholder_text(
                "<location-id>.cloudflare-gateway.com  (Traffic controls > DNS locations)")
        elif kind.startswith("NextDNS"):
            self.dns_entry.set_text("")
            self.dns_entry.set_placeholder_text("<profile-id>.dns.nextdns.io")
        elif kind == "Quad9":
            self.dns_entry.set_text("dns.quad9.net")
        else:
            self.dns_entry.set_text("")
            self.dns_entry.set_placeholder_text("resolver.example.com")

    def on_dns_apply(self, _b):
        host = self.dns_entry.get_text().strip()
        host = host.replace("https://", "").replace("http://", "").split("/")[0]
        if not host or not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
            self.append("Enter a valid hostname, e.g. abc123.cloudflare-gateway.com\n")
            return
        self.on_action(None, "dns-dot", "Point this machine's DNS at %s over TLS?" % host, None, [host])
        GLib.timeout_add_seconds(3, self._later_dns)

    def _later_dns(self):
        self.refresh_dns()
        return False

    def refresh_dns(self):
        lines = []
        try:
            with open(DOT_CONF, encoding="utf-8") as fh:
                lines.append(fh.read().strip())
        except OSError:
            lines.append("(no managed resolver config — using DHCP/router DNS)")
        lines.append("")
        rc, out = run(["resolvectl", "status"])
        keep = [ln for ln in out.splitlines()
                if any(k in ln for k in ("Current DNS Server", "DNS Servers",
                                         "Protocols", "DNSOverTLS", "Link", ":"))]
        lines.extend(keep[:20])
        self.dns_view.get_buffer().set_text("\n".join(lines))

    # -------------------------------------------------------------- accounts
    def build_accounts(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=10)
        self.nb.append_page(box, Gtk.Label(label="Accounts"))

        head = Gtk.Box(spacing=8)
        box.pack_start(head, False, False, 0)
        title = Gtk.Label()
        title.set_markup("<b>ACCOUNTS ON THIS MACHINE</b>")
        title.set_xalign(0)
        head.pack_start(title, False, False, 0)

        verify = Gtk.Button(label="Verify separation")
        verify.set_tooltip_text("Check that exactly one account has sudo")
        verify.connect("clicked", self.on_action, "user-separation", None, None)
        head.pack_end(verify, False, False, 0)

        add = Gtk.Button(label="+ New account")
        add.set_tooltip_text("Create a standard account with no sudo access")
        add.connect("clicked", self.on_new_form_toggle)
        head.pack_end(add, False, False, 0)

        # ---- create form, hidden until + is pressed ----------------------
        self.new_revealer = Gtk.Revealer()
        self.new_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)

        form = Gtk.Frame(label="New standard account")
        grid = Gtk.Grid(column_spacing=10, row_spacing=8, margin=10)
        form.add(grid)

        grid.attach(Gtk.Label(label="Username", xalign=0), 0, 0, 1, 1)
        self.new_user = Gtk.Entry()
        self.new_user.set_placeholder_text("lowercase, e.g. shajul")
        self.new_user.set_hexpand(True)
        grid.attach(self.new_user, 1, 0, 1, 1)

        grid.attach(Gtk.Label(label="Password", xalign=0), 0, 1, 1, 1)
        self.new_pw = Gtk.Entry()
        self.new_pw.set_visibility(False)
        self.new_pw.set_placeholder_text("at least 12 characters")
        self.new_pw.set_hexpand(True)
        grid.attach(self.new_pw, 1, 1, 1, 1)

        btns = Gtk.Box(spacing=6)
        grid.attach(btns, 1, 2, 1, 1)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", self.on_new_form_toggle)
        btns.pack_end(cancel, False, False, 0)
        create = Gtk.Button(label="Create account")
        create.get_style_context().add_class("suggested-action")
        create.connect("clicked", self.on_user_create)
        btns.pack_end(create, False, False, 0)

        self.new_revealer.add(form)
        box.pack_start(self.new_revealer, False, False, 0)

        # ---- the list ----------------------------------------------------
        frame = Gtk.Frame(label="Accounts")
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(150)
        self.user_list = Gtk.ListBox()
        self.user_list.set_selection_mode(Gtk.SelectionMode.NONE)
        sw.add(self.user_list)
        frame.add(sw)
        box.pack_start(frame, True, True, 0)

        hint = Gtk.Label()
        hint.set_xalign(0)
        hint.set_line_wrap(True)
        hint.set_markup(
            "<small>Tick <b>Administrator</b> to give an account sudo rights. The last "
            "administrator cannot be unticked.\n"
            "Tick <b>Show on login</b> to make an account appear at the greeter — usually "
            "unticked for the admin, which you then sign in to with \u201cNot listed?\u201d "
            "or <tt>su - sysadmin</tt>.</small>")
        box.pack_start(hint, False, False, 0)

        self.refresh_users()

    def on_new_form_toggle(self, *_a):
        self.new_revealer.set_reveal_child(not self.new_revealer.get_reveal_child())
        if self.new_revealer.get_reveal_child():
            self.new_user.grab_focus()

    # ------------------------------------------------------------------
    def user_row(self, user):
        row = Gtk.ListBoxRow()
        box = Gtk.Box(spacing=12, margin=4)
        row.add(box)

        name = Gtk.Label(label=user, xalign=0)
        name.set_width_chars(16)
        box.pack_start(name, False, False, 0)

        # --- administrator: a state, so a checkbox ------------------------
        is_admin = in_sudo(user)
        admins = [u for u in human_users() if in_sudo(u)]
        admin_chk = Gtk.CheckButton(label="Administrator (sudo)")
        admin_chk.set_active(is_admin)
        if is_admin and len(admins) == 1:
            admin_chk.set_sensitive(False)
            admin_chk.set_tooltip_text(
                "%s is the only administrator. Add a second admin before removing this one."
                % user)
        else:
            admin_chk.set_tooltip_text("Ticked = in the sudo group. Unticking removes sudo access.")
        admin_chk.connect("toggled", self.on_admin_toggle, user)
        box.pack_end(self.user_menu(user), False, False, 0)

        # --- login screen: also a state, also a checkbox ------------------
        login_chk = Gtk.CheckButton(label="Show on login")
        login_chk.set_active(not self.user_is_hidden(user))
        login_chk.connect("toggled", self.on_login_toggle, user)
        box.pack_end(login_chk, False, False, 0)

        box.pack_end(admin_chk, False, False, 0)
        return row

    def on_admin_toggle(self, chk, user):
        if self.busy:
            return
        if chk.get_active():
            self.on_action(None, "sudo-add",
                           "Give '%s' administrator rights?\n\n"
                           "An administrator can install software and change any "
                           "setting on this machine." % user, user)
        else:
            self.on_action(None, "sudo-remove",
                           "Remove administrator rights from '%s'?" % user, user)

    def user_is_hidden(self, user):
        try:
            with open("/var/lib/AccountsService/users/%s" % user, encoding="utf-8") as fh:
                return "Hidden=true" in fh.read()
        except OSError:
            return False

    def user_menu(self, user):
        mb = Gtk.MenuButton()
        mb.set_label("\u22ef")
        mb.set_tooltip_text("More actions")
        pop = Gtk.Popover()
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=4, spacing=2)

        def item(label, action, extra=None, extra_list=None, confirm=None):
            b = Gtk.ModelButton(text=label)
            def go(*_a):
                pop.popdown()
                self.on_action(None, action, confirm, extra, extra_list)
            b.connect("clicked", go)
            vbox.pack_start(b, False, False, 0)

        # sensible for every account: it stops "download and run" without
        # interfering with `apt install ./file.deb`, which does not need +x
        item("noexec on ~/Downloads", "downloads-noexec", extra_list=[user],
             confirm="Make ~/Downloads non-executable for '%s'?\n\n"
                     "PDFs and files still open. Programs cannot be run from there."
                     % user)

        vbox.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        rename_btn = Gtk.ModelButton(text="Rename account\u2026")
        def go_rename(*_a):
            pop.popdown()
            self.open_rename_dialog(user)
        rename_btn.connect("clicked", go_rename)
        vbox.pack_start(rename_btn, False, False, 0)

        pop.add(vbox)
        vbox.show_all()
        mb.set_popover(pop)
        return mb

    def open_rename_dialog(self, user):
        me = getpass.getuser()
        dlg = Gtk.Dialog(title="Rename account", transient_for=self, flags=0)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Rename", Gtk.ResponseType.OK)
        dlg.set_default_size(430, -1)

        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)

        area.pack_start(Gtk.Label(label="Rename '%s' to:" % user, xalign=0), False, False, 0)
        entry = Gtk.Entry()
        entry.set_text(user)
        area.pack_start(entry, False, False, 0)

        note = Gtk.Label(xalign=0)
        note.set_line_wrap(True)
        if user == me:
            note.set_markup(
                "<small><b>You are logged in as this account.</b>\n"
                "A running account cannot be renamed in place, so this is staged and\n"
                "applied on the next boot, before the login screen. Reboot afterwards\n"
                "and sign in with the new name.</small>")
        else:
            note.set_markup(
                "<small>Applied immediately. The account must not have an open session\n"
                "on another terminal or as another logged-in user.</small>")
        area.pack_start(note, False, False, 0)
        dlg.show_all()

        resp = dlg.run()
        new = entry.get_text().strip().lower()
        dlg.destroy()

        if resp != Gtk.ResponseType.OK:
            return
        if not re.fullmatch(r"[a-z0-9_-]{3,32}", new or ""):
            self.append("Name must be lowercase letters, digits, - or _, 3-32 chars.\n")
            return
        if new == user:
            self.append("Same name — nothing to do.\n")
            return

        action = "user-rename-stage" if user == me else "user-rename"
        self.on_action(None, action, "Rename '%s' to '%s'?" % (user, new), None, [user, new])

    def on_login_toggle(self, chk, user):
        if self.busy:
            return
        if chk.get_active():
            self.on_action(None, "user-show", None, user)
        else:
            self.on_action(None, "user-hide", None, user)

    def refresh_users(self):
        for child in self.user_list.get_children():
            self.user_list.remove(child)

        users = human_users()
        if not users:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="no human accounts found", xalign=0))
            self.user_list.add(row)
        for u in users:
            self.user_list.add(self.user_row(u))
        self.user_list.show_all()

    # --- create -----------------------------------------------------------
    def on_user_create(self, _b):
        user = self.new_user.get_text().strip().lower()
        pw = self.new_pw.get_text()

        if not re.fullmatch(r"[a-z0-9_-]{3,32}", user or ""):
            self.append("Username: lowercase letters, digits, - or _, 3-32 chars.\n")
            return
        if len(pw) < 12:
            self.append("Password must be at least 12 characters.\n")
            return

        # chpasswd reads user:password from a file, so the password never
        # appears in the process list. The helper deletes it immediately.
        import tempfile
        fd, path = tempfile.mkstemp(prefix="acm-pw-")
        with os.fdopen(fd, "w") as fh:
            fh.write("%s:%s\n" % (user, pw))
        os.chmod(path, 0o600)
        self.new_pw.set_text("")

        def cleanup(p):
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass
            return False

        GLib.timeout_add_seconds(180, cleanup, path)
        self.new_revealer.set_reveal_child(False)

        self.on_action(None, "user-create",
                       "Create standard account '%s' (no sudo)?" % user,
                       None, [user, path])

    # --------------------------------------------------------------- updates
    def on_update_clicked(self, _b):
        if self.busy:
            self.append("Busy — wait for the current action.\n")
            return
        if not os.path.exists(HELPER):
            self.append("Helper missing: %s\n" % HELPER)
            return
        self.busy = True
        self.append("\n$ sudo -A %s update-check\n" % HELPER)
        threading.Thread(target=self._update_check_worker, daemon=True).start()

    def _update_check_worker(self):
        cmd = ["sudo", "-A", HELPER, "update-check"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            rc = p.returncode
            out = (p.stdout or "") + (p.stderr or "")
        except Exception as exc:  # noqa: BLE001
            rc, out = 1, "ERROR: %s\n" % exc
        GLib.idle_add(self._update_check_done, rc, out)

    def _update_check_done(self, rc, out):
        self.busy = False
        self.append(out)
        if rc != 0:
            self.append("-- update check failed --\n")
            return False
        m = re.search(r"UPDATE_AVAILABLE current=(\S+) latest=(\S+)", out)
        if m:
            cur, latest = m.group(1), m.group(2)
            dlg = Gtk.MessageDialog(
                transient_for=self, flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text="Update available: %s → %s\n\nDownload and install now?" % (cur, latest))
            resp = dlg.run()
            dlg.destroy()
            if resp == Gtk.ResponseType.OK:
                self.on_action(None, "self-update", None, None)
        return False

    # ---------------------------------------------------------------- action
    def on_action(self, _btn, action, confirm, extra=None, extra_list=None):
        if self.busy:
            self.append("Busy — wait for the current action.\n")
            return
        if confirm:
            dlg = Gtk.MessageDialog(transient_for=self, flags=0,
                                    message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.OK_CANCEL, text=confirm)
            resp = dlg.run()
            dlg.destroy()
            if resp != Gtk.ResponseType.OK:
                return
        if not os.path.exists(HELPER):
            self.append("Helper missing: %s\n" % HELPER)
            return

        cmd = ["sudo", "-A", HELPER, action]
        if extra:
            cmd.append(extra)
        if extra_list:
            cmd.extend(extra_list)

        self.busy = True
        self.append("\n$ %s\n" % " ".join(cmd))
        threading.Thread(target=self._worker, args=(cmd,), daemon=True).start()

    def _worker(self, cmd):
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in proc.stdout:
                GLib.idle_add(self.log_line, line)
            proc.wait()
            rc = proc.returncode
        except Exception as exc:  # noqa: BLE001
            GLib.idle_add(self.log_line, "ERROR: %s\n" % exc)
            rc = 1
        GLib.idle_add(self._finished, rc)

    def _finished(self, rc):
        self.busy = False
        if rc == 0:
            self.append("-- done --\n")
        elif rc in (126, 127):
            self.append("-- cancelled or authorisation failed --\n")
        else:
            self.append("-- exit %d --\n" % rc)
        self.refresh()
        self.refresh_users()
        return False


def main():
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        raise SystemExit("No display detected. Run inside the desktop session.")
    win = ACM()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
