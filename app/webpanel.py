"""ZiVPN / user Web Panel: stdlib HTTP, auth, dark/light, EN/MY/TH.

Manages Illumoria users (incl. ZiVPN-equivalent quota/conn display).
Official ZiVPN app compatibility is NOT claimed (closed protocol).
HTTPS: uses domain cert if present, else HTTP with warning.
"""
import hashlib, hmac, html, json, os, secrets, subprocess, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

CFG = "/etc/illumoria-manager/webpanel.json"
UNIT = "/etc/systemd/system/illumoria-webpanel.service"
I18N = {
 "en": {"title": "Illumoria Web Panel", "users": "Users", "add": "Add user",
        "backup": "Backup", "restore": "Restore", "logs": "Logs",
        "login": "Login", "password": "Password", "logout": "Logout",
        "note": "ZiVPN-equivalent: official ZiVPN app is not compatible (closed protocol)."},
 "my": {"title": "Illumoria Web Panel", "users": "အသုံးပြုသူများ", "add": "User ထည့်ရန်",
        "backup": "Backup", "restore": "Restore", "logs": "Logs",
        "login": "ဝင်ရန်", "password": "Password", "logout": "ထွက်ရန်",
        "note": "ZiVPN-equivalent: official ZiVPN app နဲ့ မချိတ်နိုင်ပါ (closed protocol)။"},
 "th": {"title": "Illumoria Web Panel", "users": "ผู้ใช้", "add": "เพิ่มผู้ใช้",
        "backup": "สำรองข้อมูล", "restore": "กู้คืน", "logs": "บันทึก",
        "login": "เข้าสู่ระบบ", "password": "รหัสผ่าน", "logout": "ออก",
        "note": "ZiVPN-equivalent: แอป ZiVPN อย่างเป็นทางการไม่รองรับ (โปรโตคอลปิด)"},
}
_sessions = {}

def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200000).hex()

def load_cfg(path=CFG):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}

def save_cfg(cfg, path=CFG):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f)
    os.chmod(path, 0o600)

def setup(password, port=8888):
    salt = secrets.token_hex(16)
    save_cfg({"salt": salt, "hash": _hash(password, salt), "port": int(port)})
    opt = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(UNIT, "w") as f:
        f.write("[Unit]\nDescription=Illumoria Web Panel\nAfter=network-online.target\n\n"
                "[Service]\nExecStart=/usr/bin/python3 %s/manager.py webpanel run\n"
                "Restart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n" % opt)
    subprocess.run(["systemctl", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "enable", "--now", "illumoria-webpanel"], check=False)
    return "✅ Web Panel on port %d (⚠️ HTTP unless domain cert found — use VPN/SSH tunnel or HTTPS reverse proxy)" % port

def check_password(pw, cfg=None):
    cfg = cfg or load_cfg()
    return bool(cfg.get("hash")) and hmac.compare_digest(
        _hash(pw, cfg["salt"]), cfg["hash"])

def status():
    cfg = load_cfg()
    if not cfg:
        return "Web Panel: not configured (More Tools → Web Panel setup)"
    r = subprocess.run(["systemctl", "is-active", "illumoria-webpanel"],
                       capture_output=True, text=True)
    return "Web Panel: %s port %s" % (r.stdout.strip() or "unknown", cfg.get("port"))

def page(lang="en", theme="dark", body=""):
    t = I18N.get(lang, I18N["en"])
    bg, fg, card = ("#111827", "#f9fafb", "#1f2937") if theme == "dark" \
        else ("#f9fafb", "#111827", "#ffffff")
    return ("<!doctype html><html lang='%s'><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>%s</title><style>body{background:%s;color:%s;font-family:sans-serif;"
            "margin:0;padding:16px} .card{background:%s;border-radius:12px;padding:16px;"
            "margin:12px auto;max-width:900px} table{width:100%%;border-collapse:collapse}"
            "td,th{padding:8px;border-bottom:1px solid #8884;text-align:left}"
            "input,select,button{padding:10px;margin:4px;border-radius:8px}"
            "a{color:#60a5fa}</style></head><body><div class=card>"
            "<h1>%s</h1><p>%s</p>"
            "<p><a href='/?lang=en&theme=%s'>EN</a> <a href='/?lang=my&theme=%s'>MY</a> "
            "<a href='/?lang=th&theme=%s'>TH</a> | "
            "<a href='/?lang=%s&theme=dark'>Dark</a> <a href='/?lang=%s&theme=light'>Light</a></p>"
            "%s</div></body></html>") % (
        lang, t["title"], bg, fg, card, t["title"], html.escape(t["note"]),
        theme, theme, theme, lang, lang, body)

