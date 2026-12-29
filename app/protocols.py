"""Protocol install/uninstall for Illumoria Manager (Phase 2 + Phase B).

Each protocol: systemd unit(s) named illumoria-*, config under
/etc/illumoria-manager/<name>/, idempotent install, reversible uninstall
(keys/PKI kept for reinstall unless noted). No third-party installers:
apt packages, official source builds (badvpn, dnstt), official X-UI /
3X-UI release tarballs, and own Python servers for WS proxy / UDP relay.

Phase B (reference manager test findings, see reference-v1010-test-log.md):
disk-space pre-check before install, honest post-install verification
(port listening + service active, else FAILED + log tail — reference showed
false SUCCESS for WS/X-UI/Nginx), uninstall verification + iptables
cleanup (reference uninstallers left DNAT rules behind), X-UI vs 3X-UI as
separate panels with conflict guard, WS/OpenVPN mode select, HCR TLS
on/off. Clean-room: no reference manager code or binaries.
"""
import os, pwd, re, secrets, shutil, socket, string, subprocess, sys, time

from . import official

BASE = "/etc/illumoria-manager"
OPT = "/opt/illumoria-manager"
def _configured_domain():
    try:
        import json
        return json.load(open(BASE + "/config.json")).get("domain")
    except Exception:
        return None
DOMAIN = (os.environ.get("ILLUMORIA_DOMAIN") or _configured_domain()
          or "localhost")
NS_DOMAIN = os.environ.get("ILLUMORIA_NS_DOMAIN", "dns." + DOMAIN)

# name -> (label, ports display, check port, check proto, unit or None)
PROTOCOLS = [
    ("badvpn",  "BadVPN UDP Gateway (7300)", "7300/tcp", 7300, "tcp", "illumoria-badvpn"),
    ("udp-custom", "UDP Custom Relay (36712)", "36712/udp", 36712, "udp", "illumoria-udp-relay"),
    ("ssl-tunnel", "SSL Tunnel (Port 444)", "444/tcp", 444, "tcp", "illumoria-ssl-tunnel"),
    ("dnstt", "DNSTT SlowDNS (Port 53)", "53/udp", 53, "udp", "illumoria-dnstt"),
    ("ws-proxy", "Websockets Proxy (80 + WSS 8443)", "80,8443/tcp", 80, "tcp", "illumoria-ws-proxy"),
    ("nginx", "Nginx Proxy (80/443)", "80,443/tcp", 80, "tcp", "nginx"),
    ("zivpn", "ZiVPN (UDP 5667)", "5667/udp", 5667, "udp", "illumoria-zivpn"),
    ("hcr", "HCR Server (Port 8080)", "8080/tcp", 8080, "tcp", "illumoria-hcr"),
    ("psiphon", "Psiphon Server", "8444/tcp", 8444, "tcp", "illumoria-psiphon"),
    ("openvpn", "OpenVPN Server (UDP 1194)", "1194/udp", 1194, "udp", "illumoria-openvpn-udp"),
    ("x-ui", "X-UI Panel", "random/tcp", None, "tcp", "x-ui"),
    ("3x-ui", "3X-UI Panel", "random/tcp", None, "tcp", "x-ui"),
    ("dt-proxy", "DT Proxy (Port 8080)", "8080/tcp", 8080, "tcp", "illumoria-dt-proxy"),
    ("ovpn-payload", "OpenVPN Payload Proxy (Port 2053)", "2053/tcp", 2053, "tcp", "illumoria-ovpn-payload"),
]
PLACEHOLDERS = set()
PANELS = ("x-ui", "3x-ui")
# Phase B: minimum free disk before install (reference's X-UI script filled a
# 191M-free disk with a 955M system update and still claimed SUCCESS).
DISK_MIN_MB = {"panel": 300, "protocol": 100}

def run(cmd, check=True, **kw):
    print("+", " ".join(cmd) if isinstance(cmd, list) else cmd, flush=True)
    r = subprocess.run(cmd, shell=isinstance(cmd, str), **kw)
    if check and r.returncode != 0:
        raise RuntimeError("command failed (%d): %s" % (r.returncode, cmd))
    return r

# Debian package name -> RHEL/Alma equivalent (Phase 4 dnf support)
DNF_MAP = {"stunnel4": "stunnel", "golang-go": "golang",
           "build-essential": "gcc gcc-c++ make", "cron": "cronie",
           "openssh-server": "openssh-server", "easy-rsa": "easy-rsa",
           "iproute2": "iproute", "procps": "procps-ng",
           "ca-certificates": "ca-certificates"}

def is_dnf():
    return os.path.exists("/etc/redhat-release") and \
        subprocess.run(["which", "dnf"], stdout=subprocess.PIPE).returncode == 0

def apt_install(*pkgs):
    if is_dnf():
        run(["dnf", "install", "-y", "epel-release"], check=False)
        mapped = []
        for p in pkgs:
            mapped += DNF_MAP.get(p, p).split()
        run(["dnf", "install", "-y"] + mapped)
        run(["dnf", "clean", "all"], check=False)
        return
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    run(["apt-get", "update", "-qq"], env=env)
    run(["apt-get", "install", "-y", "-qq"] + list(pkgs), env=env)
    run(["apt-get", "clean"], check=False)

def write(path, content, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    os.chmod(path, mode)

def unit(name, description, exec_start, after="network.target", extra=""):
    write("/etc/systemd/system/%s.service" % name, """[Unit]
Description=%s
After=%s

[Service]
Type=simple
ExecStart=%s
Restart=on-failure
RestartSec=3
%s
[Install]
WantedBy=multi-user.target
""" % (description, after, exec_start, extra))
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", name])
    # restart (not just start) so reinstall picks up new code/config
    run(["systemctl", "restart", name])

def remove_unit(name):
    run(["systemctl", "disable", "--now", name], check=False)
    p = "/etc/systemd/system/%s.service" % name
    if os.path.exists(p):
        os.remove(p)
    run(["systemctl", "daemon-reload"], check=False)

def listening():
    """Set of (port, proto) listening sockets, from ss -tuln."""
    ports = set()
    try:
        out = subprocess.run(["ss", "-tuln"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=10).stdout
    except Exception:
        return ports
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5 and ":" in parts[4]:
            try:
                ports.add((int(parts[4].rsplit(":", 1)[1]),
                           "udp" if parts[0].startswith("udp") else "tcp"))
            except ValueError:
                pass
    return ports

def service_active(name):
    if not name:
        return False
    r = subprocess.run(["systemctl", "is-active", name], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return r.stdout.strip() == "active"

def disk_free_mb(path="/"):
    try:
        return int(shutil.disk_usage(path).free / (1024 * 1024))
    except Exception:
        return -1

def disk_min_mb(name):
    return DISK_MIN_MB["panel" if name in PANELS else "protocol"]

def check_disk(name):
    """Abort before install if free disk is too low. Returns free MB."""
    free, need = disk_free_mb(), disk_min_mb(name)
    if 0 <= free < need:
        raise RuntimeError(
            "FAILED: disk free %dMB is below the %dMB minimum for %s "
            "install — aborted before changing anything. Free up space "
            "(e.g. apt-get clean / dnf clean all) and retry."
            % (free, need, name))
    return free

# ---------------------------------------------------------- mode markers
def _read_marker(relpath, default=None):
    try:
        return open(os.path.join(BASE, relpath)).read().strip() or default
    except Exception:
        return default

def _write_marker(relpath, value):
    p = os.path.join(BASE, relpath)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(value + "\n")

def ws_mode():
    """ws | wss | both (default both: pre-Phase-B installs ran both)."""
    m = _read_marker("ws-proxy/mode", "both")
    return m if m in ("ws", "wss", "both") else "both"

def openvpn_mode():
    """udp | tcp | both (default udp only, Channel404 parity; an
    existing install's mode marker is always respected, and TCP/Both
    remain selectable at install)."""
    m = _read_marker("openvpn/mode", "udp")
    return m if m in ("udp", "tcp", "both") else "udp"

def hcr_tls():
    """True only if HCR was installed with TLS on (default OFF,
    Channel404 parity; existing mode marker respected). Official HCR
    runs transport=auto (TLS+plain), so it counts as TLS-capable."""
    return _read_marker("hcr/mode", "plain") in ("tls", "official")

def engine(name, base=None):
    """'official' | 'equivalent' for udp-custom/zivpn/hcr (default
    equivalent: pre-official installs and the safe fallback)."""
    if base is not None:
        try:
            value = open(os.path.join(base, name, "engine")).read().strip()
        except Exception:
            value = ""
    else:
        value = _read_marker(name + "/engine", "")
    return "official" if value == "official" else "equivalent"

# ------------------------------------------- configurable ports (gap audit)
def _port_marker(relpath, default):
    try:
        p = int(_read_marker(relpath, str(default)))
        return p if 1 <= p <= 65535 else default
    except (TypeError, ValueError):
        return default

def _marker_port_or_none(relpath):
    """Marker port if a valid marker file exists, else None (lets
    defaults change without moving existing installs)."""
    raw = _read_marker(relpath)
    try:
        p = int(raw)
        return p if 1 <= p <= 65535 else None
    except (TypeError, ValueError):
        return None

def ssl_port():
    return _port_marker("ssl-tunnel/port", 444)

def ws_port():
    return _port_marker("ws-proxy/ws-port", 80)

def wss_port():
    return _port_marker("ws-proxy/wss-port", 8443)

# WS version display names (Channel404 parity): internal token "v1"
# is shown as v1.2-RustFast and is the default; "legacy" = SSH only.
# (Own Python implementation — the name is a version label, not a
# claim about the implementation language.)
WS_VERSION_LABELS = {"v1": "v1.2-RustFast", "legacy": "legacy"}
WS_DEFAULT_VERSION = "v1"
_WS_VERSION_ALIASES = {"v1": "v1", "v1.2-rustfast": "v1",
                       "rustfast": "v1", "legacy": "legacy"}

def _ws_version_token(value):
    return _WS_VERSION_ALIASES.get(str(value or "").strip().lower())

def ws_version(base=None):
    """v1 (v1.2-RustFast, header target port; default) | legacy."""
    if base is not None:
        try:
            v = open(os.path.join(
                base, "ws-proxy/version")).read().strip()
        except Exception:
            v = ""
    else:
        v = _read_marker("ws-proxy/version", "")
    return _ws_version_token(v) or WS_DEFAULT_VERSION

def ws_version_label(version=None):
    """Display name for a WS version token (default: installed)."""
    token = _ws_version_token(version) if version else ws_version()
    return WS_VERSION_LABELS.get(token or WS_DEFAULT_VERSION,
                                 WS_VERSION_LABELS[WS_DEFAULT_VERSION])

def ws_ports(base=None):
    """Listen ports for WS (plain). v1 may listen on several."""
    raw = _read_marker("ws-proxy/ports", "") if base is None else None
    if base is not None:
        try:
            raw = open(os.path.join(base, "ws-proxy/ports")).read().strip()
        except Exception:
            raw = ""
    ports = []
    for x in (raw or "").split(","):
        x = x.strip()
        if x.isdigit() and 1 <= int(x) <= 65535 and int(x) not in ports:
            ports.append(int(x))
    return ports or [ws_port()]

WS_TARGET_DEFAULT = [22, 2222, 444, 1194, 7505, 8080]

def ws_target_ports():
    """Allowlist for x-illumoria-port header. Config key ws_target_ports
    in config.json overrides; defaults cover SSH/SSL/OpenVPN/DT ports,
    with actual configured SSL/OpenVPN-TCP ports always included."""
    try:
        import json
        ports = json.load(open(BASE + "/config.json")).get("ws_target_ports")
        clean = sorted({int(x) for x in ports if 1 <= int(x) <= 65535})
        if clean:
            return clean
    except Exception:
        pass
    return sorted(set(WS_TARGET_DEFAULT) | {ssl_port(), openvpn_tcp_port()})

NGINX_CONF_PATHS = ("/etc/nginx/conf.d/illumoria.conf",
                    "/etc/nginx/sites-available/illumoria")

def _nginx_conf_listen_ports():
    """(http_ports, ssl_ports) parsed from our installed nginx conf,
    ([], []) if none — keeps pre-80/443 installs (e.g. 8880, or
    8880+8881 TLS) reporting/verifying their real ports."""
    for path in NGINX_CONF_PATHS:
        try:
            conf = open(path).read()
        except Exception:
            continue
        http, ssl = [], []
        for m in re.finditer(r"^\s*listen\s+(?:\[::\]:)?(\d+)([^;]*);",
                             conf, re.M):
            (ssl if "ssl" in m.group(2) else http).append(int(m.group(1)))
        if http or ssl:
            return http, ssl
    return [], []

def nginx_port():
    """HTTP port: marker, else installed conf, else 80 (new installs;
    existing 8880 installs keep 8880 via marker/conf)."""
    marked = _marker_port_or_none("nginx/port")
    if marked:
        return marked
    http, _ssl = _nginx_conf_listen_ports()
    return http[0] if http else 80

def nginx_ssl_port():
    """HTTPS port: marker, else installed conf, else 443."""
    marked = _marker_port_or_none("nginx/ssl-port")
    if marked:
        return marked
    _http, ssl = _nginx_conf_listen_ports()
    return ssl[0] if ssl else 443

def nginx_listen_ports():
    """[(port, is_ssl)] our nginx actually listens on (installed
    conf), else the marker/default pair for a fresh install."""
    http, ssl = _nginx_conf_listen_ports()
    if http or ssl:
        return [(p, False) for p in http] + [(p, True) for p in ssl]
    ports = [(nginx_port(), False)]
    if _marker_port_or_none("nginx/ssl-port"):
        ports.append((nginx_ssl_port(), True))
    return ports

def hcr_port():
    """Marker port, else 8080 (Channel404 parity; DT Proxy also
    defaults to 8080 — only one of them can hold it)."""
    return _port_marker("hcr/port", 8080)

def ovpn_payload_port():
    return _port_marker("ovpn-payload/port", 2053)

def ovpn_payload_target_port():
    """OpenVPN TCP port the payload proxy forwards to: the target
    recorded at install, else the OpenVPN TCP marker (7505 default,
    or 1194 if TCP OpenVPN was configured on 1194), else 1194 when
    something already listens on 1194/tcp (Channel404-style TCP
    OpenVPN) and no TCP marker was ever written."""
    marked = _marker_port_or_none("ovpn-payload/target-port")
    if marked:
        return marked
    tcp_marker = _marker_port_or_none("openvpn/tcp-port")
    if tcp_marker:
        return tcp_marker
    if (1194, "tcp") in listening():
        return 1194
    return 7505

def dnstt_backend_port():
    return _port_marker("dnstt/backend-port", 22)

def dnstt_ns_domain():
    return _read_marker("dnstt/ns-domain", NS_DOMAIN) or NS_DOMAIN

def openvpn_udp_port():
    return _port_marker("openvpn/udp-port", 1194)

def openvpn_tcp_port():
    return _port_marker("openvpn/tcp-port", 7505)

def psiphon_ossh_port(base=None):
    """OSSH port for menu labels: multi-protocol marker if present,
    else legacy ossh-port marker / 8444. (psiphon_location() above
    already exposes the region label; both accept base= for tests.)"""
    ports = psiphon_ports(base)
    if ports.get("ossh"):
        return ports["ossh"]
    if base is not None:
        try:
            return int(open(os.path.join(
                base, "psiphon/ossh-port")).read().strip())
        except Exception:
            return 8444
    return _port_marker("psiphon/ossh-port", 8444)

# Psiphon multi-protocol (reference install flow): key, label, psiphond
# protocol name, transport, reference default port. 0 = disabled.
PSIPHON_PROTOCOLS = (
    ("ossh", "OSSH", "OSSH", "tcp", 8443),
    ("ssh", "SSH", "SSH", "tcp", 2222),
    ("quic", "QUIC-OSSH", "QUIC-OSSH", "udp", 8444),
    ("tls", "TLS-OSSH", "TLS-OSSH", "tcp", 8445),
)
PSIPHON_LOCATIONS = (
    ("SG", "Singapore"), ("JP", "Japan"), ("TH", "Thailand"),
    ("MY", "Malaysia"), ("ID", "Indonesia"), ("VN", "Vietnam"),
    ("IN", "India"), ("HK", "Hong Kong"), ("TW", "Taiwan"),
    ("KR", "South Korea"), ("AU", "Australia"), ("US", "United States"),
    ("CA", "Canada"), ("GB", "United Kingdom"), ("DE", "Germany"),
    ("NL", "Netherlands"),
)

def _marker_path(relpath, base=None):
    return os.path.join(base or BASE, relpath)

def psiphon_ports(base=None):
    """Enabled Psiphon protocols {key: port}; 0/missing-after-upgrade =
    disabled. Legacy installs (only ossh-port marker) = OSSH only."""
    ports = {}
    if not any(os.path.exists(_marker_path("psiphon/%s-port" % k, base))
               for k, *_ in PSIPHON_PROTOCOLS):
        return {"ossh": 8444}  # legacy install, no markers yet
    upgraded = any(os.path.exists(_marker_path("psiphon/%s-port" % k, base))
                   for k in ("ssh", "quic", "tls"))
    for key, _label, _proto, _transport, _default in PSIPHON_PROTOCOLS:
        if key != "ossh" and not upgraded:
            continue
        try:
            p = int(open(_marker_path("psiphon/%s-port" % key, base)
                         ).read().strip())
        except Exception:
            p = 8444 if key == "ossh" and not upgraded else 0
        if 1 <= p <= 65535:
            ports[key] = p
    return ports

def psiphon_location(base=None):
    try:
        loc = open(_marker_path("psiphon/location", base)).read().strip()
    except Exception:
        loc = ""
    return loc.upper() if loc and loc.lower() != "none" else None

# Psiphon region is a label/filter only (reverse-engineering finding,
# 2026-12-25): the client picks a server entry whose region matches,
# but traffic always egresses from that server's own IP. Choosing
# another country does NOT change the exit country.
PSIPHON_COUNTRY_NAMES = dict(PSIPHON_LOCATIONS)
PSIPHON_COUNTRY_NAMES.update({
    "BG": "Bulgaria", "MM": "Myanmar", "FR": "France", "PL": "Poland",
    "SE": "Sweden", "CH": "Switzerland", "FI": "Finland", "NO": "Norway",
    "ES": "Spain", "IT": "Italy", "AT": "Austria", "CZ": "Czechia",
    "RO": "Romania", "UA": "Ukraine", "TR": "Turkey", "AE": "UAE",
    "CN": "China", "PK": "Pakistan", "BD": "Bangladesh", "NP": "Nepal",
    "LK": "Sri Lanka", "KH": "Cambodia", "LA": "Laos", "PH": "Philippines",
    "NZ": "New Zealand", "BR": "Brazil", "MX": "Mexico", "ZA": "South Africa",
})

def country_name(code):
    if not code:
        return "unknown"
    return PSIPHON_COUNTRY_NAMES.get(code.upper(), code.upper())

# Free IP-geolocation endpoints (plain-text country code first).
GEO_ENDPOINTS = (
    "https://ipapi.co/country/",
    "https://ipinfo.io/country",
    "https://api.country.is",
)

def _fetch_text(url):
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "5", url],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=8)
        return (r.stdout or "").strip()
    except Exception:
        return ""

def _parse_country(text):
    """Country code from a geolocation response (plain 'BG' or JSON)."""
    text = (text or "").strip()
    if re.match(r"^[A-Za-z]{2}$", text):
        return text.upper()
    m = re.search(r'"country(?:_code)?"\s*:\s*"([A-Za-z]{2})"', text)
    return m.group(1).upper() if m else None

def detect_server_country(base=None, fetch=None, use_cache=True,
                          cache_only=False):
    """Actual country of this server's public IP, or None if unknown.

    Cached in psiphon/exit-country marker after first detection so
    menu/config/info do not hit the network every time. `fetch` is
    injectable for tests (url -> response text). cache_only=True never
    touches the network (for status rendering)."""
    cache = _marker_path("psiphon/exit-country", base)
    if use_cache:
        try:
            code = open(cache).read().strip().upper()
            if re.match(r"^[A-Z]{2}$", code):
                return code
        except Exception:
            pass
    if cache_only:
        return None
    fetch = fetch or _fetch_text
    for url in GEO_ENDPOINTS:
        code = _parse_country(fetch(url))
        if code:
            try:
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                with open(cache, "w") as f:
                    f.write(code + "\n")
            except Exception:
                pass
            return code
    return None

def psiphon_region_warning(location=None, detected=None):
    """Burmese/English warning: region label != exit country."""
    lines = [
        "⚠️ Region ဆိုတာ app မှာ ပြတဲ့ label/filter ပဲ ဖြစ်ပါတယ်။ "
        "Exit IP က ဒီ server ရဲ့ IP အတိုင်းပဲ ထွက်ပါတယ် — "
        "တခြားနိုင်ငံ ရွေးလိုက်ရုံနဲ့ exit နိုင်ငံ မပြောင်းပါဘူး။",
        "⚠️ Region is only a label/filter shown in the app. Exit IP is "
        "this server's IP — choosing another country does NOT change "
        "the exit country.",
    ]
    if location and detected and location.upper() != detected.upper():
        lines.append(
            "⚠️ Label %s (%s) ≠ exit %s (%s): app မှာ %s လို့ ပြပေမယ့် "
            "IP စစ်ရင် %s ပဲ ထွက်ပါမယ်။ / App will show %s but IP "
            "checks will show %s."
            % (location.upper(), country_name(location),
               detected.upper(), country_name(detected),
               location.upper(), detected.upper(),
               location.upper(), detected.upper()))
    return "\n".join(lines)

def psiphon_ports_display(base=None):
    ports = psiphon_ports(base)
    parts = ["%s %d/%s" % (label, ports[key], transport)
             for key, label, _p, transport, _d in PSIPHON_PROTOCOLS
             if key in ports]
    return ", ".join(parts) if parts else "none enabled"

def validate_psiphon_ports(ports):
    """ports {key: port, 0=disabled} -> enabled dict. Raises ValueError.
    psiphond GenerateConfig rejects duplicate port numbers across ALL
    protocols (even tcp vs udp), so numbers must be distinct."""
    enabled = {}
    for key, label, _proto, _transport, _default in PSIPHON_PROTOCOLS:
        p = ports.get(key, 0)
        if p is None:
            p = 0
        p = int(p)
        if p == 0:
            continue
        enabled[key] = _check_port(p, "Psiphon %s port" % label)
    if not enabled:
        raise ValueError("at least one Psiphon protocol must be enabled "
                         "(all ports are 0/disabled)")
    seen = {}
    for key, p in enabled.items():
        if p in seen:
            raise ValueError(
                "Psiphon port %d is used by both %s and %s — psiphond "
                "requires distinct port numbers for every protocol"
                % (p, seen[p], key))
        seen[p] = key
    return enabled

def port_holder(port, proto="tcp", ss_output=None):
    """Process name listening on port/proto, or None if free/unknown."""
    if ss_output is None:
        try:
            ss_output = subprocess.run(
                ["ss", "-tulnp"], stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, universal_newlines=True,
                timeout=10).stdout
        except Exception:
            return None
    import re
    for line in ss_output.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 5 or ":" not in parts[4]:
            continue
        netid = parts[0].lower()
        line_proto = "udp" if netid.startswith("udp") else "tcp"
        try:
            line_port = int(parts[4].rsplit(":", 1)[1])
        except ValueError:
            continue
        if line_proto == proto and line_port == int(port):
            m = re.search(r'users:\(\("([^"]+)"', line)
            return m.group(1) if m else "another service"
    return None

def _busy_guard(port, proto="tcp", own_unit=None, own_port=None,
                label="port", hint=""):
    """Raise honest FAILED if port/proto is held by another service.

    Reinstalling our own unit on its recorded port is allowed; a
    same-named process (e.g. python3 DT Proxy vs python3 HCR, both
    defaulting to 8080) is NOT assumed to be ours."""
    holder = port_holder(port, proto)
    if not holder:
        return
    if own_unit and own_port == port and service_active(own_unit):
        return
    raise RuntimeError(
        "FAILED: %s %d/%s is already used by %s — choose another "
        "port or stop that service first. Nothing changed.%s"
        % (label, port, proto, holder, (" " + hint) if hint else ""))

def firewall_note():
    """Reference-style firewall note for newly opened ports."""
    for cmd, name in ((["ufw", "status"], "ufw"),
                      (["firewall-cmd", "--state"], "firewalld")):
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,
                               universal_newlines=True, timeout=5)
        except Exception:
            continue
        out = (r.stdout or "").lower()
        if r.returncode == 0 and ("active" in out or "running" in out) \
                and "inactive" not in out:
            return ("ℹ️ %s firewall is active — open the Psiphon ports "
                    "above in %s if clients cannot connect." % (name, name))
    return ("ℹ️ No active firewall (UFW or firewalld) detected. "
            "Assuming ports are open.")

