"""Phase 4: bulk create, edit user, client config, banner options,
Cloudflare domain auto-setup. Merges reference manager's best user features."""
import ipaddress, json, os, re, secrets, string, subprocess, time, urllib.request, urllib.error
from . import db, system, tools, users

BASE = "/etc/illumoria-manager"
BANNER_PUBLIC = "/var/lib/illumoria-manager/banner.txt"
CF_TOKEN_PATH = os.path.join(BASE, "cloudflare-token")

# ------------------------------------------------------------------ bulk
def _gen_password(n=10):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))

def bulk_create(prefix, count, days=30, quota_gb=0, conn_limit=1):
    """Create prefix1..prefixN with generated passwords.
    Returns (created_list, output_file_path, message)."""
    if not users.USERNAME_RE.match(prefix + "1"):
        return [], None, "Invalid prefix (lowercase letters, digits, _ -)"
    if not (1 <= count <= 500):
        return [], None, "Count must be 1-500"
    created, skipped = [], []
    for i in range(1, count + 1):
        username = "%s%d" % (prefix, i)
        password = _gen_password()
        ok, msg = users.create_user(username, password, days=days,
                                    quota_gb=quota_gb, conn_limit=conn_limit)
        if ok:
            created.append((username, password))
        else:
            skipped.append("%s (%s)" % (username, msg))
    path = None
    if created:
        path = "/root/illumoria-bulk-%s-%s.txt" % (
            prefix, time.strftime("%Y%m%d%H%M%S"))
        with open(path, "w") as f:
            f.write("Illumoria bulk accounts (%s) - keep private\n" % tools.load_config()["domain"])
            for username, password in created:
                f.write("%s %s\n" % (username, password))
        os.chmod(path, 0o600)
    msg = "Created %d account(s)" % len(created)
    if skipped:
        msg += "; skipped: " + ", ".join(skipped)
    if path:
        msg += "; list saved to " + path
    return created, path, msg

# ------------------------------------------------------------------ edit
def edit_user(username, password=None, days=None, quota_gb=None, conn_limit=None):
    """Change password / remaining days / quota / connection limit."""
    u = db.get_user(username)
    if not u:
        return False, "No such user"
    changes = []
    if password:
        r = users.run(["chpasswd"], input_text="%s:%s\n" % (username, password))
        if r.returncode != 0:
            return False, "chpasswd failed"
        changes.append("password")
    fields = {}
    if days is not None:
        expires = int(time.time()) + int(days) * 86400
        fields["expires_at"] = expires
        fields["trial"] = 0
        if users.system_user_exists(username):
            users.run(["usermod", "-e",
                       time.strftime("%Y-%m-%d", time.localtime(expires)), username])
        changes.append("expiry=%s" % time.strftime("%Y-%m-%d %H:%M", time.localtime(expires)))
    if quota_gb is not None:
        fields["quota_gb"] = float(quota_gb)
        changes.append("quota=%s GB" % quota_gb)
    if conn_limit is not None:
        fields["conn_limit"] = int(conn_limit)
        changes.append("conn=%s" % conn_limit)
    if fields:
        db.update_user(username, **fields)
    db.write_summary(username)
    if not changes:
        return False, "Nothing to change"
    return True, "Edited %s: %s" % (username, ", ".join(changes))

# ---------------------------------------------------------- client config
def _is_ip(host):
    try:
        ipaddress.ip_address((host or "").strip())
        return True
    except ValueError:
        return False

def _ssh_ports(listening_ports=None, ports_conf="/etc/ssh/sshd_config.d/illumoria-ports.conf"):
    """Real sshd ports: configured Port lines that are actually listening.
    Never claim a skipped/busy port (e.g. 443 held by nginx)."""
    configured = []
    try:
        for line in open(ports_conf):
            m = re.match(r"\s*Port\s+(\d+)", line)
            if m:
                configured.append(int(m.group(1)))
    except OSError:
        pass
    if listening_ports is None:
        from . import protocols
        listening_ports = protocols.listening()
    live = [p for p in configured if (p, "tcp") in listening_ports]
    if live:
        return live
    if configured and not listening_ports:
        return configured
    return [22] if (22, "tcp") in listening_ports or not listening_ports else \
        sorted(p for p, proto in listening_ports if proto == "tcp" and p in (22, 2222, 443)) or [22]

