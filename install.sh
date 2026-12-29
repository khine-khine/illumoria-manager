#!/bin/bash
# Illumoria Manager portable installer — any VPS:
# Ubuntu/Debian (apt) and AlmaLinux/Rocky/RHEL (dnf + EPEL).
# Idempotent: keeps DB/users/protocols/config on re-run.
#
# Usage:
#   bash install.sh [--domain example.com] [--dry-run]
# Env: ILLUMORIA_DOMAIN, ILLUMORIA_DISK_MIN_MB (default 500),
#      ILLUMORIA_OS_RELEASE (test override for OS detection),
#      ILLUMORIA_LISTENERS_FILE (test override: file with `ss -tlnp` output)
set -eu
# ------------------------------------------------------------ one-click bootstrap
# Works as: bash <(curl -Ls https://raw.githubusercontent.com/khine-khine/illumoria-manager/main/install.sh)
# When run outside a repo checkout, download the repo tarball first.
_BOOT_SRC="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
if [ ! -f "$_BOOT_SRC/manager.py" ] || [ ! -d "$_BOOT_SRC/app" ]; then
  echo "Downloading Illumoria Manager..."
  _TMP="$(mktemp -d)"
  curl -Ls https://codeload.github.com/khine-khine/illumoria-manager/tar.gz/refs/heads/main -o "$_TMP/repo.tar.gz" || {
    echo "❌ FAILED: download failed (network?)."; exit 1; }
  tar -xzf "$_TMP/repo.tar.gz" -C "$_TMP" || { echo "❌ FAILED: extract failed."; exit 1; }
  exec bash "$_TMP/illumoria-manager-main/install.sh" "$@"
fi

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALL_DIR="/opt/illumoria-manager"
CONF_DIR="/etc/illumoria-manager"
DRY_RUN=0
DOMAIN_ARG="${ILLUMORIA_DOMAIN:-}"
DISK_MIN_MB="${ILLUMORIA_DISK_MIN_MB:-500}"
OS_RELEASE_FILE="${ILLUMORIA_OS_RELEASE:-/etc/os-release}"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --domain) DOMAIN_ARG="${2:-}"; shift 2 ;;
    --domain=*) DOMAIN_ARG="${1#--domain=}"; shift ;;
    -h|--help)
      echo "Usage: bash install.sh [--domain example.com] [--dry-run]"
      echo "Domain is optional: without it the server IP is used."
      exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 2 ;;
  esac
done

# ------------------------------------------------------------ OS detection
detect_os() {
  # Echoes: debian | rhel | unsupported:<id>
  local id="" id_like="" line
  if [ -f "$OS_RELEASE_FILE" ]; then
    while IFS= read -r line; do
      case "$line" in
        ID=*) id="${line#ID=}"; id="${id%\"}"; id="${id#\"}" ;;
        ID_LIKE=*) id_like="${line#ID_LIKE=}"; id_like="${id_like%\"}"; id_like="${id_like#\"}" ;;
      esac
    done < "$OS_RELEASE_FILE"
  fi
  case " $id $id_like " in
    *" debian "*|*" ubuntu "*) echo debian ;;
    *" rhel "*|*" almalinux "*|*" rocky "*|*" centos "*|*" fedora "*) echo rhel ;;
    *)
      # Package-manager fallback only for the real /etc/os-release,
      # never when a test override file was given.
      if [ -n "${ILLUMORIA_OS_RELEASE:-}" ]; then echo "unsupported:${id:-unknown}"
      elif command -v apt-get >/dev/null 2>&1; then echo debian
      elif command -v dnf >/dev/null 2>&1; then echo rhel
      else echo "unsupported:${id:-unknown}"; fi ;;
  esac
}

OS_FAMILY="$(detect_os)"
case "$OS_FAMILY" in
  debian) PKGS="python3 iptables cron openssh-server openssl curl ca-certificates git iproute2 procps vnstat" ;;
  rhel)   PKGS="python3 iptables cronie openssh-server openssl curl ca-certificates git iproute procps-ng vnstat" ;;
  *)
    echo "❌ FAILED: unsupported OS ($OS_FAMILY). Supported: Ubuntu/Debian, AlmaLinux/Rocky/RHEL."
    exit 1 ;;