def _check_port(port, label="port"):
    port = int(port)
    if not (1 <= port <= 65535):
        raise ValueError("%s must be 1-65535" % label)
    return port

def service_action(unit_name, action):
    """start/stop/restart a unit, return honest resulting state."""
    if action not in ("start", "stop", "restart"):
        raise ValueError("action must be start|stop|restart")
    run(["systemctl", action, unit_name], check=False)
    return "%s %s -> %s" % (unit_name, action,
                            "active" if service_active(unit_name)
                            else "inactive")

# ---------------------------------------------------------------- panels
def panel_kind():
    """Which panel is installed: 'x-ui', '3x-ui' or None.

    X-UI (alireza0) and 3X-UI (MHSanaei) share /usr/local/x-ui and the
    x-ui.service unit, so only one can exist at a time. Marker file
    panel.json records the kind; legacy installs (no marker) were
    always 3X-UI."""
    import json
    try:
        kind = json.load(open(BASE + "/panel.json")).get("kind")
        if kind in PANELS:
            return kind
    except Exception:
        pass
    if os.path.exists(BASE + "/x-ui-panel.env") and \
            not os.path.exists(BASE + "/x-ui.env"):
        return "x-ui"
    if os.path.exists("/usr/local/x-ui/x-ui") or \
            os.path.exists(BASE + "/x-ui.env"):
        return "3x-ui"
    return None

def panel_conflict(name):
    """Message if installing panel `name` would clash, else None."""
    if name not in PANELS:
        return None
    kind = panel_kind()
    if kind and kind != name:
        return ("%s panel is already installed and shares /usr/local/x-ui "
                "+ x-ui.service with %s — uninstall %s first (menu [%s]) "
                "before installing %s. Nothing was changed."
                % ("3X-UI" if kind == "3x-ui" else "X-UI",
                   "3X-UI" if name == "3x-ui" else "X-UI",
                   "3X-UI" if kind == "3x-ui" else "X-UI",
                   "15" if kind == "3x-ui" else "13",
                   "3X-UI" if name == "3x-ui" else "X-UI"))
    return None

def panel_env_path(name):
    return os.path.join(BASE, "x-ui.env" if name == "3x-ui"
                        else "x-ui-panel.env")

def panel_port(name):
    try:
        vals = dict(l.split("=", 1) for l in
                    open(panel_env_path(name)).read().splitlines()
                    if "=" in l)
        return int(vals["PORT"])
    except Exception:
        return None

def _unit_file(unit_name):
    return os.path.exists("/etc/systemd/system/%s.service" % unit_name)

def installed(name):
    """True if the protocol/panel is present (even if stopped)."""
    if name in PANELS:
        return panel_kind() == name and \
            os.path.exists("/usr/local/x-ui/x-ui")
    if name == "nginx":
        return os.path.exists("/etc/nginx/conf.d/illumoria.conf") or \
            os.path.exists("/etc/nginx/sites-available/illumoria")
    if name == "ws-proxy":
        return _unit_file("illumoria-ws-proxy") or \
            _unit_file("illumoria-wss-proxy")
    if name == "openvpn":
        return _unit_file("illumoria-openvpn-udp") or \
            _unit_file("illumoria-openvpn-tcp")
    row = next((r for r in PROTOCOLS if r[0] == name), None)
    if row and row[5] and _unit_file(row[5]):
        return True
    artifacts = {"badvpn": "/usr/local/bin/badvpn-udpgw",
                 "dnstt": "/usr/local/bin/dnstt-server",
                 "psiphon": "/usr/local/bin/psiphond"}
    return name in artifacts and os.path.exists(artifacts[name])

def _dynamic_ports(name, pdisp):
    return {
        "ssl-tunnel": "%d/tcp" % ssl_port(),
        "ws-proxy": ",".join(str(x) for x in
                             (ws_ports() if ws_mode() in ("ws", "both") else [])
                             + ([wss_port()] if ws_mode() in ("wss", "both")
                                else [])) + "/tcp",
        "nginx": ",".join(str(p) for p in (
                     [x for x, _ssl in nginx_listen_ports()]
                     if installed("nginx")
                     or _marker_port_or_none("nginx/port")
                     else [nginx_port(), nginx_ssl_port()])) + "/tcp",
        "hcr": "%d/tcp" % hcr_port(),
        "psiphon": psiphon_ports_display(),
        "openvpn": ",".join(
            (["%d/udp" % openvpn_udp_port()]
             if openvpn_mode() in ("udp", "both") else [])
            + (["%d/tcp" % openvpn_tcp_port()]
               if openvpn_mode() in ("tcp", "both") else [])),
        "ovpn-payload": "%d/tcp" % ovpn_payload_port(),
    }.get(name, pdisp)

def status():
    """Active = installed AND every target service active AND its
    port actually listening (where the port is known). A running
    service with a dead/missing listener — or a stock nginx on 80
    that is not our config — never reads Active."""
    rows = []
    kind = panel_kind()
    ports = listening()
    for name, label, pdisp, port, proto, svc in PROTOCOLS:
        if name in PANELS and kind != name:
            active = False
        elif not installed(name):
            active = False
        else:
            targets = _verify_targets(name)
            active = bool(targets) and all(
                service_active(unit_name)
                and (tport is None or (tport, tproto) in ports)
                for unit_name, tport, tproto in targets)
        pdisp = _dynamic_ports(name, pdisp)
        if name == "psiphon" and installed(name):
            loc = psiphon_location()
            detected = detect_server_country(cache_only=True)
            pdisp += " [region %s / exit %s]" % (
                loc or "none", detected or "?")
        rows.append({"name": name, "label": label, "ports": pdisp,
                     "active": bool(active), "installed": installed(name),
                     "placeholder": name in PLACEHOLDERS})
    return rows