def _fmt_expiry(row):
    ts = row.get("expires_at") or row.get("expiry")
    try:
        return time.strftime("%Y-%m-%d", time.gmtime(int(ts)))
    except Exception:
        return str(ts or "")

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, code=200, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            if part.strip().startswith("session="):
                return _sessions.get(part.strip()[8:], 0) > time.time()
        return False

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        lang = q.get("lang", ["en"])[0]
        theme = q.get("theme", ["dark"])[0]
        t = I18N.get(lang, I18N["en"])
        path = urlparse(self.path).path
        if path == "/logout":
            return self._send(page(lang, theme, "logged out"),
                              extra={"Set-Cookie": "session=; Max-Age=0; Path=/"})
        if not self._authed():
            body = ("<form method=post action=/login>"
                    "<input type=password name=password placeholder='%s'>"
                    "<button>%s</button></form>") % (t["password"], t["login"])
            return self._send(page(lang, theme, body))
        from . import db, license as lic, logs as logmod
        _st, _mut, _read = lic.gate()
        if not _read:
            return self._send(page(lang, theme,
                "⛔ License %s — panel disabled. Renew via menu." % _st), 403)
        if path == "/backup" and not _mut:
            return self._send(page(lang, theme,
                "⛔ License %s — read-only grace." % _st), 403)
        if path == "/logs":
            level = q.get("level", ["ALL"])[0]
            search = q.get("q", [""])[0]
            opts = "".join(
                "<option%s>%s" % (" selected" if level == lv else "", lv)
                for lv in ("ALL", "ERROR", "WARN", "INFO"))
            body = ("<h2>%s</h2><form><select name=level>%s</select>"
                    "<input name=q placeholder=search value='%s'>"
                    "<button>Filter</button></form>"
                    "<pre>%s</pre><a href='/logs/download?level=%s&q=%s'>"
                    "Download (filtered)</a>") % (
                t["logs"], opts, html.escape(search, quote=True),
                html.escape(logmod.report("manager", level, search or None)),
                quote(level), quote(search))
            return self._send(page(lang, theme, body))
        if path == "/logs/download":
            p = logmod.export("manager", q.get("level", ["ALL"])[0], q.get("q", [None])[0] or None)
            with open(p, "rb") as f:
                return self._send(f.read(), ctype="application/octet-stream",
                                  extra={"Content-Disposition":
                                         "attachment; filename=" + os.path.basename(p)})
        if path == "/backup":
            from . import backup
            p = backup.create_backup()
            with open(p, "rb") as f:
                return self._send(f.read(), ctype="application/octet-stream",
                                  extra={"Content-Disposition":
                                         "attachment; filename=" + os.path.basename(p)})
        rows = db.list_users()
        trs = "".join(
            "<tr><td>%s</td><td>%s</td><td>%s GB</td><td>%s</td><td>%s</td></tr>" % (
                html.escape(str(r.get("username", ""))),
                html.escape(_fmt_expiry(r)),
                r.get("quota_gb", 0), r.get("conn_limit", 1),
                "locked" if r.get("locked") else "active") for r in rows)
        body = ("<h2>%s (%d)</h2><table><tr><th>User<th>Expiry<th>Quota<th>Conn<th>Status</tr>%s</table>"
                "<h3>%s</h3><form method=post action=/add>"
                "<input name=username placeholder=username required>"
                "<input name=password placeholder=password required>"
                "<input name=days type=number value=30><input name=quota type=number value=0>"
                "<input name=conn type=number value=5><button>%s</button></form>"
                "<p><a href=/backup>%s</a> | <a href='/logs?lang=%s&theme=%s'>%s</a> | "
                "<a href=/logout>%s</a></p>"
                "<h3>%s</h3><form method=post action=/restore enctype=multipart/form-data>"
                "<input type=file name=file><button>%s</button></form>") % (
            t["users"], len(rows), trs, t["add"], t["add"], t["backup"],
            lang, theme, t["logs"], t["logout"], t["restore"], t["restore"])
        self._send(page(lang, theme, body))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        path = urlparse(self.path).path
        if path == "/login":
            form = parse_qs(raw.decode(errors="replace"))
            if check_password(form.get("password", [""])[0]):
                tok = secrets.token_hex(24)
                _sessions[tok] = time.time() + 86400
                return self._send(page(body="<a href=/>OK</a>"),
                                  extra={"Set-Cookie":
                                         "session=%s; HttpOnly; Path=/; SameSite=Lax" % tok})
            return self._send(page(body="❌ wrong password"), 401)
        if not self._authed():
            return self._send("unauthorized", 401)
        from . import license as lic
        _st, _mut, _read = lic.gate()
        if not _mut:
            return self._send(page(body=
                "⛔ License %s — mutations blocked (read-only/expired). "
                "Renew via menu." % _st), 403)
        if path == "/add":
            from . import users
            form = parse_qs(raw.decode(errors="replace"))
            ok, msg = users.create_user(
                form["username"][0], form["password"][0],
                days=int(form.get("days", ["30"])[0] or 30),
                quota_gb=float(form.get("quota", ["0"])[0] or 0),
                conn_limit=int(form.get("conn", ["5"])[0] or 5))
            return self._send(page(body=html.escape(msg) + "<br><a href=/>back</a>"))
        if path == "/restore":
            # crude multipart extract: first tar.gz payload between blank line and boundary
            start = raw.find(b"\r\n\r\n")
            end = raw.rfind(b"\r\n--")
            if start < 0 or end <= start:
                return self._send(page(body="❌ no file"), 400)
            dest = "/root/webpanel-restore.tar.gz"
            with open(dest, "wb") as f:
                f.write(raw[start + 4:end])
            os.chmod(dest, 0o600)
            from . import backup
            msg = backup.restore_backup(dest)
            return self._send(page(body=html.escape(str(msg)) + "<br><a href=/>back</a>"))
        self._send("not found", 404)

def run():
    cfg = load_cfg()
    if not cfg:
        print("webpanel not configured"); return 1
    port = int(cfg.get("port", 8888))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    cert = "/etc/letsencrypt/live/%s/fullchain.pem" % _domain()
    key = "/etc/letsencrypt/live/%s/privkey.pem" % _domain()
    if _domain() and os.path.exists(cert) and os.path.exists(key):
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        print("webpanel HTTPS on", port)
    else:
        print("webpanel HTTP on", port, "(no domain cert — warning)")
    srv.serve_forever()

def _domain():
    try:
        from . import tools
        d = tools.load_config().get("domain", "")
        return d if d and not d.replace(".", "").isdigit() else ""
    except Exception:
        return ""