esac

disk_free_mb() { df -Pm / 2>/dev/null | awk 'NR==2{print $4}'; }
# ------------------------------------------------------------ port helpers
# Listening sockets, one `ss -tlnp` line each. Test override file wins.
listeners() {
  if [ -n "${ILLUMORIA_LISTENERS_FILE:-}" ] && [ -f "$ILLUMORIA_LISTENERS_FILE" ]; then
    cat "$ILLUMORIA_LISTENERS_FILE"
  elif command -v ss >/dev/null 2>&1; then
    ss -tlnp 2>/dev/null || true
  fi
}
# Process name holding TCP port $1, empty if free/unknown.
port_holder() {
  listeners | awk -v p=":$1" '
    {
      for (i = 1; i <= NF; i++) {
        if ($i ~ (p "$")) {
          if (match($0, /users:\(\("[^"]+"/)) {
            name = substr($0, RSTART + 9, RLENGTH - 10)
            print name; exit
          }
          print "unknown"; exit
        }
      }
    }'
}
port_listening() { [ -n "$(port_holder "$1")" ]; }
# Extra SSH ports (2222/443) that sshd may bind: free, or already sshd.
# Occupied-by-other ports are skipped with a warning naming the holder,
# so a busy 443 (e.g. an existing HTTPS service) never breaks install.
SSH_EXTRA_PORTS=""
SKIPPED_PORTS=""
select_ssh_ports() {
  SSH_EXTRA_PORTS=""; SKIPPED_PORTS=""
  local p holder
  for p in 2222 443; do
    holder="$(port_holder "$p")"
    case "$holder" in
      ""|sshd|systemd)
        SSH_EXTRA_PORTS="${SSH_EXTRA_PORTS:+$SSH_EXTRA_PORTS }$p" ;;
      *)
        SKIPPED_PORTS="${SKIPPED_PORTS:+$SKIPPED_PORTS }$p"
        echo "⚠️ Port $p is already used by $holder — skipping it for SSH (22 and any free extra port still work)." ;;
    esac
  done
}

FREE_MB="$(disk_free_mb)"; FREE_MB="${FREE_MB:-0}"

if [ "$DRY_RUN" = 1 ]; then
  echo "DRY-RUN Illumoria Manager install plan (nothing will be changed):"
  echo "  OS family      : $OS_FAMILY (from $OS_RELEASE_FILE)"
  echo "  Package manager: $([ "$OS_FAMILY" = debian ] && echo apt-get || echo 'dnf + EPEL')"
  echo "  Packages       : $PKGS"
  echo "  Install dir    : $INSTALL_DIR (menu -> /usr/local/bin/menu)"
  echo "  Config dir     : $CONF_DIR (kept on reinstall)"
  echo "  Domain         : ${DOMAIN_ARG:-<optional: server IP will be used>}"
  echo "  Disk free      : ${FREE_MB}MB (minimum ${DISK_MIN_MB}MB)"
  select_ssh_ports >/dev/null
  echo "  SSH ports      : 22${SSH_EXTRA_PORTS:+ $SSH_EXTRA_PORTS} (2222/443 only if free or already sshd; drop-in config, backup taken)"
  echo "  Auto Execution : Disabled by default (enable in menu [23])"
  if [ "$FREE_MB" -lt "$DISK_MIN_MB" ]; then
    echo "  ⚠️ Disk below minimum — real install would abort."
  fi
  echo "DRY-RUN OK"
  exit 0
fi

[[ $EUID -eq 0 ]] || { echo "❌ FAILED: run as root (sudo -i first)."; exit 1; }

echo "Installing Illumoria Manager (OS family: $OS_FAMILY)..."
if [ "$FREE_MB" -lt "$DISK_MIN_MB" ]; then
  echo "❌ FAILED: disk free ${FREE_MB}MB is below the ${DISK_MIN_MB}MB minimum — aborted, nothing changed."
  echo "   Free space first (apt-get clean / dnf clean all), or override ILLUMORIA_DISK_MIN_MB."
  exit 1