# ------------------------------------------------- honest verification
def _verify_targets(name):
    """[(unit, port, proto)] that must be up after install / down after
    uninstall, honouring the selected mode."""
    if name in PANELS:
        return [("x-ui", panel_port(name), "tcp")]
    if name == "ws-proxy":
        mode, out = ws_mode(), []
        if mode in ("ws", "both"):
            out += [("illumoria-ws-proxy", p, "tcp") for p in ws_ports()]
        if mode in ("wss", "both"):
            out.append(("illumoria-wss-proxy", wss_port(), "tcp"))
        return out
    if name == "openvpn":
        mode, out = openvpn_mode(), []
        if mode in ("udp", "both"):
            out.append(("illumoria-openvpn-udp", openvpn_udp_port(), "udp"))
        if mode in ("tcp", "both"):
            out.append(("illumoria-openvpn-tcp", openvpn_tcp_port(), "tcp"))
        return out
    if name == "psiphon":
        ports = psiphon_ports()
        return [("illumoria-psiphon", ports[key], transport)
                for key, _l, _p, transport, _d in PSIPHON_PROTOCOLS
                if key in ports] or \
               [("illumoria-psiphon", psiphon_ossh_port(), "tcp")]
    if name == "nginx":
        return [("nginx", p, "tcp") for p, _ssl in nginx_listen_ports()]
    dyn = {"ssl-tunnel": ssl_port(), "hcr": hcr_port(),
           "ovpn-payload": ovpn_payload_port()}
    row = next((r for r in PROTOCOLS if r[0] == name), None)
    if not row:
        return []
    return [(row[5], dyn.get(name, row[3]), row[4])]

