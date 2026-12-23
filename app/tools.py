"""Phase 3 system tools: traffic, anti-torrent, auto backup/reboot,
themes/config, speedtest, online users, system info/services/logs."""
import json, os, re, socket, subprocess, time, urllib.request
from . import backup, checker, db, quota, system, users

BASE = "/etc/illumoria-manager"
CONFIG_PATH = os.path.join(BASE, "config.json")
DEFAULTS = {
    "theme": "purple",
    "domain": "",
    "anti_torrent": False,
    "auto_backup": {"enabled": False, "time": "03:00", "keep": 7},
    "auto_reboot": {"enabled": False, "time": "04:00"},
    "ui_mode": "single",
    "banner_style": "classic",
    "banner_text": "",
    # Nginx dynamic /<port>/ forward allowlist (reference manager allows any
    # port; we restrict to our own protocol ports by default).
    "nginx_forward_ports": [22, 80, 443, 444, 2222, 8080, 8443, 8445],
}
THEMES = {
    "purple": {"banner": "35", "title": "36", "menu": "32", "accent": "33",
               "line": "34", "error": "31", "dim": "2"},
    "ocean": {"banner": "36", "title": "34", "menu": "36", "accent": "32",
              "line": "36", "error": "31", "dim": "2"},
    "sunset": {"banner": "33", "title": "31", "menu": "33", "accent": "35",
               "line": "31", "error": "31", "dim": "2"},
    "forest": {"banner": "32", "title": "33", "menu": "32", "accent": "36",
               "line": "32", "error": "31", "dim": "2"},
    "mono": {"banner": "37", "title": "37", "menu": "37", "accent": "37",
             "line": "37", "error": "31", "dim": "2"},
}

def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        saved = json.load(open(CONFIG_PATH))
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg

def save_config(cfg):
    os.makedirs(BASE, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_PATH)
    return cfg

def set_config(key, value):
    cfg = load_config()
    cfg[key] = value
    return save_config(cfg)

def run(cmd, check=False, timeout=60):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                          check=check, timeout=timeout)

# ---------------------------------------------------------------- traffic
def default_iface():
    out = run(["ip", "route", "show", "default"]).stdout.split()
    return out[out.index("dev") + 1] if "dev" in out else "eth0"