fi
echo "Disk free: ${FREE_MB}MB (minimum ${DISK_MIN_MB}MB)"

# ------------------------------------------------------------ dependencies
if [ "$OS_FAMILY" = rhel ]; then
  dnf install -y epel-release >/dev/null 2>&1 || true
  # shellcheck disable=SC2086
  dnf install -y $PKGS >/dev/null
  dnf clean all >/dev/null 2>&1 || true
  systemctl enable --now crond >/dev/null 2>&1 || true
else
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  # shellcheck disable=SC2086
  apt-get install -y -qq $PKGS >/dev/null
  apt-get clean >/dev/null 2>&1 || true
fi
# Decide extra SSH ports now that iproute2 (ss) is installed.
select_ssh_ports
echo "SSH ports: 22${SSH_EXTRA_PORTS:+ $SSH_EXTRA_PORTS}${SKIPPED_PORTS:+ (skipped busy: $SKIPPED_PORTS)}"
python3 -c 'import sys; assert sys.version_info >= (3,6), sys.version; print("python", sys.version.split()[0])'

# ------------------------------------------------------------ files
mkdir -p "$INSTALL_DIR" "$CONF_DIR"
chmod 700 "$CONF_DIR"
if [ "$SRC_DIR" != "$INSTALL_DIR" ]; then
  cp -r "$SRC_DIR/manager.py" "$SRC_DIR/app" "$SRC_DIR/servers" "$INSTALL_DIR/"
fi
chmod +x "$INSTALL_DIR/manager.py"
chmod -R a+rX "$INSTALL_DIR"
find "$INSTALL_DIR" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
ln -sf "$INSTALL_DIR/manager.py" /usr/local/bin/menu

cat > /usr/local/bin/illumoria-shell <<'EOF'
#!/bin/bash
exec python3 /opt/illumoria-manager/app/shell.py
EOF
chmod +x /usr/local/bin/illumoria-shell
grep -qx /usr/local/bin/illumoria-shell /etc/shells 2>/dev/null || echo /usr/local/bin/illumoria-shell >> /etc/shells

getent group illumoria-users >/dev/null || groupadd illumoria-users

# ------------------------------------------------------------ domain (optional)
# Keep an existing configured domain; else use --domain/env; else the
# server public IP (protocols then use self-signed certs until a real
# domain + menu [16] CloudFlare setup / letsencrypt is done).
python3 - "$CONF_DIR/config.json" "$DOMAIN_ARG" <<'PYEOF'
import json, os, subprocess, sys
path, domain = sys.argv[1], sys.argv[2].strip().lower()
cfg = {}
try:
    cfg = json.load(open(path))
except Exception:
    pass
if domain:
    cfg["domain"] = domain
elif not cfg.get("domain"):
    ip = ""
    try:
        ip = subprocess.run(["curl", "-s", "--max-time", "8",
                             "https://api.ipify.org"],
                            stdout=subprocess.PIPE,
                            universal_newlines=True).stdout.strip()
    except Exception:
        pass
    if not ip:
        try:
            ip = subprocess.run(["hostname", "-I"], stdout=subprocess.PIPE,
                                universal_newlines=True).stdout.split()[0]
        except Exception:
            ip = ""
    if ip:
        cfg["domain"] = ip
        print("Domain: none given, using server IP %s "
              "(set a real domain later: menu [16] or menu domain set X)" % ip)
    else:
        print("Domain: none given and IP detection failed; "
              "set one later with: menu domain set YOUR.DOMAIN")
else:
    print("Domain: keeping existing %s" % cfg["domain"])
if cfg.get("domain") and domain:
    print("Domain: %s" % cfg["domain"])
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(cfg, f, indent=2)
os.chmod(tmp, 0o600)
os.replace(tmp, path)
PYEOF

