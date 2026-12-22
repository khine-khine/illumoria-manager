"""Protocol install/uninstall for Illumoria Manager (Phase 2).

Each protocol: systemd unit(s) named illumoria-*, config under
/etc/illumoria-manager/<name>/, idempotent install, reversible uninstall
(keys/PKI kept for reinstall unless noted). No third-party installers:
apt packages, official source builds (badvpn, dnstt), official 3x-ui
release tarball, and own Python servers for WS proxy / UDP relay.
"""
import os, secrets, shutil, socket, string, subprocess, sys

BASE = "/etc/illumoria-manager"
OPT = "/opt/illumoria-manager"
def _configured_domain():
    try:
        import json
        return json.load(open(BASE + "/config.json")).get("domain")
    except Exception:
        return None
DOMAIN = (os.environ.get("ILLUMORIA_DOMAIN") or _configured_domain()
          or "bgtest.illumoria.my.id")
NS_DOMAIN = os.environ.get("ILLUMORIA_NS_DOMAIN", "dns." + DOMAIN)

# name -> (label, ports display, check port, check proto, unit or None)
PROTOCOLS = [
    ("badvpn",  "BadVPN UDP Gateway (7300)", "7300/tcp", 7300, "tcp", "illumoria-badvpn"),
    ("udp-custom", "UDP Custom Relay (36712)", "36712/udp", 36712, "udp", "illumoria-udp-relay"),
    ("ssl-tunnel", "SSL Tunnel (Port 444)", "444/tcp", 444, "tcp", "illumoria-ssl-tunnel"),
    ("dnstt", "DNSTT SlowDNS (Port 53)", "53/udp", 53, "udp", "illumoria-dnstt"),
    ("ws-proxy", "Websockets Proxy (80 + WSS 8443)", "80,8443/tcp", 80, "tcp", "illumoria-ws-proxy"),
    ("nginx", "Nginx Proxy (8880)", "8880/tcp", 8880, "tcp", "nginx"),
    ("zivpn", "ZiVPN-equivalent UDP (5667)", "5667/udp", 5667, "udp", "illumoria-zivpn"),
    ("hcr", "HCR-equivalent TLS (Port 8445)", "8445/tcp", 8445, "tcp", "illumoria-hcr"),
    ("psiphon", "Psiphon Server (OSSH 8444)", "8444/tcp", 8444, "tcp", "illumoria-psiphon"),
    ("openvpn", "OpenVPN Server (UDP 1194 + TCP 7505)", "1194/udp,7505/tcp", 1194, "udp", "illumoria-openvpn-udp"),
    ("x-ui", "X-UI Panel (3x-ui)", "random/tcp", None, "tcp", "x-ui"),
    ("dt-proxy", "DT Proxy-equivalent (Port 8080)", "8080/tcp", 8080, "tcp", "illumoria-dt-proxy"),
]
PLACEHOLDERS = set()

def run(cmd, check=True, **kw):
    print("+", " ".join(cmd) if isinstance(cmd, list) else cmd, flush=True)
    r = subprocess.run(cmd, shell=isinstance(cmd, str), **kw)
    if check and r.returncode != 0:
        raise RuntimeError("command failed (%d): %s" % (r.returncode, cmd))
    return r

# Debian package name -> RHEL/Alma equivalent (Phase 4 dnf support)
DNF_MAP = {"stunnel4": "stunnel", "golang-go": "golang",
           "build-essential": "gcc gcc-c++ make", "cron": "cronie",
           "openssh-server": "openssh-server", "easy-rsa": "easy-rsa"}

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
    run(["systemctl", "enable", "--now", name])

def remove_unit(name):
    run(["systemctl", "disable", "--now", name], check=False)
    p = "/etc/systemd/system/%s.service" % name
    if os.path.exists(p):
        os.remove(p)
    run(["systemctl", "daemon-reload"], check=False)