def _psiphon_entry(base=None):
    """Decoded server entry text, or None if file missing/unreadable."""
    path = os.path.join(base or BASE, "psiphon", "server-entry.dat")
    try:
        raw = open(path).read().strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        return bytes.fromhex(raw).decode()
    except Exception:
        return raw  # already decoded text

def client_config(username, password=None, save=True, status_rows=None,
                  listening_ports=None, base=None, ssh_ports=None):
    """Account config containing ONLY currently-active protocols.

    status_rows/listening_ports/ssh_ports/base are injectable for tests;
    by default live detection matches the protocol menu (service active
    AND check port listening)."""
    from . import protocols
    u = db.get_user(username)
    if not u:
        return None, "No such user"
    base = base or BASE
    domain = tools.load_config()["domain"] or "(server IP - set domain in menu [16])"
    if status_rows is None:
        status_rows = protocols.status()
    if listening_ports is None:
        listening_ports = protocols.listening()
    active = {r["name"] for r in status_rows if r.get("active")}

    def up(name, port, proto="tcp"):
        return name in active and (port, proto) in listening_ports

    if ssh_ports is None:
        ssh_ports = _ssh_ports(listening_ports)
    quota_s = "Unlimited" if not u["quota_gb"] else "%.1f GB" % u["quota_gb"]
    lines = [
        "=" * 56,
        " ILLUMORIA SSH & VPN ACCOUNT",
        "=" * 56,
        " Host        : %s" % domain,
        " Username    : %s" % username,
        " Password    : %s" % (password or "(ask admin - not stored on server)"),
        " Expiry      : %s" % system.fmt_expiry(u["expires_at"]),
        " Quota       : %s (used %s)" % (quota_s, system.fmt_bytes(u["used_bytes"])),
        " Connections : %d device(s)" % u["conn_limit"],
        "-" * 56,
        " SSH Direct  : %s port %s" % (
            domain, " / ".join(str(p) for p in ssh_ports)),
    ]
    if up("ssl-tunnel", protocols.ssl_port()):
        lines.append(" SSH + SSL   : %s port %d, SNI %s"
                     % (domain, protocols.ssl_port(), domain))
    ws_live = [x for x in protocols.ws_ports(base)
               if up("ws-proxy", x)]
    if ws_live:
        lines += [
            " SSH + WS    : %s port %s, payload:" % (
                domain, ",".join(str(x) for x in ws_live)),
            "   GET / HTTP/1.1[crlf]Host: %s[crlf]Upgrade: websocket[crlf][crlf]" % domain,
        ]
        if protocols.ws_version(base) == "v1":
            lines += [
                " OpenVPN+WS  : same WS port, payload:",
                "   GET / HTTP/1.1[crlf]Host: %s[crlf]Upgrade: websocket"
                "[crlf]x-illumoria-port: %d[crlf][crlf]"
                % (domain, protocols.openvpn_tcp_port()),
                "   (x-illumoria-port chooses local target; default SSH 22;"
                " x-channel404-port also accepted)",
            ]
    if up("ws-proxy", protocols.wss_port()):
        lines.append(" SSH + WSS   : %s port %d (TLS), SNI %s"
                     % (domain, protocols.wss_port(), domain))
    if up("dt-proxy", 8080):
        lines.append(" DT Proxy    : %s port 8080 (HTTP payload / CONNECT -> SSH)" % domain)
    # SlowDNS only with a real NS domain (never dns.<IP>) + pubkey installed
    ns_domain = protocols.dnstt_ns_domain()
    pubkey = ""
    p = os.path.join(base, "dnstt", "server.pub")
    if os.path.exists(p):
        pubkey = open(p).read().strip()
    if up("dnstt", 53, "udp") and pubkey and not _is_ip(domain) \
            and ns_domain and not _is_ip(ns_domain.replace("dns.", "", 1)):
        lines += [
            " SlowDNS     : NS %s" % ns_domain,
            "   Pubkey    : %s" % pubkey,
            "   Note      : use DoH resolver (Google/Cloudflare) if carrier blocks DNS UDP",
            "   SSH host  : %s port %d" % (domain, protocols.dnstt_backend_port()),
        ]
    ovpn = []
    if up("openvpn", protocols.openvpn_udp_port(), "udp"):
        ovpn.append("UDP %d" % protocols.openvpn_udp_port())
    if up("openvpn", protocols.openvpn_tcp_port()):
        ovpn.append("TCP %d" % protocols.openvpn_tcp_port())
    if ovpn:
        lines.append(" OpenVPN     : %s %s (client.ovpn UDP+TCP from admin)"
                     % (domain, " / ".join(ovpn)))
    if up("badvpn", 7300):
        lines.append(" BadVPN      : UDP gateway 127.0.0.1:7300 (after SSH connect)")
    if up("nginx", protocols.nginx_port()) and protocols.installed("nginx"):
        paths = " ".join("/%d/" % p for p in ssh_ports)
        lines.append(" Nginx Proxy : %s port %d, payload path %s (SSH)"
                     % (domain, protocols.nginx_port(), paths))
    if up("hcr", protocols.hcr_port()):
        if protocols.hcr_tls():
            lines.append(" HCR         : %s port %d, SSH+SSL mode, SNI %s"
                         % (domain, protocols.hcr_port(), domain))
        else:
            lines.append(" HCR         : %s port %d, plain SSH tunnel "
                         "(TLS off, no SNI)" % (domain, protocols.hcr_port()))
    if up("udp-custom", 36712, "udp"):
        lines.append(" UDP relay   : %s port 36712/udp (own ILLU-UDP1 protocol)" % domain)
    if up("zivpn", 5667, "udp"):
        lines.append(" ZiVPN       : %s port 5667/udp (own ILLU-ZI1 protocol)" % domain)
    psi_ports = protocols.psiphon_ports(base)
    psi_live = ["%s %d/%s" % (label, psi_ports[key], transport)
                for key, label, _p, transport, _d
                in protocols.PSIPHON_PROTOCOLS
                if key in psi_ports
                and up("psiphon", psi_ports[key], transport)]
    if psi_live:
        loc = protocols.psiphon_location(base)
        entry = _psiphon_entry(base)
        exit_ip = None
        if entry:
            m = re.search(r'"ipAddress"\s*:\s*"([^"]+)"', entry)
            if m:
                exit_ip = m.group(1)
        if not exit_ip and _is_ip(domain):
            exit_ip = domain
        exit_country = protocols.detect_server_country(base)
        lines.append(" Psiphon     : %s via HTTP Custom (Server entry below)"
                     % ", ".join(psi_live))
        lines.append("   Region label: %s%s" % (
            loc or "none",
            " (%s)" % protocols.country_name(loc) if loc else ""))
        lines.append("   Exit IP     : %s" % (exit_ip or domain))
        lines.append("   Exit country: %s%s" % (
            exit_country or "unknown",
            " (%s)" % protocols.country_name(exit_country)
            if exit_country else ""))
        if loc and exit_country and loc != exit_country:
            lines.append("   ⚠️ Region label ≠ exit country: app မှာ %s "
                         "ပြပေမယ့် IP စစ်ရင် %s ပဲ ထွက်ပါမယ် "
                         "(region is label/filter only)"
                         % (loc, exit_country))
        if entry:
            lines += [
                "   Server entry (keep private - do not share):",
                "   " + entry,
            ]
        else:
            lines.append("   Server entry: (missing on server - ask admin)")
    lines.append("=" * 56)
    text = "\n".join(lines) + "\n"
    path = None
    if save:
        path = "/root/illumoria-config-%s.txt" % username
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, 0o600)
    return text, path