# ------------------------------------------------------------ sshd
mkdir -p /etc/ssh/sshd_config.d
[ -f /etc/ssh/sshd_config.illumoria-backup ] || cp /etc/ssh/sshd_config /etc/ssh/sshd_config.illumoria-backup
grep -qE '^Include /etc/ssh/sshd_config.d/\*.conf' /etc/ssh/sshd_config || \
  sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
cat > /etc/ssh/sshd_config.d/illumoria-manager.conf <<'EOF'
Match Group illumoria-users
    PasswordAuthentication yes
    AllowTcpForwarding yes
    PermitTunnel yes
    X11Forwarding no
    AllowAgentForwarding no
EOF
{
  echo "Port 22"
  for p in $SSH_EXTRA_PORTS; do echo "Port $p"; done
  echo "UseDNS no"
  echo "GSSAPIAuthentication no"
} > /etc/ssh/sshd_config.d/illumoria-ports.conf
# Ubuntu socket-activated sshd: override ListenStream to match chosen ports
if systemctl list-unit-files ssh.socket >/dev/null 2>&1 && \
   systemctl is-enabled ssh.socket >/dev/null 2>&1; then
  mkdir -p /etc/systemd/system/ssh.socket.d
  {
    echo "[Socket]"
    echo "ListenStream="
    echo "ListenStream=0.0.0.0:22"
    echo "ListenStream=[::]:22"
    for p in $SSH_EXTRA_PORTS; do echo "ListenStream=0.0.0.0:$p"; done
  } > /etc/systemd/system/ssh.socket.d/illumoria-ports.conf
  systemctl daemon-reload || true
fi
# SELinux (Alma/Rocky): allow sshd on 2222/443, best effort
if command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" = "Enforcing" ]; then
  if command -v semanage >/dev/null 2>&1; then
    for p in $SSH_EXTRA_PORTS; do
      semanage port -a -t ssh_port_t -p tcp "$p" 2>/dev/null || \
        semanage port -m -t ssh_port_t -p tcp "$p" 2>/dev/null || true
    done
  elif [ -n "$SSH_EXTRA_PORTS" ]; then
    echo "⚠️ SELinux enforcing but semanage missing: sshd may not bind $SSH_EXTRA_PORTS."
    echo "   Fix: dnf install -y policycoreutils-python-utils, then semanage port -a -t ssh_port_t -p tcp <port>"
  fi
fi
# firewalld: open SSH ports if it is running, best effort
if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
  for p in 22 $SSH_EXTRA_PORTS; do
    firewall-cmd --permanent --add-port=${p}/tcp >/dev/null 2>&1 || true
  done
  firewall-cmd --reload >/dev/null 2>&1 || true
  echo "firewalld: opened 22${SSH_EXTRA_PORTS:+ $SSH_EXTRA_PORTS} tcp"
fi
mkdir -p /run/sshd
if ! sshd -t; then
  echo "⚠️ sshd -t reported a config problem (see above) — continuing install;"
  echo "   check /etc/ssh/sshd_config and sshd_config.d/*.conf, then restart SSH manually."
fi
# Restart SSH without ever aborting the install: Ubuntu uses ssh.socket
# (+ ssh.service, often masked under socket activation) and has no
# sshd.service unit; RHEL uses sshd.service. Only touch units that exist.
unit_exists() { systemctl cat "$1" >/dev/null 2>&1; }
restart_ssh() {
  local tried=""
  if unit_exists ssh.socket && systemctl is-enabled ssh.socket >/dev/null 2>&1; then
    tried="$tried ssh.socket"
    systemctl restart ssh.socket 2>/dev/null || \
      echo "⚠️ ssh.socket restart failed — continuing (existing SSH sessions unaffected)."
  fi
  local unit
  for unit in ssh.service sshd.service; do
    if unit_exists "$unit" && systemctl is-active "$unit" >/dev/null 2>&1; then
      tried="$tried $unit"
      systemctl restart "$unit" 2>/dev/null || \
        echo "⚠️ $unit restart failed — continuing (check: systemctl status $unit)."
    fi
  done
  if [ -z "$tried" ]; then
    # Nothing active (fresh box?): start whichever unit exists.
    for unit in ssh.socket ssh.service sshd.service; do
      if unit_exists "$unit"; then
        tried="$tried $unit"
        systemctl start "$unit" 2>/dev/null || \
          echo "⚠️ Could not start $unit — continuing (check: systemctl status $unit)."
        break
      fi
    done
  fi
  sleep 1
  if port_listening 22; then
    echo "✅ SSH listening on 22/tcp (restarted:${tried:- none needed})"
  else
    echo "⚠️ SSH not listening on 22/tcp after restart attempt (${tried:-no unit found}) —"
    echo "   install continues; fix with: systemctl status ssh.socket ssh sshd"
  fi
  return 0
}
restart_ssh || true