def _log_tail(unit_name, lines=12):
    try:
        out = subprocess.run(
            ["journalctl", "-u", unit_name, "-n", str(lines), "--no-pager"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=15).stdout.strip()
        return out or "(no journal output)"
    except Exception as e:
        return "(journal unavailable: %s)" % e

def verify_installed(name, timeout=8):
    """Poll until every target service is active AND its port listens.
    Returns (ok, detail). This is the anti-false-SUCCESS check."""
    targets = _verify_targets(name)
    if not targets:
        return True, "no port to verify"
    deadline = time.time() + timeout
    detail = ""
    while True:
        ports = listening()
        problems, ok_parts = [], []
        for unit_name, port, proto in targets:
            svc_ok = service_active(unit_name)
            port_ok = port is None or (port, proto) in ports
            if svc_ok and port_ok:
                ok_parts.append("%s active, %s/%s listening"
                                % (unit_name, port, proto))
            else:
                problems.append("%s %s, port %s/%s %s" % (
                    unit_name, "active" if svc_ok else "NOT active",
                    port, proto, "listening" if port_ok else "NOT listening"))
        if not problems:
            return True, "; ".join(ok_parts)
        detail = "; ".join(problems)
        if time.time() >= deadline:
            return False, detail
        time.sleep(0.5)

def verify_removed(name, timeout=5, targets=None):
    """Poll until target services are inactive AND ports closed.
    targets may be captured before uninstall removes port markers."""
    if targets is None:
        targets = _verify_targets(name)
    deadline = time.time() + timeout
    while True:
        ports = listening()
        problems = []
        for unit_name, port, proto in targets:
            if service_active(unit_name):
                problems.append("%s still active" % unit_name)
            if port is not None and (port, proto) in ports:
                problems.append("port %s/%s still listening" % (port, proto))
        if not problems:
            return True, "service stopped, port(s) closed"
        if time.time() >= deadline:
            return False, "; ".join(problems)
        time.sleep(0.5)

def _iptables(args):
    return subprocess.run(["iptables"] + args, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)

def cleanup_openvpn_iptables():
    """Delete the NAT/FORWARD rules install_openvpn created (reference's
    uninstallers left DNAT rules behind; ours must not)."""
    iface = _default_iface()
    removed = 0
    for net in ("10.8.0.0/24", "10.9.0.0/24"):
        specs = [
            ["-t", "nat", "-D", "POSTROUTING", "-s", net, "-o", iface,
             "-j", "MASQUERADE"],
            ["-t", "nat", "-D", "POSTROUTING", "-s", net,
             "-j", "MASQUERADE"],
            ["-D", "FORWARD", "-s", net, "-j", "ACCEPT"],
            ["-D", "FORWARD", "-d", net, "-m", "conntrack",
             "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"],
        ]
        for spec in specs:
            while _iptables(spec).returncode == 0:
                removed += 1
    return removed

def iptables_leftovers(name, targets=None):
    """NAT rules still referencing this protocol's port(s) after
    uninstall — reported, never silently deleted if not ours."""
    ports = [p for _u, p, _pr in (targets or _verify_targets(name)) if p]
    if not ports:
        return []
    out = _iptables(["-t", "nat", "-S"]).stdout
    hits = []
    for line in out.splitlines():
        for p in ports:
            if ":%d" % p in line or "--dport %d" % p in line:
                hits.append(line.strip())
                break
    return hits

LE_DIR = "/etc/letsencrypt/live/" + DOMAIN

def le_cert():
    cert, key = LE_DIR + "/fullchain.pem", LE_DIR + "/privkey.pem"
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    return None

def tls_cert(name):
    """Prefer a real Let's Encrypt cert; fall back to self-signed."""
    return le_cert() or selfsigned_cert(name)

def install_letsencrypt():
    """Real cert via HTTP-01 standalone (WS proxy on :80 paused briefly).
    No Cloudflare token is stored on this server."""
    apt_install("certbot")
    hook = "/usr/local/bin/illumoria-cert-deploy.sh"
    write(hook, """#!/bin/sh
# Rebuild stunnel combined PEM from the renewed cert and restart TLS services.
D=%s/ssl-tunnel
if [ -f %s/fullchain.pem ]; then
  cat %s/fullchain.pem %s/privkey.pem > $D/stunnel.pem
  chmod 600 $D/stunnel.pem
fi
for svc in illumoria-ssl-tunnel illumoria-wss-proxy illumoria-hcr nginx; do
  systemctl restart $svc 2>/dev/null || true
done
""" % (BASE, LE_DIR, LE_DIR, LE_DIR), 0o755)
    # Renewal uses standalone HTTP-01 too: pause WS proxy (:80) around it.
    for kind, action in (("pre", "stop"), ("post", "start")):
        d = "/etc/letsencrypt/renewal-hooks/" + kind
        os.makedirs(d, exist_ok=True)
        write(os.path.join(d, "illumoria.sh"),
              "#!/bin/sh\nsystemctl %s illumoria-ws-proxy 2>/dev/null || true\n" % action, 0o755)
    os.makedirs("/etc/letsencrypt/renewal-hooks/deploy", exist_ok=True)
    link = "/etc/letsencrypt/renewal-hooks/deploy/illumoria.sh"
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(hook, link)
    stopped = service_active("illumoria-ws-proxy")
    if stopped:
        run(["systemctl", "stop", "illumoria-ws-proxy"])
    try:
        run(["certbot", "certonly", "--standalone", "-d", DOMAIN,
             "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
             "--keep-until-expiring"])
    finally:
        if stopped:
            run(["systemctl", "start", "illumoria-ws-proxy"], check=False)
    run([hook], check=False)
    out = subprocess.run(["openssl", "x509", "-noout", "-issuer", "-enddate",
                          "-in", LE_DIR + "/fullchain.pem"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.strip()
    note = ""
    if installed("nginx"):
        try:
            install_nginx()
            note = " Nginx TLS listener wired on %d." % nginx_ssl_port()
        except Exception as e:
            note = " Nginx TLS wiring failed: %s" % e
    return "Let's Encrypt cert for %s installed; auto-renewal + deploy hook set.%s %s" % (DOMAIN, note, out.replace("\n", " "))

def selfsigned_cert(name):
    """Return (cert, key) paths, generating a self-signed cert once."""
    d = os.path.join(BASE, name)
    cert, key = os.path.join(d, "cert.pem"), os.path.join(d, "key.pem")
    if not (os.path.exists(cert) and os.path.exists(key)):
        os.makedirs(d, exist_ok=True)
        run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", key, "-out", cert, "-days", "825",
             "-subj", "/CN=" + DOMAIN,
             "-addext", "subjectAltName=DNS:" + DOMAIN])
        os.chmod(key, 0o600)
    return cert, key

# --------------------------------------- shared passwords / DNAT (gap audit)
def _shared_pw_path(magic):
    return os.path.join(BASE, "shared-%s.sha256" % magic)

def set_shared_passwords(magic, passwords):
    """Store sha256 hashes only; relay accepts user 'zi'/'shared'."""
    import hashlib
    path = _shared_pw_path(magic)
    if not passwords:
        if os.path.exists(path):
            os.remove(path)
        return "shared password: off (SSH account auth only)"
    os.makedirs(BASE, exist_ok=True)
    with open(path, "w") as f:
        for pw in passwords:
            f.write(hashlib.sha256(pw.encode()).hexdigest() + "\n")
    os.chmod(path, 0o600)
    return "shared password(s): %d set (hash only stored)" % len(passwords)

def _dnat_ranges(exclude, lo=1, hi=65535):
    ranges, start = [], lo
    for p in sorted(set(exclude)):
        if lo <= p <= hi:
            if start <= p - 1:
                ranges.append((start, p - 1))
            start = max(start, p + 1)
    if start <= hi:
        ranges.append((start, hi))
    return ranges

def dnat_apply(tag, target_port, exclude, lo=1, hi=65535):
    """Optional single-screen UDP DNAT into a relay port. Opt-in only:
    it shadows other UDP services in the range."""
    iface = _default_iface()
    added = 0
    for a, b in _dnat_ranges(exclude, lo, hi):
        spec = ["-t", "nat", "-A", "PREROUTING", "-i", iface, "-p", "udp",
                "--dport", "%d:%d" % (a, b), "-m", "comment",
                "--comment", "illumoria-dnat:" + tag,
                "-j", "DNAT", "--to-destination", ":%d" % target_port]
        if _iptables(spec).returncode == 0:
            added += 1
    return added

def dnat_remove(tag):
    removed = 0
    out = _iptables(["-t", "nat", "-S", "PREROUTING"]).stdout
    for line in out.splitlines():
        if "illumoria-dnat:" + tag in line and line.startswith("-A "):
            spec = ["-t", "nat", "-D"] + line[3:].split()
            # comment value may be quoted in -S output; strip quotes
            spec = [x.strip('"') for x in spec]
            if _iptables(spec).returncode == 0:
                removed += 1
    return removed

def _dnat_rule_spec(tag, target_port, a, b, iface):
    return ("-i %s -p udp --dport %d:%d -m comment "
            "--comment illumoria-dnat:%s -j DNAT "
            "--to-destination :%d" % (iface, a, b, tag, target_port))

def dnat_script(tag, target_port, ranges, iface=None):
    """Persist script for official DNAT: systemd ExecStartPre (apply,
    idempotent) / ExecStopPost (remove) re-runs it across restarts and
    reboots, so manager-owned rules never outlive the service."""
    iface = iface or _default_iface()
    apply_lines, remove_lines = [], []
    for a, b in ranges:
        spec = _dnat_rule_spec(tag, target_port, a, b, iface)
        apply_lines.append(
            "iptables -t nat -C PREROUTING %s 2>/dev/null || "
            "iptables -t nat -A PREROUTING %s" % (spec, spec))
        remove_lines.append(
            "while iptables -t nat -D PREROUTING %s 2>/dev/null; "
            "do :; done" % spec)
    return ("#!/bin/sh\n# Manager-owned DNAT for %s (official binary). "
            "Do not edit.\ncase \"$1\" in\napply)\n%s\n;;\nremove)\n%s\n;;\n"
            "esac\nexit 0\n" % (tag, "\n".join(apply_lines) or ":",
                                "\n".join(remove_lines) or ":"))

# ------------------------------------------- official binary helpers
_OFFICIAL_USERS = {"udp-custom": "illumoria-udpcustom",
                   "zivpn": "illumoria-zivpn",
                   "hcr": "illumoria-hcr"}

def _require_official(name, engine_value, official_confirm):
    """Gate every official install: explicit opt-in + amd64, before
    anything is downloaded or changed."""
    if engine_value not in ("official", "equivalent"):
        raise ValueError("engine must be official|equivalent")
    if engine_value != "official":
        return False
    if not official_confirm:
        raise RuntimeError(
            "FAILED: official %s binary needs explicit opt-in "
            "confirmation (closed third-party binary, no license). "
            "Nothing downloaded or changed.\n%s"
            % (name, official.warning_text(name)))
    official.check_arch()
    return True

def _ensure_system_user(username, home, groups=()):
    try:
        pwd.getpwnam(username)
    except KeyError:
        shell = "/usr/sbin/nologin" if os.path.exists(
            "/usr/sbin/nologin") else "/bin/false"
        run(["useradd", "--system", "--no-create-home",
             "--home-dir", home, "--shell", shell, username])
    for group in groups:
        run(["usermod", "-aG", group, username], check=False)
    return pwd.getpwnam(username)

def _remove_system_user(username):
    try:
        pwd.getpwnam(username)
    except KeyError:
        return False
    return run(["userdel", username], check=False).returncode == 0

def _chown(path, username, mode=None):
    entry = pwd.getpwnam(username)
    os.chown(path, entry.pw_uid, entry.pw_gid)
    if mode is not None:
        os.chmod(path, mode)

# Official binaries run unprivileged, but BASE is root-only (700), so
# binary/config live under /var/lib (traversable, root-owned dirs; the
# service user gets a writable run/ subdir only — it must never be able
# to replace the binary, config, or the root-run DNAT script).
OFFICIAL_ROOT = "/var/lib/illumoria-manager/official"

def _official_dir(name):
    return os.path.join(OFFICIAL_ROOT, name)

def _official_binary(name):
    return os.path.join(_official_dir(name), "bin",
                        official.SPECS[name]["binary_name"])

def _prepare_official_dir(name):
    d = _official_dir(name)
    os.makedirs(d, exist_ok=True)
    for p in ("/var/lib/illumoria-manager", OFFICIAL_ROOT, d):
        os.chmod(p, 0o755)
    run_dir = os.path.join(d, "run")
    os.makedirs(run_dir, exist_ok=True)
    _chown(run_dir, _OFFICIAL_USERS[name], 0o750)
    return d

def _copy_official_cert(name):
    """Self-signed cert/key copied where the unprivileged user can
    read them (key 600 owned by the service user)."""
    cert, key = selfsigned_cert(name)
    d = _official_dir(name)
    dst_cert = os.path.join(d, "cert.pem")
    dst_key = os.path.join(d, "key.pem")
    shutil.copyfile(cert, dst_cert)
    os.chmod(dst_cert, 0o644)
    shutil.copyfile(key, dst_key)
    _chown(dst_key, _OFFICIAL_USERS[name], 0o600)
    return dst_cert, dst_key

def _cleanup_official(name):
    """Remove official binary/config/DNAT script + dedicated user.
    Returns list of what was removed (for honest reporting)."""
    removed = []
    d = _official_dir(name)
    if os.path.isdir(d):
        shutil.rmtree(d)
        removed.append(name + "/ (binary+config)")
    # Markers/meta/cert under BASE (root-only tree).
    base_dir = os.path.join(BASE, name)
    if name == "hcr":
        for rel in ("engine", "mode", "cert.pem", "key.pem", "port"):
            p = os.path.join(base_dir, rel)
            if os.path.exists(p):
                os.remove(p); removed.append("hcr/" + rel)
    elif os.path.isdir(base_dir):
        shutil.rmtree(base_dir)
        removed.append(name + "/ markers+meta")
    if _remove_system_user(_OFFICIAL_USERS[name]):
        removed.append("user " + _OFFICIAL_USERS[name])
    return removed

def _stop_for_switch(name, unit_name):
    """Switching official -> equivalent: stop official service first so
    its binary/user can actually be removed, then clean artifacts."""
    if engine(name) != "official":
        return []
    remove_unit(unit_name)
    dnat_remove(name)
    return _cleanup_official(name)

def _official_unit_extra(name, dnat_ranges=None, target_port=None):
    """systemd extra: unprivileged user + DNAT persist hooks."""
    user = _OFFICIAL_USERS[name]
    d = _official_dir(name)
    extra = "User=%s\nWorkingDirectory=%s\nNoNewPrivileges=true\n" \
            "PrivateTmp=true\n" % (user, os.path.join(d, "run"))
    if name == "udp-custom":
        # PAM password auth needs shadow read access.
        extra += "SupplementaryGroups=shadow\n"
    if dnat_ranges is not None:
        script = os.path.join(d, "dnat.sh")
        write(script, dnat_script(name, target_port, dnat_ranges), 0o755)
        extra += ("ExecStartPre=+/bin/sh %s apply\n"
                  "ExecStopPost=+/bin/sh %s remove\n" % (script, script))
    return extra

# ---------------------------------------------------------------- badvpn
def install_badvpn():
    binary = "/usr/local/bin/badvpn-udpgw"
    if not os.path.exists(binary):
        apt_install("cmake", "git", "build-essential")
        src = "/tmp/badvpn-src"
        if os.path.exists(src):
            shutil.rmtree(src)
        run(["git", "clone", "--depth", "1", "https://github.com/ambrop72/badvpn.git", src])
        run(["cmake", "-S", src, "-B", src + "/build",
             "-DBUILD_NOTHING_BY_DEFAULT=1", "-DBUILD_UDPGW=1",
             "-DCMAKE_BUILD_TYPE=Release"])
        run(["cmake", "--build", src + "/build", "-j2"])
        shutil.copy(src + "/build/udpgw/badvpn-udpgw", binary)
        shutil.rmtree(src, ignore_errors=True)
    unit("illumoria-badvpn", "Illumoria BadVPN UDP gateway",
         "%s --listen-addr 0.0.0.0:7300 --max-clients 1000 "
         "--max-connections-for-client 10" % binary)
    return "BadVPN udpgw on 7300/tcp (SSH UDP gateway: forward to 127.0.0.1:7300)"

def uninstall_badvpn():
    remove_unit("illumoria-badvpn")
    if os.path.exists("/usr/local/bin/badvpn-udpgw"):
        os.remove("/usr/local/bin/badvpn-udpgw")
    return "BadVPN removed"

# ------------------------------------------------------------- udp relay
def install_udp_custom(passwords=None, dnat=False, engine="equivalent",
                       official_confirm=False):
    if _require_official("udp-custom", engine, official_confirm):
        return _install_udp_custom_official(dnat=dnat)
    _busy_guard(36712, "udp", own_unit="illumoria-udp-relay",
                own_port=36712, label="UDP Custom port")
    cleaned = _stop_for_switch("udp-custom", "illumoria-udp-relay")
    unit("illumoria-udp-relay", "Illumoria UDP-SSH relay",
         "/usr/bin/python3 %s/servers/udp_relay.py 36712" % OPT)
    msg = ("UDP relay on 36712/udp, auth handshake "
           "'ILLU-UDP1 <user> <pass>'. NOTE: ePro UDP Custom is a closed "
           "Hysteria-1 binary with no published spec; HTTP Custom UDP "
           "Custom mode will NOT connect. Own client/settings in README.")
    if cleaned:
        msg += ("\nOfficial binary artifacts removed (switched to "
                "equivalent): " + ", ".join(cleaned))
    if passwords is not None:
        msg += "\n" + set_shared_passwords("ILLU-UDP1", passwords)
    dnat_remove("udp-custom")
    if dnat:
        n = dnat_apply("udp-custom", 36712,
                       exclude=[53, 1194, 5667, 36712, openvpn_udp_port()])
        msg += ("\nDNAT ON: %d rule(s), all UDP except 53/%d/5667/36712 "
                "-> 36712 (shadows other UDP services)" % (n, openvpn_udp_port()))
    return msg

def _install_udp_custom_official(dnat=False):
    """ePro udp-custom binary, unprivileged + shadow group for PAM.

    The binary as root adds blanket DNAT 1:65535 and never removes it;
    as a dedicated unprivileged user it cannot touch iptables, so the
    manager owns DNAT (busy UDP ports excluded) via systemd hooks."""
    import json
    _busy_guard(36712, "udp", own_unit="illumoria-udp-relay",
                own_port=36712, label="UDP Custom port")
    d = _official_dir("udp-custom")
    binary = _official_binary("udp-custom")
    sha = official.download_verified("udp-custom", binary)
    user = _OFFICIAL_USERS["udp-custom"]
    _ensure_system_user(user, d, groups=("shadow",))
    _prepare_official_dir("udp-custom")
    write(os.path.join(d, "config.json"),
          json.dumps(official.udp_custom_config(), indent=2) + "\n", 0o644)
    _write_marker("udp-custom/engine", "official")
    busy_udp = [p for p, proto in listening() if proto == "udp"]
    excludes = official.udp_dnat_excludes(busy_udp, openvpn_udp_port())
    ranges = _dnat_ranges(excludes) if dnat else []
    extra = _official_unit_extra("udp-custom", ranges, 36712)
    dnat_remove("udp-custom")
    unit("illumoria-udp-relay", "ePro UDP Custom (official binary)",
         "%s server --config %s" % (binary, os.path.join(d, "config.json")),
         extra=extra)
    msg = ("Official ePro UDP Custom binary on 36712/udp (PAM SSH "
           "account auth, unprivileged user %s + shadow group, "
           "SHA256 %s verified). HTTP Custom UDP Custom mode: host "
           "%s, port range 1-65535, username/password = SSH account. "
           "Closed third-party binary, no license — opt-in confirmed."
           % (user, sha[:16] + "...", DOMAIN))
    if dnat:
        msg += ("\nDNAT ON (manager-owned, persisted via systemd): "
                "%d rule(s), UDP 1-65535 except busy/fixed %s -> 36712"
                % (len(ranges), ",".join(str(p) for p in excludes)))
    else:
        msg += ("\nDNAT OFF: clients must use port 36712 directly "
                "(1-65535 range needs DNAT).")
    return msg

def uninstall_udp_custom():
    was_official = engine("udp-custom") == "official"
    remove_unit("illumoria-udp-relay")
    n = dnat_remove("udp-custom")
    cleaned = _cleanup_official("udp-custom")
    label = "Official UDP Custom" if was_official else "UDP relay"
    msg = "%s removed, %d DNAT rule(s) removed" % (label, n)
    if cleaned:
        msg += "; removed " + ", ".join(cleaned)
    return msg

# ------------------------------------------------------------- ssl tunnel
def install_ssl_tunnel(port=None):
    apt_install("stunnel4")
    cert, key = tls_cert("ssl-tunnel")
    d = os.path.join(BASE, "ssl-tunnel")
    combined = os.path.join(d, "stunnel.pem")
    with open(combined, "w") as out:
        out.write(open(cert).read())
        out.write(open(key).read())
    os.chmod(combined, 0o600)
    port = _check_port(port or ssl_port(), "SSL tunnel port")
    _write_marker("ssl-tunnel/port", str(port))
    conf = os.path.join(d, "stunnel.conf")
    write(conf, """foreground = yes
pid =
[ssh-ssl]
accept = 0.0.0.0:%d
connect = 127.0.0.1:22
cert = %s
""" % (port, combined))
    stunnel_bin = shutil.which("stunnel") or shutil.which("stunnel4") or "/usr/bin/stunnel"
    unit("illumoria-ssl-tunnel", "Illumoria SSL tunnel (stunnel -> SSH)",
         "%s %s" % (stunnel_bin, conf))
    return "SSL Tunnel on %d/tcp -> SSH 22 (%s cert CN=%s)" % (port, "Let's Encrypt" if le_cert() else "self-signed", DOMAIN)

def uninstall_ssl_tunnel():
    remove_unit("illumoria-ssl-tunnel")
    return "SSL Tunnel removed (cert kept in %s/ssl-tunnel)" % BASE

# ----------------------------------------------------------------- dnstt
def install_dnstt(backend_port=None, ns_domain=None):
    binary = "/usr/local/bin/dnstt-server"
    if not os.path.exists(binary):
        apt_install("golang-go", "git")
        src = "/tmp/dnstt-src"
        if os.path.exists(src):
            shutil.rmtree(src)
        run(["git", "clone",
             "https://www.bamsoftware.com/git/dnstt.git", src])
        env = dict(os.environ, GOFLAGS="-mod=mod", GOPATH="/tmp/gopath",
                   GOCACHE="/tmp/gocache")
        run(["go", "build", "-o", binary, "./dnstt-server"], cwd=src, env=env)
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree("/tmp/gopath", ignore_errors=True)
        shutil.rmtree("/tmp/gocache", ignore_errors=True)
    d = os.path.join(BASE, "dnstt")
    os.makedirs(d, exist_ok=True)
    priv, pub = os.path.join(d, "server.key"), os.path.join(d, "server.pub")
    if not os.path.exists(priv):
        run([binary, "-gen-key", "-privkey-file", priv, "-pubkey-file", pub])
        os.chmod(priv, 0o600)
    backend_port = _check_port(backend_port or dnstt_backend_port(),
                               "DNSTT backend port")
    ns_domain = (ns_domain or dnstt_ns_domain()).strip().lower()
    _write_marker("dnstt/backend-port", str(backend_port))
    _write_marker("dnstt/ns-domain", ns_domain)
    unit("illumoria-dnstt", "Illumoria DNSTT SlowDNS",
         "%s -udp 0.0.0.0:53 -privkey-file %s %s 127.0.0.1:%d"
         % (binary, priv, ns_domain, backend_port))
    pubkey = open(pub).read().strip()
    return ("DNSTT on 53/udp -> 127.0.0.1:%d, NS domain %s, pubkey %s. "
            "DNS: NS record %s must point to this server (menu [16] "
            "CloudFlare setup creates it with your own token)."
            % (backend_port, ns_domain, pubkey, ns_domain))

def uninstall_dnstt():
    remove_unit("illumoria-dnstt")
    if os.path.exists("/usr/local/bin/dnstt-server"):
        os.remove("/usr/local/bin/dnstt-server")
    return "DNSTT removed (keys kept in %s/dnstt)" % BASE

def dnstt_pubkey():
    p = os.path.join(BASE, "dnstt", "server.pub")
    return open(p).read().strip() if os.path.exists(p) else None

# --------------------------------------------------------------- ws proxy
def install_ws_proxy(mode="both", ws_port_=None, wss_port_=None,
                     version=WS_DEFAULT_VERSION, ports=None):
    """Websockets Proxy select version: v1.2-RustFast (default; custom
    listen port(s), x-illumoria-port header target, allowlist) or
    legacy (WS/WSS -> SSH 22 only). mode ws|wss|both for TLS listener.
    Accepts "v1"/"v1.2-RustFast" for the default version."""
    if mode not in ("ws", "wss", "both"):
        raise ValueError("ws mode must be ws|wss|both")
    version = _ws_version_token(version)
    if version not in ("v1", "legacy"):
        raise ValueError("ws version must be v1.2-RustFast|legacy")
    cert, key = tls_cert("ws-proxy")
    listen = []
    for x in (ports or ([ws_port_] if ws_port_ else ws_ports())):
        x = _check_port(x, "WS port")
        if x not in listen:
            listen.append(x)
    sp = _check_port(wss_port_ or wss_port(), "WSS port")
    # Busy-port preflight: never take a port held by another service
    # (own python ws-proxy being reinstalled is fine).
    wanted = (listen if mode in ("ws", "both") else []) + \
        ([sp] if mode in ("wss", "both") else [])
    for x in wanted:
        holder = port_holder(x, "tcp")
        if holder and holder not in ("python3", "python"):
            raise RuntimeError(
                "FAILED: port %d/tcp is already used by %s — choose "
                "another listen port. Nothing changed." % (x, holder))
    allow = ",".join(str(x) for x in ws_target_ports())
    _write_marker("ws-proxy/version", version)
    _write_marker("ws-proxy/ports", ",".join(str(x) for x in listen))
    _write_marker("ws-proxy/ws-port", str(listen[0]))
    _write_marker("ws-proxy/wss-port", str(sp))
    legacy_flag = " --legacy" if version == "legacy" else ""
    if mode in ("ws", "both"):
        unit("illumoria-ws-proxy",
             "Illumoria WebSockets Proxy v1.2-RustFast (WS)"
             if version == "v1"
             else "Illumoria WebSocket proxy (WS legacy)",
             "/usr/bin/python3 %s/servers/ws_proxy.py --ports %s "
             "--allow %s%s" % (OPT, ",".join(str(x) for x in listen),
                               allow, legacy_flag))
    else:
        remove_unit("illumoria-ws-proxy")
    if mode in ("wss", "both"):
        unit("illumoria-wss-proxy", "Illumoria WebSockets Proxy (WSS)",
             "/usr/bin/python3 %s/servers/ws_proxy.py --ports %d "
             "--allow %s%s --cert %s --key %s"
             % (OPT, sp, allow, legacy_flag, cert, key))
    else:
        remove_unit("illumoria-wss-proxy")
    _write_marker("ws-proxy/mode", mode)
    cert_s = "Let's Encrypt" if le_cert() else "self-signed"
    parts = []
    if mode in ("ws", "both"):
        parts.append("WS proxy on %s/tcp" % ",".join(str(x) for x in listen))
    if mode in ("wss", "both"):
        parts.append("WSS on %d/tcp (%s)" % (sp, cert_s))
    if version == "v1":
        return ("v1.2-RustFast: " + ", ".join(parts) +
                " -> header x-illumoria-port target (default SSH 22; "
                "allowlist %s; x-channel404-port also accepted)" % allow)
    return ", ".join(parts) + " -> SSH 22 (legacy)"

def uninstall_ws_proxy():
    remove_unit("illumoria-ws-proxy")
    remove_unit("illumoria-wss-proxy")
    return "WS/WSS proxy removed (cert kept)"

# ------------------------------------------------------------------ nginx
# Channel404 parity: Nginx Proxy (80/443) — HTTP 80 + HTTPS 443
# (Let's Encrypt if present, else self-signed), dynamic /<port>/
# forward to ANY localhost port except nginx's own listen ports.
# Existing installs keep their marker/conf ports (e.g. 8880, or
# 8880+8881 TLS) until reinstalled with new ports chosen.
NGINX_FORWARD_DEFAULT = [22, 80, 443, 444, 2222, 8080, 8443]

def nginx_forward_ports():
    """Legacy allowlist reader, kept for compatibility only.

    The dynamic forward is no longer allowlist-restricted (404
    parity: any localhost port except nginx's own), so this list no
    longer gates nginx_config()."""
    try:
        import json
        ports = json.load(open(BASE + "/config.json")).get(
            "nginx_forward_ports", NGINX_FORWARD_DEFAULT)
        clean = sorted({int(p) for p in ports if 1 <= int(p) <= 65535})
        return clean or list(NGINX_FORWARD_DEFAULT)
    except Exception:
        return list(NGINX_FORWARD_DEFAULT)

def nginx_grpc_supported():
    """grpc_pass needs ngx_http_grpc_module (built with http_v2)."""
    try:
        out = subprocess.run(["nginx", "-V"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,
                             universal_newlines=True, timeout=10).stdout
        return "http_v2_module" in out or "grpc" in out
    except Exception:
        return False

def nginx_config(port=None, cert=None, ssl_port=None):
    """Server block: listen port (default nginx_port(), 80 fresh /
    8880 existing) + TLS listen ssl_port (default nginx_ssl_port(),
    443 fresh) when cert is given or an LE cert exists. cert=False
    forces HTTP-only (tests/legacy). install_nginx() always passes
    a cert (LE or self-signed), so installs get 80+443.

    /<port>/... forwards to ANY 127.0.0.1:<port> except nginx's own
    listen ports (403) and out-of-range ports (400) — note this
    exposes every localhost service through nginx, as in 404."""
    port = _check_port(port or nginx_port(), "Nginx port")
    ssl_port = _check_port(ssl_port or nginx_ssl_port(),
                           "Nginx TLS port")
    if ssl_port == port:
        raise ValueError("Nginx HTTP and HTTPS ports must differ")
    cert = cert if cert is not None else le_cert()
    tls = ""
    own = [port]
    if cert:
        own.append(ssl_port)
        tls = ("    listen %d ssl;\n"
               "    ssl_certificate %s;\n"
               "    ssl_certificate_key %s;\n"
               "    ssl_protocols TLSv1.2 TLSv1.3;\n"
               % (ssl_port, cert[0], cert[1]))
    own_re = "|".join(str(p) for p in own)
    grpc = ""
    grpc_location = ""
    if nginx_grpc_supported():
        grpc = """
        # gRPC (VLESS/Trojan gRPC transport) goes to grpc_pass.
        if ($content_type ~* "application/grpc") {
            error_page 418 = @illumoria_grpc;
            return 418;
        }"""
        grpc_location = """
    location @illumoria_grpc {
        grpc_pass grpc://127.0.0.1:$fwdport;
        grpc_set_header Host $host;
        grpc_read_timeout 86400s;
        grpc_send_timeout 86400s;
    }
"""
    ws = ws_port()
    if ws in own:
        # WS proxy marker points at nginx itself (both default 80):
        # never proxy / to ourselves in a loop.
        root = """    # WS proxy port %d == nginx listen port: root is a
    # plain notice; use /<port>/ forward (e.g. /22/) instead.
    location / {
        default_type text/plain;
        return 200 "Illumoria Nginx Proxy: use /<port>/ forward\\n";
    }
""" % ws
    else:
        root = """    # Default: WebSocket upgrade reverse-proxy to WS proxy :%d.
    location / {
        proxy_pass http://127.0.0.1:%d;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_buffering off;
    }
""" % (ws, ws)
    conf = """server {
    listen %d;
%s    server_name %s;
%s    # Dynamic forward: /<port>/... -> 127.0.0.1:<port>, ANY
    # localhost port except nginx's own (%s). This exposes local
    # services publicly through nginx (Channel404 behaviour).
    location ~ ^/(?<fwdport>\\d+)/(?<fwdpath>.*)$ {
        if ($fwdport ~ "^(%s)$") {
            return 403;
        }
        if ($fwdport > 65535) {
            return 400;
        }%s
        proxy_pass http://127.0.0.1:$fwdport;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_buffering off;
    }
%s}
""" % (port, tls, DOMAIN, root, ", ".join(str(p) for p in own),
       own_re, grpc, grpc_location)
    return conf

def install_nginx(port=None, ssl_port=None):
    """Install/manage Nginx Proxy (80/443 default; existing marker
    ports respected, e.g. 8880 stays 8880). HTTPS uses Let's
    Encrypt if present, else a self-signed cert. Busy-port guard:
    if a non-nginx service (webhook, WS proxy, xray, ...) holds
    either port, fail honestly before changing anything; an
    existing nginx holding them is ours to reconfigure (other
    server blocks are left in place, only the stock default site
    is dropped, as before)."""
    port = _check_port(port or nginx_port(), "Nginx port")
    ssl_port = _check_port(ssl_port or nginx_ssl_port(),
                           "Nginx TLS port")
    if ssl_port == port:
        raise ValueError("Nginx HTTP and HTTPS ports must differ")
    for p, what in ((port, "Nginx HTTP port"),
                    (ssl_port, "Nginx HTTPS port")):
        holder = port_holder(p, "tcp")
        if holder and holder != "nginx":
            raise RuntimeError(
                "FAILED: %s %d/tcp is already used by %s — free it "
                "or choose another port (existing service left "
                "untouched). Nothing changed." % (what, p, holder))
    apt_install("nginx")
    cert = tls_cert("nginx")  # LE preferred, else self-signed
    cert_kind = "Let's Encrypt" if le_cert() else "self-signed"
    _write_marker("nginx/port", str(port))
    _write_marker("nginx/ssl-port", str(ssl_port))
    conf = nginx_config(port, cert=cert, ssl_port=ssl_port)
    grpc_note = " + gRPC" if nginx_grpc_supported() else " (no gRPC module)"
    ws = ws_port()
    root_note = ("root notice (WS port %d == nginx port; use /<port>/ "
                 "forward)" % ws if ws in (port, ssl_port)
                 else "WS reverse-proxy to :%d (install ws-proxy too)" % ws)
    fwd_note = ("dynamic /<port>/ forward to ANY localhost port "
                "except nginx own %d/%d%s; HTTPS %d (%s cert); %s"
                % (port, ssl_port, grpc_note, ssl_port, cert_kind,
                   root_note))
    if is_dnf():
        write("/etc/nginx/conf.d/illumoria.conf", conf)
        run(["nginx", "-t"])
        run(["systemctl", "enable", "--now", "nginx"])
        run(["systemctl", "restart", "nginx"])
        return ("Nginx Proxy on %d/tcp + %d/tcp TLS (RHEL conf.d), "
                % (port, ssl_port) + fwd_note)
    write("/etc/nginx/sites-available/illumoria", conf)
    link = "/etc/nginx/sites-enabled/illumoria"
    if not os.path.lexists(link):
        os.symlink("/etc/nginx/sites-available/illumoria", link)
    # Drop the stock default site so only our server block answers
    # on these ports (other sites are left untouched).
    default = "/etc/nginx/sites-enabled/default"
    if os.path.lexists(default):
        os.remove(default)
    run(["nginx", "-t"])
    run(["systemctl", "enable", "--now", "nginx"])
    run(["systemctl", "restart", "nginx"])
    return ("Nginx Proxy on %d/tcp + %d/tcp TLS, "
            % (port, ssl_port) + fwd_note)

def uninstall_nginx():
    run(["systemctl", "disable", "--now", "nginx"], check=False)
    if os.path.lexists("/etc/nginx/conf.d/illumoria.conf"):
        os.remove("/etc/nginx/conf.d/illumoria.conf")
    for p in ("/etc/nginx/sites-enabled/illumoria",
              "/etc/nginx/sites-available/illumoria"):
        if os.path.lexists(p):
            os.remove(p)
    return ("Nginx stopped, Illumoria site removed (package, cert "
            "and port markers kept)")

# ---------------------------------------------------------------- openvpn
def _default_iface():
    out = subprocess.run(["ip", "route", "show", "default"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.split()
    return out[out.index("dev") + 1] if "dev" in out else "eth0"

# OpenVPN hardening (Phase A): tls-crypt static key (control channel
# encrypted + unauthenticated packets dropped), AEAD data ciphers only,
# SHA256 auth, ECDH (dh none + prime256v1) instead of static DH params.
OVPN_DATA_CIPHERS = "AES-256-GCM:AES-128-GCM"

def openvpn_server_common(pki, plugin, tls_crypt_path):
    return """dev tun
ca %(pki)s/ca.crt
cert %(pki)s/issued/server.crt
key %(pki)s/private/server.key
dh none
ecdh-curve prime256v1
tls-crypt %(tls_crypt)s
data-ciphers %(ciphers)s
auth SHA256
topology subnet
server 10.8.0.0 255.255.255.0
push "redirect-gateway def1 bypass-dhcp"
push "dhcp-option DNS 1.1.1.1"
push "dhcp-option DNS 8.8.8.8"
keepalive 10 120
persist-key
persist-tun
verb 3
plugin %(plugin)s login
verify-client-cert none
username-as-common-name
duplicate-cn
script-security 2
""" % {"pki": pki, "plugin": plugin, "tls_crypt": tls_crypt_path,
       "ciphers": OVPN_DATA_CIPHERS}

def openvpn_client_config(domain, udp_port, tcp_port, ca, tls_key,
                          mode="udp"):
    """Single .ovpn with <connection> blocks: UDP first, TCP fallback
    (mode udp/tcp keeps only that block). CA + tls-crypt key embedded,
    so the file itself is a secret: written 600."""
    blocks = []
    if mode in ("udp", "both"):
        blocks.append("<connection>\nremote %s %d\nproto udp\n"
                      "</connection>" % (domain, udp_port))
    if mode in ("tcp", "both"):
        blocks.append("<connection>\nremote %s %d\nproto tcp-client\n"
                      "</connection>" % (domain, tcp_port))
    return """client
dev tun
%s
resolv-retry infinite
nobind
persist-key
persist-tun
auth-user-pass
remote-cert-tls server
data-ciphers %s
auth SHA256
verb 3
<ca>
%s</ca>
<tls-crypt>
%s</tls-crypt>
""" % ("\n".join(blocks), OVPN_DATA_CIPHERS, ca, tls_key)

def ensure_tls_crypt_key(path):
    """Generate the tls-crypt static key once (600); keep an existing
    key so already-issued client files keep working on reinstall."""
    if os.path.exists(path) and os.path.getsize(path) > 0:
        os.chmod(path, 0o600)
        return path
    ovpn = shutil.which("openvpn") or "/usr/sbin/openvpn"
    for args in (["--genkey", "tls-crypt", path],
                 ["--genkey", "secret", path]):
        r = subprocess.run([ovpn] + args, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True)
        if r.returncode == 0 and os.path.exists(path):
            break
    if not os.path.exists(path):
        raise RuntimeError("openvpn tls-crypt key generation failed")
    os.chmod(path, 0o600)
    return path

def install_openvpn(mode="udp", udp_port=None, tcp_port=None):
    """single-screen protocol choice: udp | tcp | both (default UDP
    only, Channel404 parity; TCP/Both still selectable).
    tls-crypt + AEAD ciphers + ECDH."""
    if mode not in ("udp", "tcp", "both"):
        raise ValueError("openvpn mode must be udp|tcp|both")
    apt_install("openvpn", "easy-rsa", "iptables")
    d = os.path.join(BASE, "openvpn")
    pki = os.path.join(d, "pki")
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(os.path.join(pki, "issued", "server.crt")):
        env = dict(os.environ, EASYRSA_PKI=pki, EASYRSA_BATCH="1",
                   EASYRSA_REQ_CN="illumoria-ca")
        easyrsa = next((p for p in ("/usr/share/easy-rsa/easyrsa",
                                    "/usr/share/easy-rsa/3/easyrsa",
                                    "/usr/bin/easyrsa")
                        if os.path.exists(p)), "/usr/share/easy-rsa/easyrsa")
        run([easyrsa, "init-pki"], env=env, cwd=d)
        run([easyrsa, "build-ca", "nopass"], env=env, cwd=d)
        run([easyrsa, "gen-req", "server", "nopass"], env=env, cwd=d)
        run([easyrsa, "sign-req", "server", "server"], env=env, cwd=d)
        # No gen-dh: dh none + ecdh-curve prime256v1.
    plugin = "/usr/lib/x86_64-linux-gnu/openvpn/plugins/openvpn-plugin-auth-pam.so"
    if not os.path.exists(plugin):
        found = subprocess.run(["find", "/usr", "-name",
                                "openvpn-plugin-auth-pam.so"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.split()
        plugin = found[0] if found else plugin
    tls_crypt = ensure_tls_crypt_key(os.path.join(d, "tls-crypt.key"))
    common = openvpn_server_common(pki, plugin, tls_crypt)
    udp_port = _check_port(udp_port or openvpn_udp_port(), "OpenVPN UDP port")
    tcp_port = _check_port(tcp_port or openvpn_tcp_port(), "OpenVPN TCP port")
    _write_marker("openvpn/udp-port", str(udp_port))
    _write_marker("openvpn/tcp-port", str(tcp_port))
    write(os.path.join(d, "server-udp.conf"),
          "port %d\nproto udp\n" % udp_port + common +
          "status %s/openvpn-udp-status.log 5\nstatus-version 2\n"
          "management 127.0.0.1 7506\n" % d, 0o600)
    write(os.path.join(d, "server-tcp.conf"),
          "port %d\nproto tcp-server\n" % tcp_port + common.replace(
              "10.8.0.0", "10.9.0.0") +
          "status %s/openvpn-tcp-status.log 5\nstatus-version 2\n"
          "management 127.0.0.1 7507\n" % d, 0o600)
    # NAT + forwarding, re-applied at boot by a oneshot unit.
    iface = _default_iface()
    nets = {"udp": "10.8.0.0/24", "tcp": "10.9.0.0/24",
            "both": "10.8.0.0/24 10.9.0.0/24"}[mode]
    nat = "/usr/local/bin/illumoria-ovpn-nat.sh"
    write(nat, """#!/bin/sh
sysctl -w net.ipv4.ip_forward=1 >/dev/null
for net in %s; do""" % nets + """

  iptables -t nat -C POSTROUTING -s $net -o %s -j MASQUERADE 2>/dev/null || \\
    iptables -t nat -A POSTROUTING -s $net -o %s -j MASQUERADE
  iptables -C FORWARD -s $net -j ACCEPT 2>/dev/null || \\
    iptables -A FORWARD -s $net -j ACCEPT
  iptables -C FORWARD -d $net -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || \\
    iptables -A FORWARD -d $net -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
done
""" % (iface, iface), 0o755)
    write("/etc/systemd/system/illumoria-ovpn-nat.service", """[Unit]
Description=Illumoria OpenVPN NAT
After=network.target
[Service]
Type=oneshot
ExecStart=%s
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
""" % nat)
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "--now", "illumoria-ovpn-nat"])
    if mode in ("udp", "both"):
        unit("illumoria-openvpn-udp", "Illumoria OpenVPN UDP",
             "%s --config %s/server-udp.conf" % (shutil.which("openvpn") or "/usr/sbin/openvpn", d))
    else:
        remove_unit("illumoria-openvpn-udp")
    if mode in ("tcp", "both"):
        unit("illumoria-openvpn-tcp", "Illumoria OpenVPN TCP",
             "%s --config %s/server-tcp.conf" % (shutil.which("openvpn") or "/usr/sbin/openvpn", d))
    else:
        remove_unit("illumoria-openvpn-tcp")
    _write_marker("openvpn/mode", mode)
    # enable --now does not restart an already-running unit, so a
    # reinstall/migration (e.g. tls-crypt) must restart explicitly or
    # the old config keeps serving.
    for proto in ("udp", "tcp"):
        if mode in (proto, "both"):
            run(["systemctl", "restart", "illumoria-openvpn-" + proto])
    # Client .ovpn: single file with <connection> block(s) for the
    # installed mode (UDP only by default), plus
    # legacy per-proto files. All embed the tls-crypt key -> 600.
    ca = open(os.path.join(pki, "ca.crt")).read()
    tls_key = open(tls_crypt).read()
    write(os.path.join(d, "client.ovpn"),
          openvpn_client_config(DOMAIN, udp_port, tcp_port, ca, tls_key,
                                mode), 0o600)
    for proto in ("udp", "tcp"):
        write(os.path.join(d, "client-%s.ovpn" % proto),
              openvpn_client_config(DOMAIN, udp_port, tcp_port, ca,
                                    tls_key, proto), 0o600)
    what = {"udp": "OpenVPN UDP %d" % udp_port,
            "tcp": "OpenVPN TCP %d" % tcp_port,
            "both": "OpenVPN UDP %d + TCP %d" % (udp_port, tcp_port)}[mode]
    return ("%s, tls-crypt + AES-256-GCM, PAM username/password auth, "
            "client file %s/client.ovpn (mode %s, keep secret)"
            % (what, d, mode))

def uninstall_openvpn():
    remove_unit("illumoria-openvpn-udp")
    remove_unit("illumoria-openvpn-tcp")
    remove_unit("illumoria-ovpn-nat")
    removed = cleanup_openvpn_iptables()
    return ("OpenVPN stopped, %d iptables NAT/FORWARD rule(s) removed "
            "(PKI/config kept in %s/openvpn)" % (removed, BASE))

# ------------------------------------------------------- panels x-ui/3x-ui
# Clean install from the official release tarball only — never the
# upstream install script (reference ran it: a 955M system update filled the
# disk, then it still claimed SUCCESS). Random port + credentials,
# stored root-only. The two panels share /usr/local/x-ui and the
# x-ui.service unit, so installing one while the other exists is
# refused before anything is downloaded or changed.
_PANEL_REPOS = {"x-ui": "alireza0/x-ui", "3x-ui": "MHSanaei/3x-ui"}
_PANEL_LABELS = {"x-ui": "X-UI", "3x-ui": "3X-UI"}

def _panel_creds(name):
    env_path = panel_env_path(name)
    if os.path.exists(env_path):
        vals = dict(l.split("=", 1) for l in open(env_path).read().splitlines()
                    if "=" in l)
        return env_path, vals["PORT"], vals["PATH"], vals["USER"], vals["PASS"]
    alphabet = string.ascii_letters + string.digits
    port = str(secrets.randbelow(20000) + 20000)
    path = "".join(secrets.choice(string.ascii_lowercase + string.digits)
                   for _ in range(16))
    user = "admin" + "".join(secrets.choice(string.ascii_lowercase + string.digits)
                             for _ in range(6))
    password = "".join(secrets.choice(alphabet) for _ in range(20))
    write(env_path, "PORT=%s\nPATH=%s\nUSER=%s\nPASS=%s\n"
          % (port, path, user, password), 0o600)
    return env_path, port, path, user, password

def _install_panel(name, version=None):
    import json, urllib.request
    conflict = panel_conflict(name)
    if conflict:
        raise RuntimeError(conflict)
    if not os.path.exists("/usr/local/x-ui/x-ui"):
        import platform
        arch = {"x86_64": "amd64", "aarch64": "arm64",
                "arm64": "arm64"}.get(platform.machine(), "amd64")
        if version and version != "latest":
            tag = version if version.startswith("v") else "v" + version
            url = ("https://api.github.com/repos/%s/releases/tags/%s"
                   % (_PANEL_REPOS[name], tag))
        else:
            url = ("https://api.github.com/repos/%s/releases/latest"
                   % _PANEL_REPOS[name])
        req = urllib.request.Request(
            url, headers={"User-Agent": "illumoria-manager"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rel = json.load(r)
        tag = rel["tag_name"]
        asset = next((a["browser_download_url"] for a in rel.get("assets", [])
                      if ("linux-" + arch) in a["name"]
                      and a["name"].endswith(".tar.gz")), None)
        if not asset:
            raise RuntimeError("FAILED: no linux-%s tarball in %s "
                               "release %s" % (arch, _PANEL_REPOS[name], tag))
        tarball = "/tmp/x-ui.tar.gz"
        run(["curl", "-fL", "-o", tarball, asset])
        run(["tar", "-xzf", tarball, "-C", "/usr/local/"])
        os.remove(tarball)
        run(["chmod", "+x", "/usr/local/x-ui/x-ui"], check=False)
        for f in os.listdir("/usr/local/x-ui/bin"):
            if f.startswith("xray-linux-"):
                run(["chmod", "+x", "/usr/local/x-ui/bin/" + f], check=False)
    env_path, port, path, user, password = _panel_creds(name)
    r = subprocess.run(["/usr/local/x-ui/x-ui", "setting", "-port", port,
                        "-username", user, "-password", password,
                        "-webBasePath", path],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    if r.returncode != 0:
        raise RuntimeError("FAILED: %s setting command failed: %s"
                           % (_PANEL_LABELS[name], r.stdout.strip()[-500:]))
    write(BASE + "/panel.json", json.dumps({"kind": name}) + "\n", 0o600)
    unit("x-ui", "%s Panel" % _PANEL_LABELS[name], "/usr/local/x-ui/x-ui",
         extra="WorkingDirectory=/usr/local/x-ui\n")
    return ("%s panel on port %s, path /%s/ ; credentials in %s (root-only, "
            "cat it on the server)"
            % (_PANEL_LABELS[name], port, path, env_path))

def install_xui_panel(version=None):
    return _install_panel("x-ui", version)

def install_3xui(version=None):
    return _install_panel("3x-ui", version)

def _uninstall_panel(name):
    if panel_kind() != name:
        return ("ℹ️ %s panel is not installed, nothing to do"
                % _PANEL_LABELS[name])
    remove_unit("x-ui")
    if os.path.isdir("/usr/local/x-ui"):
        shutil.rmtree("/usr/local/x-ui")
    try:
        os.remove(BASE + "/panel.json")
    except OSError:
        pass
    msg = ("%s removed (credentials file kept in %s)"
           % (_PANEL_LABELS[name], panel_env_path(name)))
    if os.path.exists("/usr/bin/x-ui"):
        msg += ("\n⚠️ leftover /usr/bin/x-ui exists (not created by "
                "Illumoria Manager — remove manually if unwanted)")
    return msg

def uninstall_xui_panel():
    return _uninstall_panel("x-ui")

def uninstall_3xui():
    return _uninstall_panel("3x-ui")

# ------------------------------------------------- zivpn / hcr / psiphon
def install_zivpn(passwords=None, dnat=False, engine="equivalent",
                  official_confirm=False):
    if _require_official("zivpn", engine, official_confirm):
        return _install_zivpn_official(dnat=dnat)
    _busy_guard(5667, "udp", own_unit="illumoria-zivpn",
                own_port=5667, label="ZiVPN port")
    cleaned = _stop_for_switch("zivpn", "illumoria-zivpn")
    unit("illumoria-zivpn", "Illumoria ZiVPN-equivalent UDP tunnel",
         "/usr/bin/python3 %s/servers/udp_relay.py 5667 ILLU-ZI1" % OPT)
    msg = ("ZiVPN-equivalent UDP tunnel on 5667/udp, auth handshake "
           "'ILLU-ZI1 <user> <pass>' -> SSH. Official ZiVPN app will NOT "
           "connect (closed Hysteria-1-derived protocol, no public spec).")
    if cleaned:
        msg += ("\nOfficial binary artifacts removed (switched to "
                "equivalent): " + ", ".join(cleaned))
    if passwords is not None:
        msg += "\n" + set_shared_passwords("ILLU-ZI1", passwords)
        if passwords:
            msg += " (handshake user 'zi' + shared password)"
    dnat_remove("zivpn")
    if dnat:
        busy = [p for p, proto in listening() if proto == "udp"]
        n = dnat_apply("zivpn", 5667,
                       exclude=official.zivpn_dnat_excludes(busy),
                       lo=6000, hi=19999)
        msg += "\nDNAT ON: %d rule(s), UDP 6000-50000 -> 5667" % n
    return msg

def _zivpn_meta_path(base=None):
    return os.path.join(base or BASE, "zivpn", "users-meta.json")

def zivpn_official_password(username, base=None):
    """Per-user official ZiVPN password from root-only meta, or None."""
    import json
    try:
        meta = json.load(open(_zivpn_meta_path(base)))
        return (meta.get(username) or {}).get("password")
    except Exception:
        return None

def _write_zivpn_official_config():
    """Sync per-user passwords from manager users -> config.json+meta.

    Returns (meta, passwords, changed). Eligible = not locked, not
    expired, quota not exceeded (meta keeps expiry/quota snapshot)."""
    import json
    from . import db
    d = _official_dir("zivpn")
    _prepare_official_dir("zivpn")
    try:
        existing = json.load(open(_zivpn_meta_path()))
    except Exception:
        existing = {}
    meta, passwords, changed = official.sync_zivpn_meta(
        db.list_users(), existing, int(time.time()))
    cert, key = _copy_official_cert("zivpn")
    user = _OFFICIAL_USERS["zivpn"]
    write(os.path.join(d, "config.json"),
          json.dumps(official.zivpn_config(passwords, cert, key),
                     indent=2) + "\n", 0o600)
    _chown(os.path.join(d, "config.json"), user, 0o600)
    write(_zivpn_meta_path(), json.dumps(meta, indent=2) + "\n", 0o600)
    return meta, passwords, changed

def sync_zivpn_official():
    """Checker hook: re-sync ZiVPN passwords, restart on change only.

    Locked/expired/quota-exceeded users lose access within one checker
    cycle. No-op unless official ZiVPN is installed."""
    if engine("zivpn") != "official" or not _unit_file("illumoria-zivpn"):
        return False
    _meta, _passwords, changed = _write_zivpn_official_config()
    if changed and service_active("illumoria-zivpn"):
        run(["systemctl", "restart", "illumoria-zivpn"], check=False)
    return changed

def _install_zivpn_official(dnat=False):
    _busy_guard(5667, "udp", own_unit="illumoria-zivpn",
                own_port=5667, label="ZiVPN port")
    d = _official_dir("zivpn")
    binary = _official_binary("zivpn")
    sha = official.download_verified("zivpn", binary)
    user = _OFFICIAL_USERS["zivpn"]
    _ensure_system_user(user, d)
    _prepare_official_dir("zivpn")
    meta, passwords, _changed = _write_zivpn_official_config()
    _write_marker("zivpn/engine", "official")
    busy_udp = [p for p, proto in listening() if proto == "udp"]
    excludes = official.zivpn_dnat_excludes(busy_udp)
    ranges = _dnat_ranges(excludes, 6000, 50000) if dnat else []
    extra = _official_unit_extra("zivpn", ranges, 5667)
    dnat_remove("zivpn")
    unit("illumoria-zivpn", "ZiVPN (official binary)",
         "%s server -c %s" % (binary, os.path.join(d, "config.json")),
         extra=extra)
    real = [k for k in meta if not k.startswith("_")]
    msg = ("Official ZiVPN binary on 5667/udp (obfs zivpn, self-signed "
           "cert, unprivileged user %s, SHA256 %s verified). "
           "Per-user random passwords synced for %d manager user(s)%s; "
           "locked/expired/quota-exceeded users are removed by the "
           "checker (restart on change). Attribution: contact@zivpn.com. "
           "Closed third-party binary, no license — opt-in confirmed."
           % (user, sha[:16] + "...", len(real),
              "" if real else " (placeholder only until a user exists)"))
    if dnat:
        msg += ("\nDNAT ON (manager-owned, persisted via systemd): "
                "%d rule(s), UDP 6000-50000%s -> 5667"
                % (len(ranges),
                   (" except busy " + ",".join(str(p) for p in excludes))
                   if excludes else ""))
    else:
        msg += "\nDNAT OFF: clients must use port 5667 directly."
    return msg

def uninstall_zivpn():
    was_official = engine("zivpn") == "official"
    remove_unit("illumoria-zivpn")
    n = dnat_remove("zivpn")
    cleaned = _cleanup_official("zivpn")
    label = "Official ZiVPN" if was_official else "ZiVPN-equivalent"
    msg = "%s removed, %d DNAT rule(s) removed" % (label, n)
    if cleaned:
        msg += "; removed " + ", ".join(cleaned)
    return msg

def install_hcr(tls=False, port=None, engine="equivalent",
                official_confirm=False):
    """single-screen TLS on/off (Channel404 parity: default port
    8080, TLS OFF). DT Proxy also defaults to 8080, so installing
    HCR while DT Proxy holds 8080 fails honestly via the busy-port
    guard instead of claiming SUCCESS on a dead listener.
    engine='official' downloads the closed HCR binary instead
    (transport auto + self-signed cert, finite connection caps)."""
    if _require_official("hcr", engine, official_confirm):
        return _install_hcr_official(port=port)
    port = _check_port(port or hcr_port(), "HCR port")
    hint = ("DT Proxy also defaults to 8080 — stop DT Proxy or pick "
            "another HCR port." if port == 8080 else "")
    _busy_guard(port, "tcp", own_unit="illumoria-hcr",
                own_port=_marker_port_or_none("hcr/port"),
                label="HCR port", hint=hint)
    cleaned = _stop_for_switch("hcr", "illumoria-hcr")
    _write_marker("hcr/port", str(port))
    _write_marker("hcr/engine", "equivalent")
    if tls:
        cert, key = tls_cert("hcr")
        unit("illumoria-hcr", "Illumoria HCR-equivalent TLS tunnel",
             "/usr/bin/python3 %s/servers/hcr_tls.py %d %s %s" % (OPT, port, cert, key))
        _write_marker("hcr/mode", "tls")
        msg = ("HCR-equivalent TLS tunnel on %d/tcp -> SSH 22 (%s cert, SNI %s). "
               "Official HCR clients will NOT connect (proprietary framed "
               "protocol, no public spec); use SSH+SSL/stunnel mode."
               % (port, "Let's Encrypt" if le_cert() else "self-signed", DOMAIN))
    else:
        unit("illumoria-hcr", "Illumoria HCR-equivalent plain tunnel",
             "/usr/bin/python3 %s/servers/hcr_tls.py %d none none" % (OPT, port))
        _write_marker("hcr/mode", "plain")
        msg = ("HCR-equivalent plain (no TLS) tunnel on %d/tcp -> SSH 22. "
               % port +
               "Official HCR clients will NOT connect (proprietary framed "
               "protocol, no public spec); use SSH direct/payload mode.")
    if cleaned:
        msg += ("\nOfficial binary artifacts removed (switched to "
                "equivalent): " + ", ".join(cleaned))
    return msg

def _install_hcr_official(port=None):
    port = _check_port(port or hcr_port(), "HCR port")
    hint = ("DT Proxy also defaults to 8080 — stop DT Proxy or pick "
            "another HCR port." if port == 8080 else "")
    _busy_guard(port, "tcp", own_unit="illumoria-hcr",
                own_port=_marker_port_or_none("hcr/port"),
                label="HCR port", hint=hint)
    d = _official_dir("hcr")
    binary = _official_binary("hcr")
    sha = official.download_verified("hcr", binary)
    user = _OFFICIAL_USERS["hcr"]
    _ensure_system_user(user, d)
    _prepare_official_dir("hcr")
    cert, key = _copy_official_cert("hcr")
    _write_marker("hcr/port", str(port))
    _write_marker("hcr/engine", "official")
    _write_marker("hcr/mode", "official")
    argv = official.hcr_args(binary, port, cert, key)
    unit("illumoria-hcr", "HCR Server (official binary)",
         " ".join(argv), extra=_official_unit_extra("hcr"))
    return ("Official HCR binary on %d/tcp -> SSH 22 (transport auto "
            "TLS+plain, self-signed cert SNI %s, unprivileged user %s, "
            "caps connections=512 sessions=64 per-ip=8, SHA256 %s "
            "verified). No auth in binary — SSH auth behind it. "
            "Provenance: user-supplied third-party installer repo, not "
            "a verified original release. Closed binary, no license — "
            "opt-in confirmed."
            % (port, DOMAIN, user, sha[:16] + "..."))

def uninstall_hcr():
    was_official = engine("hcr") == "official"
    remove_unit("illumoria-hcr")
    if was_official:
        cleaned = _cleanup_official("hcr")
    else:
        # Equivalent uninstall keeps port/mode/cert markers for
        # reinstall (pre-official behaviour); drop engine marker only.
        cleaned = []
        marker = os.path.join(BASE, "hcr", "engine")
        if os.path.exists(marker):
            os.remove(marker)
            cleaned.append("hcr/engine")
    label = "Official HCR" if was_official else "HCR-equivalent"
    msg = label + " removed"
    if cleaned:
        msg += "; removed " + ", ".join(cleaned)
    return msg

def _psiphond_compatible(binary):
    """(ok, detail): can this psiphond binary actually execute here?
    Catches the Alma/glibc failure (prebuilt binary needing a newer
    GLIBC than the system has) instead of claiming false SUCCESS.
    Our own source build is static (CGO_ENABLED=0), so it runs anywhere."""
    if not os.path.exists(binary):
        return False, "psiphond binary missing"
    try:
        r = subprocess.run([binary], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=15)
        out = (r.stdout or "") + (r.stderr or "")
    except OSError as e:
        return False, "psiphond cannot execute on this system: %s" % e
    except Exception as e:
        return False, "psiphond check failed: %s" % e
    if "GLIBC" in out and "not found" in out:
        m = re.search(r"version `(GLIBC_[0-9.]+)' not found", out)
        need = m.group(1) if m else "a newer GLIBC"
        have = ""
        try:
            have = subprocess.run(["ldd", "--version"], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,
                                  universal_newlines=True,
                                  timeout=5).stdout.splitlines()[0]
        except Exception:
            pass
        return False, ("psiphond requires %s but this system has %s — "
                       "binary is incompatible (common on AlmaLinux 8 "
                       "with prebuilt binaries)" % (need, have or "older glibc"))
    if "error while loading shared libraries" in out:
        return False, "psiphond cannot load shared libraries: %s" % out.strip()[:200]
    return True, "psiphond executes on this system"

def _build_psiphond(binary):
    apt_install("golang-go", "git")
    src = "/tmp/psiphon-src"
    if os.path.exists(src):
        shutil.rmtree(src)
    run(["git", "clone", "--depth", "1",
         "https://github.com/Psiphon-Labs/psiphon-tunnel-core.git", src])
    env = dict(os.environ, GOPATH="/tmp/gopath", GOCACHE="/tmp/gocache",
               GOFLAGS="-mod=mod", CGO_ENABLED="0")
    try:
        run(["go", "build", "-o", binary + ".new", "./Server"],
            cwd=src, env=env)
        os.chmod(binary + ".new", 0o755)
        os.replace(binary + ".new", binary)
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree("/tmp/gopath", ignore_errors=True)
        shutil.rmtree("/tmp/gocache", ignore_errors=True)

def _psiphon_entry_with_region(entry_hex, location):
    """Server entry hex with region set/removed in the entry JSON.
    psiphond generate has no -region flag; region lives in the entry
    (config derives it from OwnEncodedServerEntries)."""
    import json
    decoded = bytes.fromhex(entry_hex.strip()).decode()
    prefix, _, payload = decoded.rpartition(" {")
    entry = json.loads("{" + payload)
    if location:
        entry["region"] = location
    else:
        entry.pop("region", None)
    text = prefix + " " + json.dumps(entry, separators=(",", ":"),
                                     sort_keys=True)
    return text.encode().hex()

def _psiphon_current(d):
    """(ports {proto: port}, region) from existing config/entry, or
    (None, None) if no usable config."""
    import json
    try:
        cfg = json.load(open(os.path.join(d, "psiphond.config")))
        ports = {k: int(v) for k, v in cfg.get("TunnelProtocolPorts", {}).items()}
        region = None
        raw = open(os.path.join(d, "server-entry.dat")).read().strip()
        decoded = bytes.fromhex(raw).decode()
        entry = json.loads(decoded[decoded.index("{"):])
        region = entry.get("region")
        return ports, region
    except Exception:
        return None, None

_PSIPHON_FILES = ("psiphond.config", "psiphond-osl.config",
                  "psiphond-tactics.config", "psiphond-traffic-rules.config",
                  "server-entry.dat")

def install_psiphon(ossh_port=None, ssh_port=None, quic_port=None,
                    tls_port=None, location=None):
    """Real Psiphon multi-protocol: OSSH/SSH/QUIC-OSSH/TLS-OSSH via
    official open-source psiphond. Ports None = reference defaults
    (8443/2222/8444/8445), 0 = disable that protocol. Busy ports held
    by other services are refused (never killed). Reinstall with new
    ports/location backs up the old config/entry first and rolls back
    if the new config does not verify."""
    import json
    binary = "/usr/local/bin/psiphond"
    d = os.path.join(BASE, "psiphon")
    os.makedirs(d, exist_ok=True)
    desired = validate_psiphon_ports({
        "ossh": 8443 if ossh_port is None else ossh_port,
        "ssh": 2222 if ssh_port is None else ssh_port,
        "quic": 8444 if quic_port is None else quic_port,
        "tls": 8445 if tls_port is None else tls_port})
    detected = detect_server_country()
    if location is None:
        # Default label = actual server country (region is label only;
        # exit IP is this server either way). Fallback SG if unknown.
        location = detected or "SG"
    location = str(location).strip().upper()
    if location in ("", "NONE"):
        location = None
    elif not re.match(r"^[A-Z]{2}$", location):
        raise ValueError("Psiphon location must be a 2-letter country "
                         "code or 'none'")
    # Busy-port guard: refuse ports held by anything except our psiphond.
    conflicts = []
    for key, label, _proto, transport, _default in PSIPHON_PROTOCOLS:
        if key in desired:
            holder = port_holder(desired[key], transport)
            if holder and holder != "psiphond":
                conflicts.append("%s %d/%s is already used by %s"
                                 % (label, desired[key], transport, holder))
    if conflicts:
        raise RuntimeError(
            "FAILED: " + "; ".join(conflicts) + ". Choose a different "
            "port or 0 to disable that protocol. Nothing was changed "
            "and no service was stopped.")
    # Binary: build static from official source if missing/incompatible.
    ok, detail = _psiphond_compatible(binary)
    if not ok:
        if os.path.exists(binary):
            print("⚠️ Existing psiphond is incompatible (%s). Rebuilding "
                  "static binary from official source..." % detail)
        _build_psiphond(binary)
        ok, detail = _psiphond_compatible(binary)
        if not ok:
            raise RuntimeError("FAILED: %s. Psiphon was NOT installed; "
                               "no SUCCESS claimed." % detail)
    desired_proto = {proto: desired[key]
                     for key, _l, proto, _t, _d in PSIPHON_PROTOCOLS
                     if key in desired}
    current_proto, current_region = _psiphon_current(d)
    notes = []
    if current_proto == desired_proto and current_region == location:
        notes.append("existing config/entry kept (ports/location unchanged)")
    else:
        # Backup old config/entry/markers before regenerating.
        backup_dir = None
        if current_proto is not None or os.path.exists(
                os.path.join(d, "server-entry.dat")):
            backup_dir = os.path.join(
                d, "backup-" + time.strftime("%Y%m%d%H%M%S"))
            os.makedirs(backup_dir, exist_ok=True)
            for f in _PSIPHON_FILES + tuple(
                    "%s-port" % k for k, *_ in PSIPHON_PROTOCOLS) + \
                    ("location",):
                p = os.path.join(d, f)
                if os.path.exists(p):
                    shutil.copy2(p, os.path.join(backup_dir, f))
            os.chmod(backup_dir, 0o700)
            notes.append("old config/entry backed up to %s" % backup_dir)
        # Generate into a temp dir first; only swap in on success.
        tmp = os.path.join(d, ".generate-tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            ip = subprocess.run(
                ["curl", "-s", "--max-time", "10", "https://api.ipify.org"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True).stdout.strip()
            if not re.match(r"^\d+\.\d+\.\d+\.\d+$", ip or ""):
                raise RuntimeError(
                    "FAILED: could not detect public IP for Psiphon "
                    "server entry (got %r); nothing was changed" % ip)
            cmd = [binary, "-ipaddress", ip,
                   "-logFilename", os.path.join(d, "psiphond.log")]
            for key, _l, proto, _t, _d in PSIPHON_PROTOCOLS:
                if key in desired:
                    cmd += ["-protocol", "%s:%d" % (proto, desired[key])]
            cmd.append("generate")
            run(cmd, cwd=tmp)
            # Inject region into entry + config's own encoded entries.
            entry_hex = open(os.path.join(
                tmp, "server-entry.dat")).read().strip()
            entry_hex = _psiphon_entry_with_region(entry_hex, location)
            with open(os.path.join(tmp, "server-entry.dat"), "w") as f:
                f.write(entry_hex)
            os.chmod(os.path.join(tmp, "server-entry.dat"), 0o600)
            cfg_path = os.path.join(tmp, "psiphond.config")
            cfg = json.load(open(cfg_path))
            own = cfg.get("OwnEncodedServerEntries") or {}
            if isinstance(own, dict):  # tag -> encoded entry
                cfg["OwnEncodedServerEntries"] = {
                    tag: _psiphon_entry_with_region(e, location)
                    for tag, e in own.items()}
            elif isinstance(own, list):
                cfg["OwnEncodedServerEntries"] = [
                    _psiphon_entry_with_region(e, location) for e in own]
            with open(cfg_path, "w") as f:
                json.dump(cfg, f)
            os.chmod(cfg_path, 0o600)
            # Swap in, write markers, restart, verify; rollback on failure.
            was_active = service_active("illumoria-psiphon")
            if was_active:
                run(["systemctl", "stop", "illumoria-psiphon"], check=False)
            for f in _PSIPHON_FILES:
                src_f = os.path.join(tmp, f)
                if os.path.exists(src_f):
                    os.replace(src_f, os.path.join(d, f))
                    os.chmod(os.path.join(d, f), 0o600)
            for key, _l, _p, _t, _d in PSIPHON_PROTOCOLS:
                _write_marker("psiphon/%s-port" % key,
                              str(desired.get(key, 0)))
            _write_marker("psiphon/location", location or "none")
            unit("illumoria-psiphon", "Illumoria Psiphon server",
                 "%s run" % binary, extra="WorkingDirectory=%s\n" % d)
            run(["systemctl", "restart", "illumoria-psiphon"], check=False)
            ok, vdetail = verify_installed("psiphon", timeout=12)
            if not ok:
                # Roll back to the backed-up config/entry.
                if backup_dir:
                    run(["systemctl", "stop", "illumoria-psiphon"],
                        check=False)
                    for f in _PSIPHON_FILES:
                        p = os.path.join(backup_dir, f)
                        if os.path.exists(p):
                            shutil.copy2(p, os.path.join(d, f))
                    for key, _l, _p, _t, _d in PSIPHON_PROTOCOLS:
                        p = os.path.join(backup_dir, "%s-port" % key)
                        if os.path.exists(p):
                            shutil.copy2(p, os.path.join(d, "%s-port" % key))
                        elif os.path.exists(os.path.join(d, "%s-port" % key)):
                            os.remove(os.path.join(d, "%s-port" % key))
                    loc_p = os.path.join(backup_dir, "location")
                    if os.path.exists(loc_p):
                        shutil.copy2(loc_p, os.path.join(d, "location"))
                    run(["systemctl", "restart", "illumoria-psiphon"],
                        check=False)
                    raise RuntimeError(
                        "FAILED: new Psiphon config did not verify (%s); "
                        "rolled back to previous config/entry in %s"
                        % (vdetail, backup_dir))
                raise RuntimeError(
                    "FAILED: Psiphon did not verify (%s). No SUCCESS "
                    "claimed. Log tail:\n%s"
                    % (vdetail, _log_tail("illumoria-psiphon")))
            notes.append("verified listening: " + vdetail)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if current_proto == desired_proto and current_region == location:
        for key, _l, _p, _t, _d in PSIPHON_PROTOCOLS:
            _write_marker("psiphon/%s-port" % key, str(desired.get(key, 0)))
        _write_marker("psiphon/location", location or "none")
        unit("illumoria-psiphon", "Illumoria Psiphon server",
             "%s run" % binary, extra="WorkingDirectory=%s\n" % d)
    warn = ""
    if location and detected and location != detected:
        warn = "\n" + psiphon_region_warning(location, detected)
    return ("Psiphon %s, region label %s, exit country %s (official "
            "open-source psiphond). %s. "
            "%s Client needs the server entry: cat %s/server-entry.dat "
            "into TargetServerEntry of a tunnel-core client config.%s"
            % (psiphon_ports_display(), location or "none",
               detected or "unknown",
               "; ".join(notes), firewall_note(), d, warn))

def uninstall_psiphon():
    remove_unit("illumoria-psiphon")
    return "Psiphon stopped (config/keys kept in %s/psiphon)" % BASE

# ---------------------------------------------------------------- dt proxy
def install_dt_proxy():
    _busy_guard(8080, "tcp", own_unit="illumoria-dt-proxy",
                own_port=8080, label="DT Proxy port",
                hint="HCR also defaults to 8080 — stop HCR or move it "
                     "to another port.")
    unit("illumoria-dt-proxy", "Illumoria DT Proxy-equivalent (payload -> SSH)",
         "/usr/bin/python3 %s/servers/dt_proxy.py 8080" % OPT)
    msg = ("DT Proxy-equivalent on 8080/tcp: HTTP payload (101) / CONNECT / "
           "plain SSH -> SSH 22. Official DTunnel app in DTunnel-protocol "
           "mode will NOT connect (proprietary protocol); SSH+payload mode will.\n"
           + official.DTUNNEL_NOTE)
    for warning in official.dtunnel_defensive_warnings():
        msg += "\n" + warning
    return msg

def uninstall_dt_proxy():
    remove_unit("illumoria-dt-proxy")
    return "DT Proxy-equivalent removed"

# ------------------------------------------------------- ovpn payload proxy
def install_ovpn_payload(port=None):
    """OpenVPN Payload Proxy (default 2053): HTTP payload/CONNECT
    proxy -> OpenVPN TCP (1194 if TCP OpenVPN is on 1194, else the
    OpenVPN TCP marker, 7505 default). Custom port via prompt;
    busy-port guard fails honestly before changing anything."""
    port = _check_port(port or ovpn_payload_port(),
                       "OpenVPN Payload Proxy port")
    _busy_guard(port, "tcp", own_unit="illumoria-ovpn-payload",
                own_port=_marker_port_or_none("ovpn-payload/port"),
                label="OpenVPN Payload Proxy port")
    # Recompute target from current OpenVPN state (ignore stale
    # recorded target on reinstall).
    tcp_marker = _marker_port_or_none("openvpn/tcp-port")
    if tcp_marker:
        target = tcp_marker
    elif (1194, "tcp") in listening():
        target = 1194
    else:
        target = 7505
    _write_marker("ovpn-payload/port", str(port))
    _write_marker("ovpn-payload/target-port", str(target))
    unit("illumoria-ovpn-payload",
         "Illumoria OpenVPN Payload Proxy (payload -> OpenVPN TCP)",
         "/usr/bin/python3 %s/servers/ovpn_payload_proxy.py %d "
         "127.0.0.1 %d" % (OPT, port, target))
    msg = ("OpenVPN Payload Proxy on %d/tcp: HTTP payload (101) / "
           "CONNECT / direct TCP -> OpenVPN TCP 127.0.0.1:%d. "
           "Payload: GET / HTTP/1.1[crlf]Host: %s[crlf]Upgrade: "
           "websocket[crlf][crlf] port %d, then OpenVPN TCP stream."
           % (port, target, DOMAIN, port))
    if (target, "tcp") not in listening():
        msg += ("\n⚠️ OpenVPN TCP %d is NOT listening yet (mode=%s) "
                "— payload clients will fail until OpenVPN is "
                "installed with TCP or Both selected."
                % (target, openvpn_mode()))
    return msg

def uninstall_ovpn_payload():
    remove_unit("illumoria-ovpn-payload")
    return "OpenVPN Payload Proxy removed (port markers kept)"

INSTALLERS = {
    "badvpn": install_badvpn, "udp-custom": install_udp_custom,
    "ssl-tunnel": install_ssl_tunnel, "dnstt": install_dnstt,
    "ws-proxy": install_ws_proxy, "nginx": install_nginx,
    "openvpn": install_openvpn, "x-ui": install_xui_panel,
    "3x-ui": install_3xui,
    "zivpn": install_zivpn, "hcr": install_hcr, "psiphon": install_psiphon,
    "dt-proxy": install_dt_proxy, "ovpn-payload": install_ovpn_payload,
    "letsencrypt": install_letsencrypt,
}
UNINSTALLERS = {
    "badvpn": uninstall_badvpn, "udp-custom": uninstall_udp_custom,
    "ssl-tunnel": uninstall_ssl_tunnel, "dnstt": uninstall_dnstt,
    "ws-proxy": uninstall_ws_proxy, "nginx": uninstall_nginx,
    "openvpn": uninstall_openvpn, "x-ui": uninstall_xui_panel,
    "3x-ui": uninstall_3xui,
    "zivpn": uninstall_zivpn, "hcr": uninstall_hcr, "psiphon": uninstall_psiphon,
    "dt-proxy": uninstall_dt_proxy,
    "ovpn-payload": uninstall_ovpn_payload,
}
PLACEHOLDER_INFO = {}

def install(name, **opts):
    """Disk pre-check -> install -> verify port/service before SUCCESS.
    opts: ws-proxy/openvpn mode=..., hcr tls=True/False (default
    False), ovpn-payload/nginx port=...; udp-custom/zivpn/hcr
    engine=official|equivalent + official_confirm=True (explicit
    opt-in for the closed third-party binary)."""
    if name in PLACEHOLDERS:
        return PLACEHOLDER_INFO[name]
    if name not in INSTALLERS:
        raise ValueError("unknown protocol: " + name)
    if name != "letsencrypt":
        check_disk(name)
    msg = INSTALLERS[name](**opts)
    if name == "letsencrypt":
        return msg
    ok, detail = verify_installed(name)
    if not ok:
        unit_name = _verify_targets(name)[0][0]
        raise RuntimeError(
            "FAILED: %s install did not verify (%s). No SUCCESS claimed. "
            "Log tail (%s):\n%s" % (name, detail, unit_name,
                                    _log_tail(unit_name)))
    return msg + "\n✅ Verified: " + detail

def uninstall(name):
    """Uninstall -> verify port closed/service stopped -> report any
    leftover NAT rules referencing the port."""
    if name in PLACEHOLDERS:
        return PLACEHOLDER_INFO[name]
    if name not in UNINSTALLERS:
        raise ValueError("unknown protocol: " + name)
    if name in PANELS and panel_kind() != name:
        return UNINSTALLERS[name]()  # not-installed message, touches nothing
    targets = _verify_targets(name)
    msg = UNINSTALLERS[name]()
    ok, detail = verify_removed(name, targets=targets)
    msg += "\n%s Verified removed: %s" % ("✅" if ok else "⚠️", detail)
    leftovers = iptables_leftovers(name, targets=targets)
    if leftovers:
        msg += ("\n⚠️ iptables NAT leftover rule(s) still reference this "
                "port (not created by Illumoria Manager, left untouched):\n"
                + "\n".join("  " + l for l in leftovers))
    else:
        msg += "\n✅ iptables leftover check: clean"
    return msg

def info(name):
    row = [r for r in status() if r["name"] == name]
    if not row:
        return "unknown protocol"
    r = row[0]
    state = ("Active" if r["active"] else
             "Inactive" if r["installed"] else "Not Installed")
    lines = ["%s" % r["label"], "Ports: %s" % r["ports"],
             "Status: %s" % state,
             "Host: %s" % DOMAIN]
    if name == "dnstt":
        lines.append("NS domain: " + dnstt_ns_domain())
        lines.append("Backend: 127.0.0.1:%d (%s)" % (
            dnstt_backend_port(),
            "SSH" if dnstt_backend_port() == 22 else "custom/V2Ray"))
        if dnstt_pubkey():
            lines.append("Pubkey: " + dnstt_pubkey())
        lines.append("SlowDNS client note: Myanmar carriers block DNS UDP "
                     "to 8.8.8.8 — use a DoH resolver (e.g. Google DoH) "
                     "in the client app.")
    if name == "ws-proxy":
        lines.append("Version: %s (%s; own Python implementation)"
                     % (ws_version_label(),
                        "header target port, default"
                        if ws_version() == "v1" else "SSH only"))
        lines.append("Mode: %s (ws ports=%s, wss=%d)"
                     % (ws_mode(),
                        ",".join(str(x) for x in ws_ports()), wss_port()))
        if ws_version() == "v1":
            lines.append("Target header: x-illumoria-port: <port> "
                         "(x-channel404-port also accepted); default SSH 22")
            lines.append("Allowlist targets: %s (edit ws_target_ports in "
                         "%s/config.json, then reinstall)"
                         % (",".join(str(x) for x in ws_target_ports()), BASE))
            lines.append("Payload (SSH): GET / HTTP/1.1[crlf]Host: %s"
                         "[crlf]Upgrade: websocket[crlf][crlf]" % DOMAIN)
            lines.append("Payload (OpenVPN TCP): GET / HTTP/1.1[crlf]Host: %s"
                         "[crlf]Upgrade: websocket[crlf]x-illumoria-port: %d"
                         "[crlf][crlf]" % (DOMAIN, openvpn_tcp_port()))
    if name == "openvpn":
        lines.append("Mode: %s (default UDP only; udp=%d, tcp=%d; "
                     "TCP/Both selectable at install)"
                     % (openvpn_mode(), openvpn_udp_port(),
                        openvpn_tcp_port()))
        lines.append("Client file: %s/openvpn/client.ovpn (<connection> blocks for installed mode, tls-crypt embedded, 600)" % BASE)
        lines.append("Crypto: tls-crypt, data-ciphers " + OVPN_DATA_CIPHERS + ", auth SHA256, dh none/ecdh prime256v1")
        lines.append("Auth: managed username/password")
    if name in PANELS:
        kind = panel_kind()
        lines.append("Installed panel: %s" % (
            _PANEL_LABELS[kind] if kind else "none"))
        lines.append("Note: X-UI and 3X-UI share /usr/local/x-ui + "
                     "x-ui.service; only one can be installed at a time.")
        if r["installed"]:
            lines.append("Panel port: %s" % panel_port(name))
            lines.append("Credentials: cat %s (root only)"
                         % panel_env_path(name))
    if name in official.OFFICIAL_PROTOCOLS:
        eng = engine(name)
        lines.append("Engine: %s" % (
            "OFFICIAL binary (closed third-party, no license, "
            "downloaded at install, pinned SHA256)"
            if eng == "official" else
            "Illumoria equivalent (own implementation; official "
            "binary available at install with opt-in warning)"))
        if eng == "official":
            spec = official.SPECS[name]
            lines.append("Official source: %s (%s)" % (
                spec["label"], spec["version"]))
            lines.append("Pinned SHA256: %s" % spec["sha256"])
    if name == "udp-custom":
        if engine(name) == "official":
            lines.append("Auth: PAM SSH account (username/password); "
                         "client port range 1-65535 with manager DNAT "
                         "(busy UDP ports excluded), else 36712")
            lines.append("Runs unprivileged (%s + shadow); manager "
                         "owns DNAT rules, removed on uninstall"
                         % _OFFICIAL_USERS[name])
        else:
            lines.append("Handshake: ILLU-UDP1 <user> <pass> (own protocol; "
                         "HTTP Custom UDP Custom mode will NOT connect)")
    if name == "zivpn":
        if engine(name) == "official":
            lines.append("Auth: per-user random password (no username), "
                         "obfs zivpn, app udp server = IP/domain ONLY "
                         "(no :port), DNAT 6000-50000; "
                         "synced from manager users, checker removes "
                         "locked/expired/quota-exceeded")
            lines.append("Attribution: contact@zivpn.com")
        else:
            lines.append("Handshake: ILLU-ZI1 <user> <pass> (own equivalent; "
                         "official ZiVPN app will NOT connect)")
    if name == "hcr":
        lines.append("Port: %d (default 8080, TLS default OFF; DT "
                     "Proxy also defaults to 8080 — only one can "
                     "hold it)" % hcr_port())
        if engine(name) == "official":
            lines.append("Transport: auto (TLS+plain one port), "
                         "self-signed cert, SNI %s; no auth in binary, "
                         "SSH auth behind it; caps 512/64/8" % DOMAIN)
            lines.append("Provenance: user-supplied third-party "
                         "installer repo, not a verified original "
                         "HCR release")
        elif hcr_tls():
            lines.append("TLS: ON — SSH+SSL/stunnel mode, SNI %s (own "
                         "equivalent; official HCR clients will NOT "
                         "connect)" % DOMAIN)
        else:
            lines.append("TLS: OFF — plain tunnel, SSH direct/payload "
                         "mode (own equivalent; official HCR clients "
                         "will NOT connect)")
    if name == "dt-proxy":
        lines.append("HTTP payload/CONNECT -> SSH (own equivalent; official "
                     "DTunnel-protocol mode will NOT connect)")
        lines.append("Port 8080 is shared default with HCR — only one "
                     "of DT Proxy / HCR can hold it")
        lines.append(official.DTUNNEL_NOTE)
        lines.extend(official.dtunnel_defensive_warnings())
    if name == "ovpn-payload":
        target = ovpn_payload_target_port()
        lines.append("HTTP payload (101) / CONNECT / direct TCP -> "
                     "OpenVPN TCP 127.0.0.1:%d" % target)
        lines.append("Payload: GET / HTTP/1.1[crlf]Host: %s[crlf]"
                     "Upgrade: websocket[crlf][crlf]  port %d"
                     % (DOMAIN, ovpn_payload_port()))
        if (target, "tcp") not in listening():
            lines.append("⚠️ OpenVPN TCP %d not listening (mode=%s) "
                         "— install OpenVPN with TCP/Both first"
                         % (target, openvpn_mode()))
    if name == "psiphon":
        loc = psiphon_location()
        detected = detect_server_country()
        lines.append("Protocols: " + psiphon_ports_display())
        lines.append("Region label: %s%s" % (
            loc or "none",
            " (%s)" % country_name(loc) if loc else ""))
        lines.append("Exit country: %s%s (exit IP = this server IP)" % (
            detected or "unknown",
            " (%s)" % country_name(detected) if detected else ""))
        if loc and detected and loc != detected:
            lines.append(psiphon_region_warning(loc, detected))
        lines.append("Server entry: cat %s/psiphon/server-entry.dat" % BASE)
    if name in ("ssl-tunnel", "ws-proxy"):
        lines.append("Cert: %s" % ("Let's Encrypt" if le_cert() else "self-signed"))
    if name == "nginx":
        listen = nginx_listen_ports()
        if not installed("nginx") and not _marker_port_or_none(
                "nginx/port"):
            listen = [(nginx_port(), False), (nginx_ssl_port(), True)]
        own = [p for p, _ssl in listen]
        lines.append("Listen: %s (80 HTTP + 443 HTTPS default; "
                     "existing marker ports respected)"
                     % ", ".join("%d%s" % (p, " ssl" if ssl else "")
                                 for p, ssl in listen))
        lines.append("Cert: %s" % ("Let's Encrypt" if le_cert()
                                   else "self-signed (no LE cert)"))
        lines.append("Dynamic forward: /<port>/... -> 127.0.0.1:<port> "
                     "ANY localhost port except nginx own %s "
                     "(exposes local services publicly, 404-style)"
                     % "/".join(str(p) for p in own))
        lines.append("gRPC: %s (application/grpc -> grpc_pass)"
                     % ("supported" if nginx_grpc_supported()
                        else "not supported by this nginx build"))
        lines.append("Payload (WS via nginx): GET / HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port %d"
                     % (DOMAIN, nginx_port()))
        lines.append("Payload (SSH direct): GET /22/ HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port %d"
                     % (DOMAIN, nginx_port()))
        lines.append("Payload (SSL tunnel): GET /444/ HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port %d"
                     % (DOMAIN, nginx_port()))
        lines.append("HTTPS payload: same paths on port %d (TLS)"
                     % nginx_ssl_port())
    return "\n".join(lines)