# ---------------------------------------------------------------- banner
BANNER_STYLES = ("classic", "minimal", "boxed")

def set_banner(style=None, text=None):
    cfg = tools.load_config()
    if style is not None:
        if style not in BANNER_STYLES:
            return "Unknown banner style: %s (choose %s)" % (style, "/".join(BANNER_STYLES))
        cfg["banner_style"] = style
    if text is not None:
        cfg["banner_text"] = text[:2000]
    tools.save_config(cfg)
    # world-readable copy for the login shell (no secrets)
    os.makedirs(os.path.dirname(BANNER_PUBLIC), exist_ok=True)
    with open(BANNER_PUBLIC, "w") as f:
        f.write("style=%s\ntext=%s\n" % (
            cfg.get("banner_style", "classic"),
            cfg.get("banner_text", "").replace("\\", "\\\\")
                                     .replace("\n", "\\n")))
    os.chmod(BANNER_PUBLIC, 0o644)
    return "Banner style=%s text=%r" % (cfg.get("banner_style", "classic"),
                                         cfg.get("banner_text", ""))

def banner_status():
    cfg = tools.load_config()
    return "Banner style=%s text=%r (styles: %s)" % (
        cfg.get("banner_style", "classic"), cfg.get("banner_text", ""),
        "/".join(BANNER_STYLES))

