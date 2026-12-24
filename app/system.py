import os, socket, subprocess, time
from . import db

PROTOCOLS = [
    ("badvpn (TCP 7300)", 7300, "tcp"),
    ("udp-custom (36712)", 36712, "udp"),
    ("SSL Tunnel (Port 444)", 444, "tcp"),
    ("DNSTT (Port 53)", 53, "udp"),
    ("Websockets Proxy (80/WSS 8443)", 80, "tcp"),
    ("Nginx Proxy (8880)", 8880, "tcp"),
    ("ZiVPN (UDP 5667)", 5667, "udp"),
    ("HCR Server (WSS 8443)", 8443, "tcp"),
    ("Psiphon Server", 8444, "tcp"),
    ("OpenVPN Server (UDP 1194 + TCP 7505)", 1194, "udp"),
    ("X-UI Panel", None, "tcp"),
]

def listening_ports():
    ports = set()
    try:
        out = subprocess.run(["ss", "-tuln"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=10).stdout
    except Exception:
        return ports
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 5:
            continue
        local = parts[4]
        if ":" in local:
            try:
                ports.add(int(local.rsplit(":", 1)[1]))
            except ValueError:
                pass
    return ports

def protocol_status():
    ports = listening_ports()
    try:
        from . import protocols as _protocols
        psi = _protocols.psiphon_ports()
    except Exception:
        psi = {}
    out = []
    for name, port, _proto in PROTOCOLS:
        if name == "Psiphon Server" and psi:
            out.append((name, any(p in ports for p in psi.values())))
        else:
            out.append((name, port in ports if port else False))
    return out

def os_name():
    try:
        for line in open("/etc/os-release"):
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "Linux"

def mem_percent():
    info = {}
    try:
        for line in open("/proc/meminfo"):
            k, _, v = line.partition(":")
            info[k] = int(v.split()[0])
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", 0)
        if total:
            return (total - avail) * 100.0 / total
    except Exception:
        pass
    return 0.0

def uptime_str():
    try:
        secs = int(float(open("/proc/uptime").read().split()[0]))
    except Exception:
        return "?"
    d, secs = divmod(secs, 86400)
    h, secs = divmod(secs, 3600)
    m = secs // 60
    parts = []
    if d: parts.append("%d days" % d)
    if h: parts.append("%d hours" % h)
    parts.append("%d minutes" % m)
    return ", ".join(parts)

def load_avg():
    try:
        return os.getloadavg()[0]
    except OSError:
        return 0.0

def online_sessions():
    """Count sshd session processes (tunnel sessions have no tty, so
    `who` misses them)."""
    try:
        out = subprocess.run(["ps", "-eo", "args="], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=10).stdout
    except Exception:
        return 0
    count = 0
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("sshd: ") and "[priv]" not in line \
                and "[net]" not in line and "[listener]" not in line:
            count += 1
    return count

def fmt_bytes(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.2f %s" % (n, unit)
        n /= 1024

def fmt_expiry(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