# ------------------------------------------------------------ cron + units
# Auto Execution defaults to Disabled on fresh install (reference parity);
# an existing checker cron (user enabled it) is preserved on update.
if [ -f /etc/cron.d/illumoria-manager ] && \
   grep -q -- '--cron-check' /etc/cron.d/illumoria-manager; then
  cat > /etc/cron.d/illumoria-manager <<'EOF'
* * * * * root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1
@reboot root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1
17 3 * * * root /usr/local/bin/menu license-verify >> /var/log/illumoria-manager.log 2>&1
EOF
else
  cat > /etc/cron.d/illumoria-manager <<'EOF'
17 3 * * * root /usr/local/bin/menu license-verify >> /var/log/illumoria-manager.log 2>&1
EOF
fi
chmod 644 /etc/cron.d/illumoria-manager
systemctl enable --now cron >/dev/null 2>&1 || systemctl enable --now crond >/dev/null 2>&1 || true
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

# ------------------------------------------------------------ license
# Existing valid license is kept. New install prompts for a key
# (or ILLUMORIA_LICENSE_KEY env). Menu stays blocked until activated;
# SSH/users/protocols are never stopped by license state.
if /usr/local/bin/menu license-status 2>/dev/null | grep -q "state: valid"; then
  echo "✅ License: existing valid license kept"
elif [ -n "${ILLUMORIA_LICENSE_KEY:-}" ]; then
  /usr/local/bin/menu license-activate "$ILLUMORIA_LICENSE_KEY" || \
    echo "⚠️ License activation failed — run: menu license-activate YOUR-KEY"
elif [ -t 0 ]; then
  printf "🔑 License key ထည့်ပါ (ILLU-XXXX-XXXX-XXXX-XXXX): "
  read -r _LIC_KEY || _LIC_KEY=""
  if [ -n "$_LIC_KEY" ]; then
    /usr/local/bin/menu license-activate "$_LIC_KEY" || \
      echo "⚠️ License activation failed — run: menu license-activate YOUR-KEY"
  else
    echo "⚠️ No license key entered — menu will ask on first run."
  fi
else
  echo "⚠️ No license key (non-interactive) — run: menu license-activate YOUR-KEY"
fi

# ------------------------------------------------------------ honest verify
FAIL=0
VERSION_OUT="$(/usr/local/bin/menu --version 2>/dev/null || true)"
if [ -n "$VERSION_OUT" ]; then
  echo "✅ Verified: $VERSION_OUT"
else
  echo "❌ FAILED: menu --version did not run"; FAIL=1
fi
sleep 1
for p in 22 $SSH_EXTRA_PORTS; do
  if ss -tln 2>/dev/null | grep -qE ":$p "; then
    echo "✅ Verified: sshd listening on $p/tcp"
  elif [ "$p" = 22 ]; then
    echo "❌ FAILED: sshd NOT listening on 22/tcp"; FAIL=1
  else
    echo "⚠️ sshd not listening on $p/tcp (port conflict or SELinux?) — extra port only, install still OK"
  fi
done
if [ "$FAIL" = 1 ]; then
  echo "❌ FAILED: Illumoria Manager install did not verify. Check: systemctl status ssh sshd; journalctl -u ssh -u sshd -n 30"
  exit 1
fi
echo "✅ SUCCESS: Illumoria Manager installed and verified. Run: menu"
