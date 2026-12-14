#!/bin/bash
# ---------------------------------------------------------------------------
#  install.sh — install the Admin Control Manager
#
#  Run from the folder containing these files:
#      sudo bash install.sh
# ---------------------------------------------------------------------------

set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="/usr/local/lib/acm"
APPS="/usr/share/applications"
DESKTOP="$APPS/admin-control-manager.desktop"

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this with sudo:  sudo bash install.sh"
    exit 1
fi

echo "== checking dependencies"
if ! python3 -c "import gi; gi.require_version('Gtk','3.0')" 2>/dev/null; then
    echo "   installing python3-gi and GTK bindings..."
    apt-get update -qq
    apt-get install -y python3-gi gir1.2-gtk-3.0
else
    echo "   python3-gi + GTK3 present"
fi

echo "== installing files to $DEST"
mkdir -p "$DEST"
# atomic replace so a running self-update cannot corrupt the live script
install -o root -g root -m 0755 "$SRC_DIR/acm-helper"               "$DEST/.acm-helper.new"
mv -f "$DEST/.acm-helper.new" "$DEST/acm-helper"
install -o root -g root -m 0755 "$SRC_DIR/admin-control-manager.py" "$DEST/.admin-control-manager.py.new"
mv -f "$DEST/.admin-control-manager.py.new" "$DEST/admin-control-manager.py"
install -o root -g root -m 0644 "$SRC_DIR/VERSION" "$DEST/VERSION"
install -o root -g root -m 0644 "$SRC_DIR/release-pub.pem" "$DEST/release-pub.pem"

echo "== creating state directory"
install -d -o root -g root -m 0755 /etc/acm
for f in ext-allow.txt ext-force.txt sw-allow.txt; do
    [ -e "/etc/acm/$f" ] || install -o root -g root -m 0644 /dev/null "/etc/acm/$f"
done
[ -e /etc/acm/update-url ] || install -o root -g root -m 0644 /dev/null /etc/acm/update-url
[ -s /etc/acm/update-url ] || printf '%s\n' "https://abdul-alim.github.io/admin-control-manager" > /etc/acm/update-url
chmod 0644 /etc/acm/update-url

# pkexec refuses helpers that anyone but root can write; verify
if [ "$(stat -c '%U' "$DEST/acm-helper")" != "root" ]; then
    echo "ERROR: $DEST/acm-helper must be owned by root"
    exit 1
fi

echo "== installing graphical password prompt"
install -o root -g root -m 0755 "$SRC_DIR/acm-askpass" "$DEST/.acm-askpass.new"
mv -f "$DEST/.acm-askpass.new" "$DEST/acm-askpass"

echo "== configuring sudo credential caching"
# sudo variants differ: classic sudo knows timestamp_type / !tty_tickets,
# while sudo-rs (newer Ubuntu) accepts only a subset. Try each form, keep the
# first one that validates, and carry on without it if none do.
rm -f /etc/sudoers.d/acm-helper
rm -f /etc/sudoers.d/acm-cache
CACHE_OK=0
try_sudoers() {
    printf '%s\n' "$1" > /etc/sudoers.d/acm-cache
    chmod 0440 /etc/sudoers.d/acm-cache
    visudo -cf /etc/sudoers.d/acm-cache >/tmp/acm-visudo.log 2>&1
}

if try_sudoers 'Defaults:%sudo timestamp_type=global, timestamp_timeout=15'; then
    echo "   ok: global timestamps, 15 minutes"
    CACHE_OK=1
elif try_sudoers 'Defaults:%sudo !tty_tickets
Defaults:%sudo timestamp_timeout=15'; then
    echo "   ok: shared timestamps (no tty tickets), 15 minutes"
    CACHE_OK=1
elif try_sudoers 'Defaults:%sudo timestamp_timeout=15'; then
    echo "   ok: 15 minute timeout (this sudo shares timestamps by default)"
    CACHE_OK=1
fi

if [ "$CACHE_OK" -ne 1 ]; then
    rm -f /etc/sudoers.d/acm-cache
    echo "   NOTE: this sudo accepts no caching options — leaving it alone."
    echo "     $(head -2 /tmp/acm-visudo.log | tail -1)"
    echo "     The tool still works; it will ask for the password on each action."
fi
rm -f /tmp/acm-visudo.log

echo "== installing staged-rename helper"
cat > "$DEST/acm-rename-run" <<'RUN'
#!/bin/bash
# Applies a staged account rename before the login screen, then removes itself.
# Written by the Admin Control Manager. Safe to delete.
set -u
STATE="/etc/acm/pending-rename"
[ -f "$STATE" ] || exit 0
read -r OLD NEW < "$STATE" || exit 0
[ -n "${OLD:-}" ] && [ -n "${NEW:-}" ] || exit 0
/usr/local/lib/acm/acm-helper user-rename "$OLD" "$NEW" || exit 1
rm -f "$STATE"
systemctl disable acm-rename.service >/dev/null 2>&1 || true
RUN
chmod 0755 "$DEST/acm-rename-run"
chown root:root "$DEST/acm-rename-run"

cat > /etc/systemd/system/acm-rename.service <<'UNIT'
[Unit]
Description=Apply staged account rename (Admin Control Manager)
After=local-fs.target
Before=display-manager.service
ConditionPathExists=/etc/acm/pending-rename

[Service]
Type=oneshot
ExecStart=/usr/local/lib/acm/acm-rename-run

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload

echo "== installing desktop entry"
cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=Admin Control Manager
Comment=Lock down this desktop for browser-only use
Exec=python3 $DEST/admin-control-manager.py
Icon=preferences-system-privacy
Terminal=false
Categories=System;Security;
Keywords=lockdown;sudo;policy;chrome;usb;
DESK
chmod 0644 "$DESKTOP"
update-desktop-database "$APPS" >/dev/null 2>&1 || true

echo
echo "Installed."
echo "  Launch:  apps menu  ->  'Admin Control Manager'"
echo "  Or run:  python3 $DEST/admin-control-manager.py"
echo
echo "The tool runs as you. One password prompt at launch covers the next"
echo "15 minutes of actions; 'Lock admin' in the tool ends that early."
echo
echo "First run, in this order (Accounts tab):"
echo "  1. + New account      -> create the staff account (Standard, no sudo)"
echo "  2. sysadmin row       -> untick 'Show on login'"
echo "  3. Verify separation  -> must report exactly one admin"
echo "  4. staff row, ...     -> noexec on ~/Downloads"
echo "  Then: Overview -> Apply all hardening"
echo "        Network  -> paste the Gateway DoT hostname -> Apply"
echo "        Overview -> Write report  (/var/log/acm-report.txt)"
echo
echo "Run it from the SYSADMIN session, never from a staff account."
echo "Never browse the web in the sysadmin account."