# ------------------------------------------------------------- cloudflare
def _cf_request(token, method, path, data=None, base="https://api.cloudflare.com/client/v4"):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            raise RuntimeError("Cloudflare API HTTP %d" % e.code)

def cf_plan(domain, server_ip):
    """Records that cf_setup would create (dry-run / mock testable)."""
    return [
        {"type": "A", "name": domain, "content": server_ip, "ttl": 120, "proxied": False},
        {"type": "NS", "name": "dns." + domain, "content": domain, "ttl": 120},
    ]

def cf_setup(token, domain, server_ip, dry_run=False, request_fn=None):
    """Create A (DNS-only) + NS records idempotently. Token never logged."""
    if dry_run:
        return "DRY-RUN plan for %s -> %s: %s" % (
            domain, server_ip, json.dumps(cf_plan(domain, server_ip)))
    req = request_fn or (lambda m, p, d=None: _cf_request(token, m, p, d))
    zone_name = ".".join(domain.split(".")[-2:]) if domain.count(".") >= 2 else domain
    # find zone by trying progressively shorter suffixes
    parts = domain.split(".")
    zone = None
    for i in range(len(parts) - 1):
        cand = ".".join(parts[i:])
        r = req("GET", "/zones?name=" + cand)
        if r.get("success") and r.get("result"):
            zone = r["result"][0]
            break
    if not zone:
        raise RuntimeError("Cloudflare zone not found for " + domain)
    zid = zone["id"]
    done = []
    for rec in cf_plan(domain, server_ip):
        existing = req("GET", "/zones/%s/dns_records?type=%s&name=%s"
                       % (zid, rec["type"], rec["name"]))
        rows = existing.get("result") or []
        match = [x for x in rows if x.get("content") == rec["content"]]
        if match:
            done.append("%s %s already exists" % (rec["type"], rec["name"]))
            continue
        if rows:  # update first existing record of this type/name
            r = req("PUT", "/zones/%s/dns_records/%s" % (zid, rows[0]["id"]), rec)
            action = "updated"
        else:
            r = req("POST", "/zones/%s/dns_records" % zid, rec)
            action = "created"
        if not r.get("success"):
            raise RuntimeError("Cloudflare %s %s failed: %s"
                               % (rec["type"], rec["name"], r.get("errors")))
        done.append("%s %s %s" % (rec["type"], rec["name"], action))
    return "Cloudflare DNS for %s: %s" % (domain, "; ".join(done))

def cf_setup_full(token, domain, server_ip=None, dry_run=False):
    """Store token root-only, create DNS, set domain, issue LE cert."""
    if not server_ip:
        server_ip = subprocess.run(
            ["curl", "-s", "--max-time", "10", "https://api.ipify.org"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True).stdout.strip()
    if not server_ip:
        raise RuntimeError("Could not detect server IP; pass it explicitly")
    msg = cf_setup(token, domain, server_ip, dry_run=dry_run)
    if dry_run:
        return msg
    os.makedirs(BASE, exist_ok=True)
    with open(CF_TOKEN_PATH, "w") as f:
        f.write(token + "\n")
    os.chmod(CF_TOKEN_PATH, 0o600)
    tools.set_domain(domain)
    from . import protocols
    protocols.DOMAIN = domain
    protocols.NS_DOMAIN = "dns." + domain
    protocols.LE_DIR = "/etc/letsencrypt/live/" + domain
    cert_msg = protocols.install_letsencrypt()
    return msg + "\n" + cert_msg
