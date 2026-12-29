"""Telegram management bot: /adduser /stats /backup /restore + reports.

Config (token + admin IDs) lives root-only 600 in
/etc/illumoria-manager/tgbot.json. Service stays disabled until setup.
Rich text via sendRichMessage with plain fallback.
"""
import json, os, subprocess, time, urllib.request

CFG = "/etc/illumoria-manager/tgbot.json"
UNIT = "/etc/systemd/system/illumoria-tgbot.service"
API = "https://api.telegram.org/bot%s/%s"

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

def setup(token, admin_ids, report="daily"):
    cfg = {"token": token.strip(),
           "admins": [int(x) for x in admin_ids],
           "report": report if report in ("daily", "weekly", "off") else "daily",
           "last_report": 0}
    save_cfg(cfg)
    opt = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(UNIT, "w") as f:
        f.write("[Unit]\nDescription=Illumoria Telegram management bot\n"
                "After=network-online.target\n\n[Service]\n"
                "ExecStart=/usr/bin/python3 %s/manager.py tgbot run\n"
                "Restart=on-failure\nRestartSec=10\n\n"
                "[Install]\nWantedBy=multi-user.target\n" % opt)
    subprocess.run(["systemctl", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "enable", "--now", "illumoria-tgbot"],
                   check=False)
    return "✅ Telegram bot configured (%d admin(s), report=%s), service started" % (
        len(cfg["admins"]), cfg["report"])

def status():
    cfg = load_cfg()
    if not cfg.get("token"):
        return "Telegram bot: not configured (More Tools → Telegram Bot setup)"
    r = subprocess.run(["systemctl", "is-active", "illumoria-tgbot"],
                       capture_output=True, text=True)
    return "Telegram bot: %s, admins=%s, report=%s" % (
        r.stdout.strip() or "unknown", cfg.get("admins"), cfg.get("report"))