def listening():
    ports = set()
    try:
        out = subprocess.run(["ss", "-tuln"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=10).stdout
    except Exception:
        return ports
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5 and ":" in parts[4]:
            try:
                ports.add(int(parts[4].rsplit(":", 1)[1]))
            except ValueError:
                pass
    return ports

def service_active(name):
    if not name:
        return False
    r = subprocess.run(["systemctl", "is-active", name], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return r.stdout.strip() == "active"

def status():
    ports = listening()
    rows = []
    for name, label, pdisp, port, proto, svc in PROTOCOLS:
        active = service_active(svc) if svc else False
        if name == "ws-proxy":
            active = active and 8443 in ports
        if name == "openvpn":
            active = active and service_active("illumoria-openvpn-tcp")
        rows.append({"name": name, "label": label, "ports": pdisp,
                     "active": bool(active), "placeholder": name in PLACEHOLDERS})
    return rows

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
for svc in illumoria-ssl-tunnel illumoria-wss-proxy illumoria-hcr; do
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
    return "Let's Encrypt cert for %s installed; auto-renewal + deploy hook set. %s" % (DOMAIN, out.replace("\n", " "))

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
def install_udp_custom():
    unit("illumoria-udp-relay", "Illumoria UDP-SSH relay",
         "/usr/bin/python3 %s/servers/udp_relay.py 36712" % OPT)
    return ("UDP relay on 36712/udp, auth handshake "
            "'ILLU-UDP1 <user> <pass>'. NOTE: ePro UDP Custom is a closed "
            "Hysteria-1 binary with no published spec; HTTP Custom UDP "
            "Custom mode will NOT connect. Own client/settings in README.")

def uninstall_udp_custom():
    remove_unit("illumoria-udp-relay")
    return "UDP relay removed"

# ------------------------------------------------------------- ssl tunnel
def install_ssl_tunnel():
    apt_install("stunnel4")
    cert, key = tls_cert("ssl-tunnel")
    d = os.path.join(BASE, "ssl-tunnel")
    combined = os.path.join(d, "stunnel.pem")
    with open(combined, "w") as out:
        out.write(open(cert).read())
        out.write(open(key).read())
    os.chmod(combined, 0o600)
    conf = os.path.join(d, "stunnel.conf")
    write(conf, """foreground = yes
pid =
[ssh-ssl]
accept = 0.0.0.0:444
connect = 127.0.0.1:22
cert = %s
""" % combined)
    unit("illumoria-ssl-tunnel", "Illumoria SSL tunnel (stunnel -> SSH)",
         "/usr/bin/stunnel %s" % conf)
    return "SSL Tunnel on 444/tcp -> SSH 22 (%s cert CN=%s)" % ("Let's Encrypt" if le_cert() else "self-signed", DOMAIN)

def uninstall_ssl_tunnel():
    remove_unit("illumoria-ssl-tunnel")
    return "SSL Tunnel removed (cert kept in %s/ssl-tunnel)" % BASE

# ----------------------------------------------------------------- dnstt
def install_dnstt():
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
    unit("illumoria-dnstt", "Illumoria DNSTT SlowDNS",
         "%s -udp 0.0.0.0:53 -privkey-file %s %s 127.0.0.1:22"
         % (binary, priv, NS_DOMAIN))
    pubkey = open(pub).read().strip()
    return ("DNSTT on 53/udp, NS domain %s, pubkey %s" % (NS_DOMAIN, pubkey))

def uninstall_dnstt():
    remove_unit("illumoria-dnstt")
    if os.path.exists("/usr/local/bin/dnstt-server"):
        os.remove("/usr/local/bin/dnstt-server")
    return "DNSTT removed (keys kept in %s/dnstt)" % BASE

def dnstt_pubkey():
    p = os.path.join(BASE, "dnstt", "server.pub")
    return open(p).read().strip() if os.path.exists(p) else None

# --------------------------------------------------------------- ws proxy
def install_ws_proxy():
    cert, key = tls_cert("ws-proxy")
    unit("illumoria-ws-proxy", "Illumoria WebSocket proxy (WS 80)",
         "/usr/bin/python3 %s/servers/ws_proxy.py 80" % OPT)
    unit("illumoria-wss-proxy", "Illumoria WebSocket proxy (WSS 8443)",
         "/usr/bin/python3 %s/servers/ws_proxy.py 8443 %s %s" % (OPT, cert, key))
    return "WS proxy on 80/tcp, WSS on 8443/tcp (%s) -> SSH 22" % ("Let's Encrypt" if le_cert() else "self-signed")

def uninstall_ws_proxy():
    remove_unit("illumoria-ws-proxy")
    remove_unit("illumoria-wss-proxy")
    return "WS/WSS proxy removed (cert kept)"

# ------------------------------------------------------------------ nginx
NGINX_FORWARD_DEFAULT = [22, 80, 443, 444, 2222, 8080, 8443, 8445]

def nginx_forward_ports():
    """Allowlist for dynamic /<port>/ forward, from manager config.

    Channel404 forwards to ANY local port; we restrict to our own
    protocol ports (config key nginx_forward_ports in config.json)."""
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

def nginx_config():
    ports = nginx_forward_ports()
    allow = "|".join(str(p) for p in ports)
    grpc = ""
    if nginx_grpc_supported():
        grpc = """
        # gRPC (VLESS/Trojan gRPC transport) goes to grpc_pass.
        if ($content_type ~* "application/grpc") {
            error_page 418 = @illumoria_grpc;
            return 418;
        }"""
    grpc_location = ""
    if nginx_grpc_supported():
        grpc_location = """
    location @illumoria_grpc {
        grpc_pass grpc://127.0.0.1:$fwdport;
        grpc_set_header Host $host;
        grpc_read_timeout 86400s;
        grpc_send_timeout 86400s;
    }
"""
    return """server {
    listen 8880;
    server_name %s;
    # Default: WebSocket upgrade reverse-proxy to WS proxy :80.
    location / {
        proxy_pass http://127.0.0.1:80;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_buffering off;
    }
    # Dynamic forward (Channel404-style): /<port>/... -> 127.0.0.1:<port>
    # Allowlist only (%s); other ports get 403. Edit
    # nginx_forward_ports in %s/config.json, then reinstall nginx.
    location ~ ^/(?<fwdport>\\d+)/(?<fwdpath>.*)$ {
        if ($fwdport !~ "^(%s)$") {
            return 403;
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
""" % (DOMAIN, ", ".join(str(p) for p in ports), BASE, allow, grpc,
       grpc_location)

def install_nginx():
    apt_install("nginx")
    conf = nginx_config()
    grpc_note = " + gRPC" if nginx_grpc_supported() else " (no gRPC module)"
    fwd_note = ("dynamic /<port>/ forward allowlist %s%s"
                % (",".join(str(p) for p in nginx_forward_ports()), grpc_note))
    if is_dnf():
        write("/etc/nginx/conf.d/illumoria.conf", conf)
        run(["nginx", "-t"])
        run(["systemctl", "enable", "--now", "nginx"])
        run(["systemctl", "restart", "nginx"])
        return ("Nginx on 8880/tcp (RHEL conf.d) WS reverse-proxy to :80, "
                + fwd_note)
    write("/etc/nginx/sites-available/illumoria", conf)
    link = "/etc/nginx/sites-enabled/illumoria"
    if not os.path.lexists(link):
        os.symlink("/etc/nginx/sites-available/illumoria", link)
    # Drop the default site so only our port answers.
    default = "/etc/nginx/sites-enabled/default"
    if os.path.lexists(default):
        os.remove(default)
    run(["nginx", "-t"])
    run(["systemctl", "enable", "--now", "nginx"])
    run(["systemctl", "restart", "nginx"])
    return ("Nginx on 8880/tcp WS reverse-proxy to :80 (install ws-proxy "
            "too), " + fwd_note)

def uninstall_nginx():
    run(["systemctl", "disable", "--now", "nginx"], check=False)
    if os.path.lexists("/etc/nginx/conf.d/illumoria.conf"):
        os.remove("/etc/nginx/conf.d/illumoria.conf")
    for p in ("/etc/nginx/sites-enabled/illumoria",
              "/etc/nginx/sites-available/illumoria"):
        if os.path.lexists(p):
            os.remove(p)
    return "Nginx stopped, Illumoria site removed (package kept)"

# ---------------------------------------------------------------- openvpn
def _default_iface():
    out = subprocess.run(["ip", "route", "show", "default"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.split()
    return out[out.index("dev") + 1] if "dev" in out else "eth0"

def install_openvpn():
    apt_install("openvpn", "easy-rsa", "iptables")
    d = os.path.join(BASE, "openvpn")
    pki = os.path.join(d, "pki")
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(os.path.join(pki, "issued", "server.crt")):
        env = dict(os.environ, EASYRSA_PKI=pki, EASYRSA_BATCH="1",
                   EASYRSA_REQ_CN="illumoria-ca")
        easyrsa = "/usr/share/easy-rsa/easyrsa"
        run([easyrsa, "init-pki"], env=env, cwd=d)
        run([easyrsa, "build-ca", "nopass"], env=env, cwd=d)
        run([easyrsa, "gen-req", "server", "nopass"], env=env, cwd=d)
        run([easyrsa, "sign-req", "server", "server"], env=env, cwd=d)
        run([easyrsa, "gen-dh"], env=env, cwd=d)
    plugin = "/usr/lib/x86_64-linux-gnu/openvpn/plugins/openvpn-plugin-auth-pam.so"
    if not os.path.exists(plugin):
        found = subprocess.run(["find", "/usr", "-name",
                                "openvpn-plugin-auth-pam.so"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.split()
        plugin = found[0] if found else plugin
    common = """dev tun
ca %(pki)s/ca.crt
cert %(pki)s/issued/server.crt
key %(pki)s/private/server.key
dh %(pki)s/dh.pem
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
""" % {"pki": pki, "plugin": plugin}
    write(os.path.join(d, "server-udp.conf"),
          "port 1194\nproto udp\n" + common +
          "status %s/openvpn-udp-status.log 5\nstatus-version 2\n"
          "management 127.0.0.1 7506\n" % d)
    write(os.path.join(d, "server-tcp.conf"),
          "port 7505\nproto tcp-server\n" + common.replace(
              "10.8.0.0", "10.9.0.0") +
          "status %s/openvpn-tcp-status.log 5\nstatus-version 2\n"
          "management 127.0.0.1 7507\n" % d)
    # NAT + forwarding, re-applied at boot by a oneshot unit.
    iface = _default_iface()
    nat = "/usr/local/bin/illumoria-ovpn-nat.sh"
    write(nat, """#!/bin/sh
sysctl -w net.ipv4.ip_forward=1 >/dev/null
for net in 10.8.0.0/24 10.9.0.0/24; do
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
    unit("illumoria-openvpn-udp", "Illumoria OpenVPN UDP 1194",
         "/usr/sbin/openvpn --config %s/server-udp.conf" % d)
    unit("illumoria-openvpn-tcp", "Illumoria OpenVPN TCP 7505",
         "/usr/sbin/openvpn --config %s/server-tcp.conf" % d)
    # Client .ovpn files (username/password auth, CA embedded).
    ca = open(os.path.join(pki, "ca.crt")).read()
    for proto, port in (("udp", 1194), ("tcp", 7505)):
        write(os.path.join(d, "client-%s.ovpn" % proto), """client
dev tun
proto %s
remote %s %d
resolv-retry infinite
nobind
persist-key
persist-tun
auth-user-pass
remote-cert-tls server
verb 3
<ca>
%s</ca>
""" % ("udp" if proto == "udp" else "tcp-client", DOMAIN, port, ca))
    return ("OpenVPN UDP 1194 + TCP 7505, PAM username/password auth, "
            "client files %s/client-udp.ovpn + client-tcp.ovpn" % d)

def uninstall_openvpn():
    remove_unit("illumoria-openvpn-udp")
    remove_unit("illumoria-openvpn-tcp")
    remove_unit("illumoria-ovpn-nat")
    return "OpenVPN stopped (PKI/config kept in %s/openvpn)" % BASE

# ------------------------------------------------------------------- x-ui
def install_xui():
    import json, urllib.request
    if not os.path.exists("/usr/local/x-ui/x-ui"):
        req = urllib.request.Request(
            "https://api.github.com/repos/MHSanaei/3x-ui/releases/latest",
            headers={"User-Agent": "illumoria-manager"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rel = json.load(r)
        tag = rel["tag_name"]
        url = ("https://github.com/MHSanaei/3x-ui/releases/download/%s/"
               "x-ui-linux-amd64.tar.gz" % tag)
        tarball = "/tmp/x-ui.tar.gz"
        run(["curl", "-fL", "-o", tarball, url])
        run(["tar", "-xzf", tarball, "-C", "/usr/local/"])
        os.remove(tarball)
        run(["chmod", "+x", "/usr/local/x-ui/x-ui",
             "/usr/local/x-ui/bin/xray-linux-amd64"], check=False)
    env_path = os.path.join(BASE, "x-ui.env")
    if os.path.exists(env_path):
        vals = dict(l.split("=", 1) for l in open(env_path).read().splitlines()
                    if "=" in l)
        port, path = vals["PORT"], vals["PATH"]
        user, password = vals["USER"], vals["PASS"]
    else:
        alphabet = string.ascii_letters + string.digits
        port = str(secrets.randbelow(20000) + 20000)
        path = "".join(secrets.choice(string.ascii_lowercase + string.digits)
                       for _ in range(16))
        user = "admin" + "".join(secrets.choice(string.ascii_lowercase + string.digits)
                                 for _ in range(6))
        password = "".join(secrets.choice(alphabet) for _ in range(20))
        write(env_path, "PORT=%s\nPATH=%s\nUSER=%s\nPASS=%s\n"
              % (port, path, user, password), 0o600)
    run(["/usr/local/x-ui/x-ui", "setting", "-port", port,
         "-username", user, "-password", password, "-webBasePath", path])
    unit("x-ui", "3x-ui Panel", "/usr/local/x-ui/x-ui",
         extra="WorkingDirectory=/usr/local/x-ui\n")
    return ("3x-ui panel on port %s, path /%s/ ; credentials in %s (root-only, "
            "cat it on the server)" % (port, path, env_path))

def uninstall_xui():
    remove_unit("x-ui")
    if os.path.isdir("/usr/local/x-ui"):
        shutil.rmtree("/usr/local/x-ui")
    return "3x-ui removed (credentials file kept in %s/x-ui.env)" % BASE

# ------------------------------------------------- zivpn / hcr / psiphon
def install_zivpn():
    unit("illumoria-zivpn", "Illumoria ZiVPN-equivalent UDP tunnel",
         "/usr/bin/python3 %s/servers/udp_relay.py 5667 ILLU-ZI1" % OPT)
    return ("ZiVPN-equivalent UDP tunnel on 5667/udp, auth handshake "
            "'ILLU-ZI1 <user> <pass>' -> SSH. Official ZiVPN app will NOT "
            "connect (closed Hysteria-1-derived protocol, no public spec).")

def uninstall_zivpn():
    remove_unit("illumoria-zivpn")
    return "ZiVPN-equivalent removed"

def install_hcr():
    cert, key = tls_cert("hcr")
    unit("illumoria-hcr", "Illumoria HCR-equivalent TLS tunnel",
         "/usr/bin/python3 %s/servers/hcr_tls.py 8445 %s %s" % (OPT, cert, key))
    return ("HCR-equivalent TLS tunnel on 8445/tcp -> SSH 22 (%s cert, SNI %s). "
            "Official HCR clients will NOT connect (proprietary framed "
            "protocol, no public spec); use SSH+SSL/stunnel mode."
            % ("Let's Encrypt" if le_cert() else "self-signed", DOMAIN))

def uninstall_hcr():
    remove_unit("illumoria-hcr")
    return "HCR-equivalent removed"

def install_psiphon():
    """Real Psiphon: build psiphond from official open-source tunnel-core."""
    binary = "/usr/local/bin/psiphond"
    d = os.path.join(BASE, "psiphon")
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(binary):
        apt_install("golang-go", "git")
        src = "/tmp/psiphon-src"
        if os.path.exists(src):
            shutil.rmtree(src)
        run(["git", "clone", "--depth", "1",
             "https://github.com/Psiphon-Labs/psiphon-tunnel-core.git", src])
        env = dict(os.environ, GOPATH="/tmp/gopath", GOCACHE="/tmp/gocache",
                   GOFLAGS="-mod=mod", CGO_ENABLED="0")
        run(["go", "build", "-o", binary, "./Server"], cwd=src, env=env)
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree("/tmp/gopath", ignore_errors=True)
        shutil.rmtree("/tmp/gocache", ignore_errors=True)
    if not os.path.exists(os.path.join(d, "psiphond.config")):
        ip = subprocess.run(["curl", "-s", "--max-time", "10", "https://api.ipify.org"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout.strip()
        run([binary, "-ipaddress", ip or "0.0.0.0", "-protocol", "OSSH:8444",
             "-logFilename", os.path.join(d, "psiphond.log"), "generate"], cwd=d)
    unit("illumoria-psiphon", "Illumoria Psiphon server (OSSH)",
         "%s run" % binary, extra="WorkingDirectory=%s\n" % d)
    return ("Psiphon OSSH on 8444/tcp (official open-source psiphond). "
            "Client needs the server entry: cat %s/server-entry.dat into "
            "TargetServerEntry of a tunnel-core client config." % d)

def uninstall_psiphon():
    remove_unit("illumoria-psiphon")
    return "Psiphon stopped (config/keys kept in %s/psiphon)" % BASE

# ---------------------------------------------------------------- dt proxy
def install_dt_proxy():
    unit("illumoria-dt-proxy", "Illumoria DT Proxy-equivalent (payload -> SSH)",
         "/usr/bin/python3 %s/servers/dt_proxy.py 8080" % OPT)
    return ("DT Proxy-equivalent on 8080/tcp: HTTP payload (101) / CONNECT / "
            "plain SSH -> SSH 22. Official DTunnel app in DTunnel-protocol "
            "mode will NOT connect (proprietary protocol); SSH+payload mode will.")

def uninstall_dt_proxy():
    remove_unit("illumoria-dt-proxy")
    return "DT Proxy-equivalent removed"

INSTALLERS = {
    "badvpn": install_badvpn, "udp-custom": install_udp_custom,
    "ssl-tunnel": install_ssl_tunnel, "dnstt": install_dnstt,
    "ws-proxy": install_ws_proxy, "nginx": install_nginx,
    "openvpn": install_openvpn, "x-ui": install_xui,
    "zivpn": install_zivpn, "hcr": install_hcr, "psiphon": install_psiphon,
    "dt-proxy": install_dt_proxy, "letsencrypt": install_letsencrypt,
}
UNINSTALLERS = {
    "badvpn": uninstall_badvpn, "udp-custom": uninstall_udp_custom,
    "ssl-tunnel": uninstall_ssl_tunnel, "dnstt": uninstall_dnstt,
    "ws-proxy": uninstall_ws_proxy, "nginx": uninstall_nginx,
    "openvpn": uninstall_openvpn, "x-ui": uninstall_xui,
    "zivpn": uninstall_zivpn, "hcr": uninstall_hcr, "psiphon": uninstall_psiphon,
    "dt-proxy": uninstall_dt_proxy,
}
PLACEHOLDER_INFO = {}

def install(name):
    if name in PLACEHOLDERS:
        return PLACEHOLDER_INFO[name]
    if name not in INSTALLERS:
        raise ValueError("unknown protocol: " + name)
    msg = INSTALLERS[name]()
    return msg

def uninstall(name):
    if name in PLACEHOLDERS:
        return PLACEHOLDER_INFO[name]
    if name not in UNINSTALLERS:
        raise ValueError("unknown protocol: " + name)
    return UNINSTALLERS[name]()

def info(name):
    row = [r for r in status() if r["name"] == name]
    if not row:
        return "unknown protocol"
    r = row[0]
    lines = ["%s" % r["label"], "Ports: %s" % r["ports"],
             "Status: %s" % ("Active" if r["active"] else "Inactive"),
             "Host: %s" % DOMAIN]
    if name == "dnstt" and dnstt_pubkey():
        lines.append("NS domain: " + NS_DOMAIN)
        lines.append("Pubkey: " + dnstt_pubkey())
    if name == "openvpn":
        lines.append("Client files: %s/openvpn/client-udp.ovpn, client-tcp.ovpn" % BASE)
        lines.append("Auth: managed username/password")
    if name == "x-ui":
        lines.append("Credentials: cat %s/x-ui.env (root only)" % BASE)
    if name == "udp-custom":
        lines.append("Handshake: ILLU-UDP1 <user> <pass> (own protocol; "
                     "HTTP Custom UDP Custom mode will NOT connect)")
    if name == "zivpn":
        lines.append("Handshake: ILLU-ZI1 <user> <pass> (own equivalent; "
                     "official ZiVPN app will NOT connect)")
    if name == "hcr":
        lines.append("SSH+SSL/stunnel mode, SNI %s (own equivalent; "
                     "official HCR clients will NOT connect)" % DOMAIN)
    if name == "dt-proxy":
        lines.append("HTTP payload/CONNECT -> SSH (own equivalent; official "
                     "DTunnel-protocol mode will NOT connect)")
    if name == "psiphon":
        lines.append("Server entry: cat %s/psiphon/server-entry.dat" % BASE)
    if name in ("ssl-tunnel", "ws-proxy"):
        lines.append("Cert: %s" % ("Let's Encrypt" if le_cert() else "self-signed"))
    if name == "nginx":
        ports = nginx_forward_ports()
        lines.append("Dynamic forward: /<port>/... -> 127.0.0.1:<port> "
                     "(Channel404-style, but allowlist only: %s; "
                     "other ports 403)"
                     % ",".join(str(p) for p in ports))
        lines.append("Allowlist edit: nginx_forward_ports in %s/config.json, "
                     "then reinstall nginx" % BASE)
        lines.append("gRPC: %s (application/grpc -> grpc_pass)"
                     % ("supported" if nginx_grpc_supported()
                        else "not supported by this nginx build"))
        lines.append("Payload (WS via nginx): GET / HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port 8880" % DOMAIN)
        lines.append("Payload (SSH direct): GET /22/ HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port 8880" % DOMAIN)
        lines.append("Payload (SSL tunnel): GET /444/ HTTP/1.1[crlf]Host: %s"
                     "[crlf]Upgrade: websocket[crlf][crlf]  port 8880" % DOMAIN)
    return "\n".join(lines)
