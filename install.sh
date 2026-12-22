#!/bin/bash
# Illumoria Manager installer (Phase 1+2+3+4). Idempotent. Debian/Ubuntu + Alma/RHEL.
set -eu
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALL_DIR="/opt/illumoria-manager"
CONF_DIR="/etc/illumoria-manager"

[[ $EUID -eq 0 ]] || { echo "Run as root (sudo -i first)."; exit 1; }

echo "Installing Illumoria Manager..."
# OS detection: apt (Debian/Ubuntu) or dnf (Alma/RHEL, Phase 4)
if [ -f /etc/redhat-release ] && command -v dnf >/dev/null 2>&1; then
  OS_FAMILY=rhel
  dnf install -y epel-release >/dev/null 2>&1 || true
  dnf install -y python3 iptables cronie openssh-server openssl curl vnstat >/dev/null
  systemctl enable --now crond >/dev/null 2>&1 || true
  # Alma8 python3 is 3.6: code avoids capture_output/text= (3.7+) features
  python3 -c 'import sys; print("python", sys.version.split()[0])'
elif command -v apt-get >/dev/null 2>&1; then
  OS_FAMILY=debian
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 iptables cron openssh-server openssl curl vnstat >/dev/null
else
  echo "Unsupported OS: need apt-get or dnf"; exit 1
fi
echo "OS family: $OS_FAMILY"

mkdir -p "$INSTALL_DIR" "$CONF_DIR"
chmod 700 "$CONF_DIR"
cp -r "$SRC_DIR/manager.py" "$SRC_DIR/app" "$SRC_DIR/servers" "$INSTALL_DIR/"
chmod +x "$INSTALL_DIR/manager.py"
chmod -R a+rX "$INSTALL_DIR"
ln -sf "$INSTALL_DIR/manager.py" /usr/local/bin/menu

# login shell for managed accounts
cat > /usr/local/bin/illumoria-shell <<'EOF'
#!/bin/bash
exec python3 /opt/illumoria-manager/app/shell.py
EOF
chmod +x /usr/local/bin/illumoria-shell
grep -qx /usr/local/bin/illumoria-shell /etc/shells 2>/dev/null || echo /usr/local/bin/illumoria-shell >> /etc/shells

getent group illumoria-users >/dev/null || groupadd illumoria-users

# sshd drop-in for managed group (backup main config first)
mkdir -p /etc/ssh/sshd_config.d
[ -f /etc/ssh/sshd_config.illumoria-backup ] || cp /etc/ssh/sshd_config /etc/ssh/sshd_config.illumoria-backup
cat > /etc/ssh/sshd_config.d/illumoria-manager.conf <<'EOF'
Match Group illumoria-users
    PasswordAuthentication yes
    AllowTcpForwarding yes
    PermitTunnel yes
    X11Forwarding no
    AllowAgentForwarding no
EOF
# alternate SSH ports (carrier often blocks 22) + fast banner
cat > /etc/ssh/sshd_config.d/illumoria-ports.conf <<'EOF'
Port 22
Port 2222
Port 443
UseDNS no
GSSAPIAuthentication no
EOF
# Ubuntu socket-activated sshd: override ListenStream to match
if systemctl list-unit-files ssh.socket >/dev/null 2>&1; then
  mkdir -p /etc/systemd/system/ssh.socket.d
  cat > /etc/systemd/system/ssh.socket.d/illumoria-ports.conf <<'EOF'
[Socket]
ListenStream=
ListenStream=0.0.0.0:22
ListenStream=[::]:22
ListenStream=0.0.0.0:2222
ListenStream=0.0.0.0:443
EOF
  systemctl daemon-reload
  systemctl restart ssh.socket 2>/dev/null || true
fi
# ensure drop-ins are included
grep -qE '^Include /etc/ssh/sshd_config.d/\*.conf' /etc/ssh/sshd_config || \
  sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
sshd -t
if [ "$OS_FAMILY" = rhel ]; then
  # RHEL sshd_config may not Include drop-ins by default on old configs
  grep -qE '^Include /etc/ssh/sshd_config.d/\*.conf' /etc/ssh/sshd_config || \
    sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
  sshd -t && systemctl restart sshd
else
  systemctl restart ssh 2>/dev/null || systemctl restart sshd
fi

# cron checker every 5 minutes + at reboot (quota rules, expiry, conn limit)
cat > /etc/cron.d/illumoria-manager <<'EOF'
*/5 * * * * root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1
@reboot root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1
EOF
chmod 644 /etc/cron.d/illumoria-manager
systemctl enable --now cron >/dev/null 2>&1 || systemctl enable --now crond >/dev/null 2>&1 || true

# Phase 3: vnstat traffic monitor + anti-torrent restore unit (rules only
# applied at boot when enabled in config.json)
systemctl enable --now vnstat >/dev/null 2>&1 || true
cat > /etc/systemd/system/illumoria-anti-torrent.service <<'EOF'
[Unit]
Description=Illumoria anti-torrent rules
After=network-pre.target
Before=network.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/menu anti-torrent apply-if-enabled
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable illumoria-anti-torrent >/dev/null 2>&1 || true

/usr/local/bin/menu --cron-check || true
echo "✅ Illumoria Manager installed. Run: menu"