def _api(cfg, method, payload=None, files=None):
    url = API % (cfg["token"], method)
    if files:
        boundary = "----illumoria%d" % int(time.time())
        body = b""
        for k, v in (payload or {}).items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                     % (boundary, k, v)).encode()
        for k, (fn, data) in files.items():
            body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; "
                     "filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n"
                     % (boundary, k, fn)).encode() + data + b"\r\n"
        body += ("--%s--\r\n" % boundary).encode()
        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "multipart/form-data; boundary=" + boundary})
    else:
        req = urllib.request.Request(
            url, data=json.dumps(payload or {}).encode(),
            headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def send(cfg, chat, text):
    try:
        return _api(cfg, "sendRichMessage",
                    {"chat_id": chat, "rich_message": {"markdown": text}})
    except Exception:
        return _api(cfg, "sendMessage", {"chat_id": chat, "text": text})

def send_file(cfg, chat, path, caption=""):
    with open(path, "rb") as f:
        data = f.read()
    return _api(cfg, "sendDocument", {"chat_id": chat, "caption": caption},
                files={"document": (os.path.basename(path), data)})

def stats_text():
    from . import db, license as lic, protocols, tools
    rows = db.list_users()
    online = tools.online_users()
    active = [r for r in protocols.status() if r["active"]]
    lines = ["# 📊 Illumoria Stats", "",
             "| Field | Value |", "|---|---|",
             "| Users | %d |" % len(rows),
             "| Online sessions | %d |" % len(online),
             "| License | %s |" % lic.header_line(),
             "| Active protocols | %d |" % len(active), "",
             ", ".join(r["name"] for r in active) or "none"]
    return "\n".join(lines)

def report_due(cfg, now=None):
    now = now or time.time()
    span = {"daily": 86400, "weekly": 604800}.get(cfg.get("report"))
    return bool(span and now - cfg.get("last_report", 0) >= span)

def send_report(cfg):
    from . import backup
    path = backup.create_backup()
    for admin in cfg.get("admins", []):
        send(cfg, admin, stats_text())
        send_file(cfg, admin, path, "Scheduled backup")
    cfg["last_report"] = int(time.time())
    save_cfg(cfg)
    return path

def handle(cfg, msg, state):
    """Returns reply text or None. state: dict chat->flow dict."""
    chat = msg["chat"]["id"]
    uid = (msg.get("from") or {}).get("id")
    if uid not in cfg.get("admins", []):
        return "⛔ Admin only."
    text = (msg.get("text") or "").strip()
    from . import backup, license as lic, users
    # License rechecked per message: expiry/revoke stops mutations in
    # a running bot (read-only grace still allows /stats).
    _st, mut_ok, read_ok = lic.gate()
    is_command = text.startswith("/")
    if not read_ok and not text.startswith(("/start", "/help")):
        return "⛔ License %s — bot disabled. Renew via menu." % _st
    if not mut_ok and (msg.get("document") or (is_command and text.startswith(
            ("/adduser", "/backup", "/restore", "/confirm-restore")))):
        return ("⛔ License %s — read-only grace, mutations blocked. "
                "/stats only." % _st)
    # Commands and documents BEFORE any wizard flow, so pending state
    # can never swallow /restore, /confirm-restore or the document.
    if text.startswith("/cancel"):
        state.pop(chat, None)
        return "Cancelled."
    if text.startswith("/confirm-restore"):
        pend = state.pop(chat, None)
        if not pend or "restore" not in pend:
            return "No pending restore."
        return backup.restore_backup(pend["restore"])
    if msg.get("document"):
        doc = msg["document"]
        if not doc.get("file_name", "").endswith(".tar.gz"):
            return "❌ Send a .tar.gz backup file."
        info = _api(cfg, "getFile", {"file_id": doc["file_id"]})
        fp = info["result"]["file_path"]
        url = "https://api.telegram.org/file/bot%s/%s" % (cfg["token"], fp)
        dest = "/root/" + os.path.basename(doc["file_name"])
        with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
            f.write(r.read())
        os.chmod(dest, 0o600)
        state[chat] = {"restore": dest, "steps": [], "answers": []}
        return "⚠️ Restore %s? Send /confirm-restore" % os.path.basename(dest)
    flow = state.get(chat)
    if flow and not is_command and "restore" not in flow:
        flow["answers"].append(text)
        steps = flow["steps"]
        if len(flow["answers"]) < len(steps):
            return steps[len(flow["answers"])]
        state.pop(chat, None)
        a = flow["answers"]
        try:
            ok, m = users.create_user(a[0], a[1], days=int(a[2] or 30),
                                      quota_gb=float(a[3] or 0),
                                      conn_limit=int(a[4] or 1))
            return ("✅ " if ok else "❌ ") + m
        except Exception as e:
            return "❌ %s" % e
    if text.startswith("/start") or text.startswith("/help"):
        return ("# 🤖 Illumoria Manager Bot\n\n"
                "/adduser — create user\n/stats — server stats\n"
                "/backup — backup file\n/restore — send backup file to restore\n"
                "/cancel — cancel current wizard")
    if text.startswith("/adduser"):
        parts = text.split()
        if len(parts) >= 3:
            ok, m = users.create_user(
                parts[1], parts[2],
                days=int(parts[3]) if len(parts) > 3 else 30,
                quota_gb=float(parts[4]) if len(parts) > 4 else 0,
                conn_limit=int(parts[5]) if len(parts) > 5 else 1)
            return ("✅ " if ok else "❌ ") + m
        state[chat] = {"steps": ["Username?", "Password?", "Days? (30)",
                                 "Quota GB? (0=unlimited)", "Connections? (1)"],
                       "answers": []}
        return "Username?"
    if text.startswith("/stats"):
        return stats_text()
    if text.startswith("/backup"):
        path = backup.create_backup()
        send_file(cfg, chat, path, "Illumoria backup")
        return "✅ Backup sent: " + os.path.basename(path)
    if text.startswith("/restore"):
        state.pop(chat, None)
        return "Send the backup .tar.gz file now (reply with document)."
    return "Unknown command. /help"

def run():
    cfg = load_cfg()
    if not cfg.get("token"):
        print("tgbot not configured"); return 1
    offset, state = 0, {}
    while True:
        try:
            cfg = load_cfg()
            if report_due(cfg):
                send_report(cfg)
            r = _api(cfg, "getUpdates", {"offset": offset, "timeout": 50})
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                if msg:
                    reply = handle(cfg, msg, state)
                    if reply:
                        send(cfg, msg["chat"]["id"], reply)
        except Exception as e:
            print("tgbot error:", e); time.sleep(10)