def ensure_vnstat():
    if run(["which", "vnstat"]).returncode == 0:
        run(["systemctl", "enable", "--now", "vnstat"])
        return "vnstat already installed, service enabled"
    if os.path.exists("/etc/redhat-release"):
        subprocess.run(["dnf", "install", "-y", "epel-release"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        r = subprocess.run(["dnf", "install", "-y", "vnstat"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    else:
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        subprocess.run(["apt-get", "update", "-qq"], env=env)
        r = subprocess.run(["apt-get", "install", "-y", "-qq", "vnstat"],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        subprocess.run(["apt-get", "clean"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError("vnstat install failed: " + (r.stderr or "")[-300:])
    run(["systemctl", "enable", "--now", "vnstat"])
    iface = default_iface()
    run(["vnstat", "--add", "-i", iface])
    run(["systemctl", "restart", "vnstat"])
    return "vnstat installed, monitoring %s" % iface

def traffic_report():
    lines = []
    iface = default_iface()
    lines.append("Interface: %s" % iface)
    r = run(["vnstat", "--json", "-i", iface], timeout=15)
    if r.returncode != 0 or not r.stdout.strip():
        lines.append("vnstat: no data yet (install/enable it, wait a few minutes)")
    else:
        try:
            data = json.loads(r.stdout)
            ifaces = data.get("interfaces") or []
            traffic = (ifaces[0].get("traffic") or {}) if ifaces else {}
            def fmt(label, entry):
                if not entry:
                    return "%-8s no data" % label
                return "%-8s RX %s | TX %s | Total %s" % (
                    label, system.fmt_bytes(entry.get("rx", 0)),
                    system.fmt_bytes(entry.get("tx", 0)),
                    system.fmt_bytes(entry.get("rx", 0) + entry.get("tx", 0)))
            days = traffic.get("day") or []
            months = traffic.get("month") or []
            lines.append(fmt("Today", days[-1] if days else None))
            lines.append(fmt("Month", months[-1] if months else None))
            total = traffic.get("total") or {}
            lines.append(fmt("Total", total))
        except ValueError:
            lines.append("vnstat: unparseable output")
    # reference Traffic Monitor (Lite): since-boot totals + vnstat logs
    try:
        rx, tx = _proc_net_dev(iface)
        lines.append("Since boot RX %s | TX %s | Total %s" % (
            system.fmt_bytes(rx), system.fmt_bytes(tx),
            system.fmt_bytes(rx + tx)))
    except Exception:
        pass
    for label, args in (("vnstat daily", ["vnstat", "-d", "-i", iface]),
                        ("vnstat monthly", ["vnstat", "-m", "-i", iface])):
        r = run(args, timeout=15)
        if r.returncode == 0 and r.stdout.strip():
            lines.append("")
            lines.append(label + ":")
            lines.extend("  " + l for l in r.stdout.strip().splitlines()[-8:])
    lines.append("")
    lines.append("Top users by usage (manager DB):")
    rows = sorted(db.list_users(), key=lambda u: -u["used_bytes"])[:10]
    if not rows:
        lines.append("  (no managed accounts)")
    for i, u in enumerate(rows, 1):
        quota_s = "Unlimited" if not u["quota_gb"] else "%.1f GB" % u["quota_gb"]
        lines.append("  %d. %-18s %s / %s" % (
            i, u["username"], system.fmt_bytes(u["used_bytes"]), quota_s))
    return "\n".join(lines)

def _proc_net_dev(iface):
    for line in open("/proc/net/dev"):
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        if name.strip() == iface:
            f = rest.split()
            return int(f[0]), int(f[8])  # rx bytes, tx bytes
    return 0, 0

def live_bandwidth(samples=3, interval=1.0):
    iface = default_iface()
    lines = ["Live bandwidth on %s (%d samples):" % (iface, samples)]
    prev_rx, prev_tx = _proc_net_dev(iface)
    for _ in range(samples):
        time.sleep(interval)
        rx, tx = _proc_net_dev(iface)
        lines.append("  RX %8.2f KB/s | TX %8.2f KB/s" % (
            (rx - prev_rx) / interval / 1024.0,
            (tx - prev_tx) / interval / 1024.0))
        prev_rx, prev_tx = rx, tx
    return "\n".join(lines)

# ------------------------------------------------------------ anti-torrent
TORRENT_CHAIN = "ILLUMORIA-TORRENT"
TORRENT_PORTS = "6881:6889,6969,1337,2710,51413,8999"
TORRENT_STRINGS = ["BitTorrent protocol", "announce.php?passkey=",
                   "peer_id=", "info_hash"]

def _ipt(*args):
    return run(["iptables"] + list(args))

def anti_torrent_active():
    return _ipt("-C", "OUTPUT", "-j", TORRENT_CHAIN).returncode == 0

def _anti_torrent_apply():
    _ipt("-N", TORRENT_CHAIN)
    _ipt("-F", TORRENT_CHAIN)
    for proto in ("tcp", "udp"):
        _ipt("-A", TORRENT_CHAIN, "-p", proto, "-m", "multiport",
             "--dports", TORRENT_PORTS, "-j", "DROP")
        _ipt("-A", TORRENT_CHAIN, "-p", proto, "-m", "multiport",
             "--sports", TORRENT_PORTS, "-j", "DROP")
    string_ok = True
    for s in TORRENT_STRINGS:
        r = _ipt("-A", TORRENT_CHAIN, "-p", "tcp", "-m", "string",
                 "--string", s, "--algo", "bm", "-j", "DROP")
        if r.returncode != 0:
            string_ok = False
    _ipt("-A", TORRENT_CHAIN, "-j", "RETURN")
    for parent in ("OUTPUT", "FORWARD"):
        if _ipt("-C", parent, "-j", TORRENT_CHAIN).returncode != 0:
            _ipt("-I", parent, "1", "-j", TORRENT_CHAIN)
    # Persist: restore unit reapplies from config at boot.
    with open("/etc/systemd/system/illumoria-anti-torrent.service", "w") as f:
        f.write("""[Unit]
Description=Illumoria anti-torrent rules
After=network-pre.target
Before=network.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/menu anti-torrent apply-if-enabled
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
""")
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "illumoria-anti-torrent"])
    return string_ok

def _anti_torrent_remove():
    for parent in ("OUTPUT", "FORWARD"):
        while _ipt("-C", parent, "-j", TORRENT_CHAIN).returncode == 0:
            _ipt("-D", parent, "-j", TORRENT_CHAIN)
    _ipt("-F", TORRENT_CHAIN)
    _ipt("-X", TORRENT_CHAIN)
    run(["systemctl", "disable", "illumoria-anti-torrent"])

def anti_torrent_set(enabled):
    cfg = load_config()
    cfg["anti_torrent"] = bool(enabled)
    save_config(cfg)
    if enabled:
        string_ok = _anti_torrent_apply()
        return ("Anti-torrent ON: torrent ports %s dropped%s, persisted "
                "across reboot" % (TORRENT_PORTS,
                                   " + payload string match" if string_ok
                                   else " (string match unavailable)"))
    _anti_torrent_remove()
    return "Anti-torrent OFF: rules removed"

def anti_torrent_status():
    cfg = load_config()
    rules = _ipt("-S", TORRENT_CHAIN).stdout.strip().splitlines()
    return "Anti-torrent: config=%s active=%s rules=%d" % (
        "on" if cfg["anti_torrent"] else "off",
        anti_torrent_active(), max(len(rules) - 1, 0))

# ------------------------------------------------------------- auto backup
def _valid_time(t):
    return bool(re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t or ""))

def _write_cron(path, lines):
    if lines:
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        os.chmod(path, 0o644)
    elif os.path.exists(path):
        os.remove(path)

def auto_backup_set(enabled, when=None, keep=None):
    cfg = load_config()
    ab = cfg["auto_backup"]
    if when is not None:
        if not _valid_time(when):
            raise ValueError("time must be HH:MM (24h)")
        ab["time"] = when
    if keep is not None:
        ab["keep"] = max(1, int(keep))
    ab["enabled"] = bool(enabled)
    save_config(cfg)
    hh, mm = ab["time"].split(":")
    _write_cron("/etc/cron.d/illumoria-auto-backup",
                ["%s %s * * * root /usr/local/bin/menu auto-backup-run "
                 ">> /var/log/illumoria-manager.log 2>&1" % (mm, hh)]
                if enabled else [])
    return "Auto backup %s (daily %s, keep last %d)" % (
        "ON" if enabled else "OFF", ab["time"], ab["keep"])

def auto_backup_run():
    cfg = load_config()
    keep = max(1, int(cfg["auto_backup"].get("keep", 7)))
    path = backup.create_backup()
    items = backup.list_backups()
    pruned = []
    while len(items) > keep:
        old = items.pop(0)
        os.remove(old)
        pruned.append(os.path.basename(old))
    return "Backup created: %s (%s); pruned %d old: %s" % (
        path, system.fmt_bytes(os.path.getsize(path)),
        len(pruned), ", ".join(pruned) or "-")

def auto_backup_status():
    ab = load_config()["auto_backup"]
    return "Auto backup: %s daily %s keep %d; %d archive(s) present" % (
        "on" if ab["enabled"] else "off", ab["time"], ab["keep"],
        len(backup.list_backups()))

# ------------------------------------------------------------- auto reboot
def auto_reboot_set(enabled, when=None):
    cfg = load_config()
    ar = cfg["auto_reboot"]
    if when is not None:
        if not _valid_time(when):
            raise ValueError("time must be HH:MM (24h)")
        ar["time"] = when
    ar["enabled"] = bool(enabled)
    save_config(cfg)
    hh, mm = ar["time"].split(":")
    _write_cron("/etc/cron.d/illumoria-auto-reboot",
                ["%s %s * * * root /sbin/reboot" % (mm, hh)] if enabled else [])
    return "Auto reboot %s (daily %s server time)" % (
        "ON" if enabled else "OFF", ar["time"])

def auto_reboot_status():
    ar = load_config()["auto_reboot"]
    cron = ""
    try:
        cron = open("/etc/cron.d/illumoria-auto-reboot").read().strip()
    except OSError:
        pass
    return "Auto reboot: %s daily %s%s" % (
        "on" if ar["enabled"] else "off", ar["time"],
        ("; cron: " + cron) if cron else "; no cron entry")

# ---------------------------------------------------------------- speedtest
def speedtest():
    """Download/upload against Cloudflare speed endpoints (no extra pkg)."""
    def timed(url, data=None, timeout=30):
        req = urllib.request.Request(url, data=data,
                                     headers={"User-Agent": "illumoria-manager"})
        start = time.time()
        total = 0
        with urllib.request.urlopen(req, timeout=timeout) as r:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                total += len(chunk)
        return total, max(time.time() - start, 0.001)
    lines = ["Speed test (Cloudflare speed endpoints):"]
    try:
        start = time.time()
        req = urllib.request.Request(
            "https://speed.cloudflare.com/__down?bytes=1",
            headers={"User-Agent": "illumoria-manager"})
        urllib.request.urlopen(req, timeout=10).read()
        lines.append("  Ping (HTTPS): %.0f ms" % ((time.time() - start) * 1000))
    except Exception as e:
        lines.append("  Ping failed: %s" % e)
    try:
        n, secs = timed("https://speed.cloudflare.com/__down?bytes=10000000")
        lines.append("  Download: %.2f Mbps (%s in %.1fs)" % (
            n * 8 / secs / 1e6, system.fmt_bytes(n), secs))
    except Exception as e:
        lines.append("  Download failed: %s" % e)
    try:
        payload = os.urandom(5000000)
        _, secs = timed("https://speed.cloudflare.com/__up", data=payload)
        lines.append("  Upload:   %.2f Mbps (%s in %.1fs)" % (
            len(payload) * 8 / secs / 1e6, system.fmt_bytes(len(payload)), secs))
    except Exception as e:
        lines.append("  Upload failed: %s" % e)
    return "\n".join(lines)

# ------------------------------------------------------------- online users
def online_users():
    """[{username, ssh_pids, ovpn_sessions}] for managed users connected now."""
    managed = {u["username"] for u in db.list_users()}
    result = {}
    out = run(["ps", "-eo", "pid=,args="]).stdout
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        m = re.match(r"sshd: ([a-z0-9_-]+)(@|\s|$)", parts[1])
        if m and m.group(1) in managed and "[priv]" not in parts[1] \
                and "[net]" not in parts[1]:
            result.setdefault(m.group(1), {"username": m.group(1),
                                           "ssh_pids": [], "ovpn": 0})
            result[m.group(1)]["ssh_pids"].append(int(parts[0]))
    for proto, (logname, _port, _col) in checker.OVPN.items():
        clients = checker.parse_ovpn_status(
            os.path.join(checker.OVPN_DIR, logname))
        for name, sessions in clients.items():
            if name in managed and sessions:
                result.setdefault(name, {"username": name,
                                         "ssh_pids": [], "ovpn": 0})
                result[name]["ovpn"] += len(sessions)
    return sorted(result.values(), key=lambda r: r["username"])

def online_report():
    rows = online_users()
    if not rows:
        return "No managed users online."
    lines = ["Online managed users:"]
    for r in rows:
        lines.append("  %-18s SSH sessions: %d (pids %s) | OpenVPN: %d" % (
            r["username"], len(r["ssh_pids"]),
            ",".join(str(p) for p in r["ssh_pids"]) or "-", r["ovpn"]))
    return "\n".join(lines)

def kick_user(username):
    killed = 0
    for pid in users.active_sessions(username):
        if run(["kill", "-KILL", str(pid)]).returncode == 0:
            killed += 1
    u = db.get_user(username)
    if u:
        _used, sessions = checker.sync_openvpn(u)
        killed += checker.kill_ovpn_sessions(sessions, keep=0)
    return "Kicked %s: %d session(s) terminated" % (username, killed)

# ------------------------------------------------------- system info / misc
def sysinfo():
    lines = []
    lines.append("OS: %s" % system.os_name())
    lines.append("Hostname: %s" % socket.gethostname())
    lines.append("Uptime: %s" % system.uptime_str())
    lines.append("Load (1/5/15m): %.2f %.2f %.2f" % os.getloadavg())
    try:
        info = {}
        for line in open("/proc/meminfo"):
            k, _, v = line.partition(":")
            info[k] = int(v.split()[0]) * 1024
        lines.append("RAM: %s used / %s total (%s available)" % (
            system.fmt_bytes(info["MemTotal"] - info["MemAvailable"]),
            system.fmt_bytes(info["MemTotal"]),
            system.fmt_bytes(info["MemAvailable"])))
        if info.get("SwapTotal"):
            lines.append("Swap: %s used / %s total" % (
                system.fmt_bytes(info["SwapTotal"] - info["SwapFree"]),
                system.fmt_bytes(info["SwapTotal"])))
    except Exception:
        pass
    st = os.statvfs("/")
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    lines.append("Disk /: %s used / %s total (%s free, %.0f%% used)" % (
        system.fmt_bytes(total - free), system.fmt_bytes(total),
        system.fmt_bytes(free), (total - free) * 100.0 / total))
    lines.append("CPU cores: %s" % os.cpu_count())
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                lines.append("CPU: " + line.split(":", 1)[1].strip())
                break
    except OSError:
        pass
    lines.append("Domain: %s" % load_config()["domain"])
    lines.append("Theme: %s" % load_config()["theme"])
    return "\n".join(lines)

SERVICE_UNITS = [
    "ssh", "cron", "nginx", "x-ui", "vnstat",
    "illumoria-badvpn", "illumoria-udp-relay", "illumoria-ssl-tunnel",
    "illumoria-dnstt", "illumoria-ws-proxy", "illumoria-wss-proxy",
    "illumoria-zivpn", "illumoria-hcr", "illumoria-psiphon", "illumoria-dt-proxy",
    "illumoria-openvpn-udp", "illumoria-openvpn-tcp",
]

def services_report():
    lines = ["Service status:"]
    for unit in SERVICE_UNITS:
        r = run(["systemctl", "is-active", unit])
        state = r.stdout.strip() or "unknown"
        lines.append("  %-28s %s" % (unit, state))
    return "\n".join(lines)

def restart_service(unit):
    if unit not in SERVICE_UNITS:
        raise ValueError("unknown service: %s (allowed: %s)"
                         % (unit, " ".join(SERVICE_UNITS)))
    r = run(["systemctl", "restart", unit], timeout=60)
    if r.returncode != 0:
        raise RuntimeError("restart %s failed: %s" % (unit, r.stderr.strip()))
    state = run(["systemctl", "is-active", unit]).stdout.strip()
    return "Restarted %s -> %s" % (unit, state)

def logs_report(which="manager", lines=30):
    if which == "ssh":
        r = run(["journalctl", "-u", "ssh", "-n", str(lines), "--no-pager"],
                timeout=20)
        return r.stdout.strip() or "(no ssh log)"
    path = "/var/log/illumoria-manager.log"
    try:
        content = open(path).read().splitlines()
        return "\n".join(content[-lines:]) or "(manager log empty)"
    except OSError:
        return "(no manager log yet: %s)" % path

def set_domain(domain):
    domain = (domain or "").strip().lower()
    if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain):
        raise ValueError("invalid domain: " + domain)
    set_config("domain", domain)
    return ("Domain set to %s in config. NOTE: protocols read it on next "
            "install/restart; a new Let's Encrypt cert must be issued for "
            "the new domain (menu proto-install letsencrypt) and DNS must "
            "point here first." % domain)
