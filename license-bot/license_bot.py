#!/usr/bin/env python3
"""Illumoria License Bot — admin-only Telegram bot for license keys.

Native Telegram rich text (Bot API sendRichMessage + rich markdown
tables, same style as the watermark bot). Stdlib only, long polling.
Secrets come from environment variables (BOT_TOKEN,
LICENSE_ADMIN_SECRET) loaded from a root-only env file by systemd;
never hardcode them here.
"""
import hashlib
import ipaddress
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_SECRET = os.environ.get("LICENSE_ADMIN_SECRET", "")
LICENSE_SERVER = os.environ.get(
    "LICENSE_SERVER", "https://illumoria-license.ko1649101.workers.dev")
ADMIN_IDS = {int(x) for x in os.environ.get(
    "ADMIN_IDS", "1683995608,1169729677").split(",") if x.strip()}

TG = "https://api.telegram.org/bot" + BOT_TOKEN

# chat_id -> pending action state
STATE = {}


def tg(method, payload=None, timeout=35):
    data = json.dumps(payload or {}).encode()
    req = urllib.request.Request(
        TG + "/" + method, data=data,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def license_api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        LICENSE_SERVER + path, data=data, method=method,
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + ADMIN_SECRET,
                 "User-Agent": "IllumoriaLicenseBot/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {"ok": False, "error": "http_%d" % e.code}


# --- bot logic (also used by tests) ---

def gen_key(days, note, ip_lock=None):
    body = {"days": days, "note": note}
    if ip_lock:
        body["ip_lock"] = ip_lock
    return license_api("POST", "/admin/keys", body)


def list_keys():
    return license_api("GET", "/admin/keys")


def revoke_key(key):
    return license_api("POST", "/admin/revoke", {"key": key.strip().upper()})


def check_key(key):
    status, data = license_api(
        "POST", "/admin/check", {"key": key.strip().upper()})
    if data.get("ok"):
        return status, data
    # Fallback for older server: match hash prefix in admin list.
    h = hashlib.sha256(key.strip().upper().encode()).hexdigest()[:12]
    status, data = list_keys()
    if not data.get("ok"):
        return status, data
    for k in data.get("keys", []):
        if k.get("hash") == h:
            return 200, {"ok": True, "key_info": k}
    return 404, {"ok": False, "error": "invalid_key"}


def valid_ip(s):
    try:
        ipaddress.ip_address(s.strip())
        return True
    except ValueError:
        return False


# --- rich markdown builders (watermark-bot ui style) ---

def _esc(v):
    return (str(v).replace("`", "'").replace("<", "").replace(">", "")
            .replace("\n", " ").replace("\r", " ").replace("#", "")
            .replace("*", "").replace("[", "(").replace("]", ")")
            .replace("\\", "").strip())


def h(t):
    return "## " + _esc(t)


def div():
    return "---"


def bullet(label, val=""):
    if val != "" and val is not None:
        return "**• %s:** `%s`" % (_esc(label), _esc(val))
    return "**• %s**" % _esc(label)


def block(heading, lines, footer=""):
    items = [h(heading), div()]
    items.extend(ln for ln in lines if str(ln).strip() != "")
    if footer:
        items += [div(), footer]
    return "\n\n".join(items) + "\n"


def rich_table(headers, rows):
    def cell(v):
        return _esc(str(v).replace("\n", " ")).replace("|", "\\|")
    head = "| " + " | ".join(cell(x) for x in headers) + " |"
    sep = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join([head, sep, *body])


def rich_to_plain(md):
    t = re.sub(r"^##\s+", "", md, flags=re.M)
    t = re.sub(r"^---\s*$", "", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def send(chat_id, markdown, keyboard=None):
    """Native rich message; plain-text fallback so user never sees raw md."""
    payload = {"chat_id": chat_id, "rich_message": {"markdown": markdown}}
    if keyboard:
        payload["reply_markup"] = keyboard
    try:
        tg("sendRichMessage", payload)
        return
    except Exception as e:
        print("rich send failed, fallback:", type(e).__name__, flush=True)
    payload = {"chat_id": chat_id, "text": rich_to_plain(markdown)}
    if keyboard:
        payload["reply_markup"] = keyboard
    try:
        tg("sendMessage", payload)
    except Exception as e:
        print("send error:", type(e).__name__, flush=True)


# --- Telegram UI ---

def main_keyboard():
    return {"inline_keyboard": [
        [{"text": "🔑 Generate Key", "callback_data": "gen"}],
        [{"text": "📋 List Keys", "callback_data": "list"}],
        [{"text": "🔍 Check Key", "callback_data": "check"}],
        [{"text": "🚫 Revoke Key", "callback_data": "revoke"}],
    ]}


def days_keyboard():
    return {"inline_keyboard": [[
        {"text": "30 ရက်", "callback_data": "days:30"},
        {"text": "90 ရက်", "callback_data": "days:90"},
        {"text": "180 ရက်", "callback_data": "days:180"},
        {"text": "365 ရက်", "callback_data": "days:365"},
    ], [{"text": "❌ မလုပ်တော့ပါ", "callback_data": "cancel"}]]}


def cancel_keyboard():
    return {"inline_keyboard": [
        [{"text": "❌ မလုပ်တော့ပါ", "callback_data": "cancel"}]]}


def fmt_date(iso):
    return (iso or "")[:10] or "-"


STATUS_ICON = {"active": "✅ active", "expired": "⏰ expired",
               "revoked": "🚫 revoked"}


def key_table(k, key_text=None):
    rows = []
    if key_text:
        rows.append(["🔑 Key", key_text])
    rows += [
        ["📌 Status", STATUS_ICON.get(k.get("status"), k.get("status") or "-")],
        ["📅 Expire", fmt_date(k.get("expires_at"))],
        ["🌐 IP lock", k.get("ip_lock") or "ပထမ activate IP"],
        ["🖥 Activated IP", k.get("ip") or "မချိတ်ရသေး"],
        ["📝 Note", k.get("note") or "-"],
    ]
    return rich_table(["Field", "Value"], rows)


def show_menu(chat_id):
    send(chat_id,
         block("🔑 Illumoria Manager License",
               ["License key စီမံရန် ရွေးပါ:"]),
         main_keyboard())


def do_list(chat_id):
    status, data = list_keys()
    if not data.get("ok"):
        send(chat_id, block("❌ List မရပါ",
                            [bullet("Error", data.get("error"))]),
             main_keyboard())
        return
    keys = data.get("keys", [])
    if not keys:
        send(chat_id, block("📋 License Keys", ["Key မရှိသေးပါ။"]),
             main_keyboard())
        return
    rows = []
    for k in keys[:50]:
        rows.append([
            k.get("note") or "(note မရှိ)",
            STATUS_ICON.get(k.get("status"), k.get("status") or "-"),
            fmt_date(k.get("expires_at")),
            k.get("ip_lock") or k.get("ip") or "မချိတ်ရသေး",
        ])
    send(chat_id,
         block("📋 License Keys (%d)" % len(keys),
               [rich_table(["Note", "Status", "Expire", "IP lock"], rows)]),
         main_keyboard())


def do_check(chat_id, key):
    status, data = check_key(key)
    if not data.get("ok"):
        send(chat_id, block("❌ Key မတွေ့ပါ", ["Key မမှန်ပါ / မရှိပါ။"]),
             main_keyboard())
        return
    send(chat_id,
         block("🔍 Key အခြေအနေ", [key_table(data["key_info"], key.strip().upper())]),
         main_keyboard())


def do_revoke(chat_id, key):
    status, data = revoke_key(key)
    if data.get("ok"):
        send(chat_id,
             block("🚫 Revoke ပြီးပြီ",
                   [bullet("Key", key.strip().upper()),
                    bullet("Status", "🚫 revoked")]),
             main_keyboard())
    else:
        send(chat_id, block("❌ Revoke မရပါ",
                            [bullet("Error", data.get("error"))]),
             main_keyboard())


def do_generate(chat_id, days, note, ip_lock):
    status, data = gen_key(days, note, ip_lock)
    if not data.get("ok"):
        send(chat_id, block("❌ Key ထုတ်မရပါ",
                            [bullet("Error", data.get("error"))]),
             main_keyboard())
        return
    info = {"status": "active", "expires_at": data.get("expires_at"),
            "ip_lock": data.get("ip_lock"), "ip": None,
            "note": data.get("note")}
    send(chat_id,
         block("✅ Key generated",
               ["`" + data["key"] + "`",
                key_table(info)],
               footer="👆 Key ကို နှိပ်ပြီး copy ကူးပါ။"),
         main_keyboard())


def handle_callback(cb):
    chat_id = cb["message"]["chat"]["id"]
    user_id = cb["from"]["id"]
    data = cb.get("data", "")
    try:
        tg("answerCallbackQuery", {"callback_query_id": cb["id"]})
    except Exception:
        pass
    if user_id not in ADMIN_IDS:
        send(chat_id, block("⛔ Admin only", []))
        return
    if data == "gen":
        send(chat_id, block("🔑 Generate Key", ["သက်တမ်း ရွေးပါ:"]),
             days_keyboard())
    elif data.startswith("days:"):
        days = int(data.split(":")[1])
        STATE[chat_id] = {"action": "gen_note", "days": days}
        send(chat_id,
             block("📝 Note", ["Note ရေးပို့ပါ (customer နာမည် စသည်) — "
                               "မထည့်ချင်ရင် `-` ပို့ပါ:"]),
             cancel_keyboard())
    elif data == "list":
        do_list(chat_id)
    elif data == "check":
        STATE[chat_id] = {"action": "check"}
        send(chat_id, block("🔍 Check Key", ["စစ်မယ့် key ပို့ပါ:"]),
             cancel_keyboard())
    elif data == "revoke":
        STATE[chat_id] = {"action": "revoke"}
        send(chat_id, block("🚫 Revoke Key", ["Revoke လုပ်မယ့် key ပို့ပါ:"]),
             cancel_keyboard())
    elif data == "cancel":
        STATE.pop(chat_id, None)
        show_menu(chat_id)


def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]
    text = (msg.get("text") or "").strip()
    if user_id not in ADMIN_IDS:
        send(chat_id, block("⛔ Admin only", []))
        return
    state = STATE.pop(chat_id, None)
    if state and not text.startswith("/"):
        action = state.get("action")
        if action == "gen_note":
            STATE[chat_id] = {"action": "gen_ip", "days": state["days"],
                              "note": "" if text == "-" else text}
            send(chat_id,
                 block("🌐 IP Lock",
                       ["ချိတ်မယ့် server IP ရေးပို့ပါ "
                        "(ဥပမာ `83.147.234.121`)။",
                        "ပထမ activate လုပ်တဲ့ IP နဲ့ အလိုအလျောက် "
                        "ချိတ်ချင်ရင် `-` ပို့ပါ:"]),
                 cancel_keyboard())
            return
        if action == "gen_ip":
            if text == "-":
                do_generate(chat_id, state["days"], state["note"], None)
            elif valid_ip(text):
                do_generate(chat_id, state["days"], state["note"], text)
            else:
                STATE[chat_id] = state
                send(chat_id,
                     block("❌ IP မမှန်ပါ",
                           ["IP အမှန် ပြန်ပို့ပါ၊ ဒါမှမဟုတ် `-` ပို့ပါ:"]),
                     cancel_keyboard())
            return
        if action == "check":
            do_check(chat_id, text)
            return
        if action == "revoke":
            do_revoke(chat_id, text)
            return
    if text.startswith("/start") or text.startswith("/menu"):
        show_menu(chat_id)
    elif text.startswith("/list"):
        do_list(chat_id)
    elif text.startswith("/gen"):
        send(chat_id, block("🔑 Generate Key", ["သက်တမ်း ရွေးပါ:"]),
             days_keyboard())
    elif text.startswith("/check"):
        STATE[chat_id] = {"action": "check"}
        send(chat_id, block("🔍 Check Key", ["စစ်မယ့် key ပို့ပါ:"]),
             cancel_keyboard())
    elif text.startswith("/revoke"):
        STATE[chat_id] = {"action": "revoke"}
        send(chat_id, block("🚫 Revoke Key", ["Revoke လုပ်မယ့် key ပို့ပါ:"]),
             cancel_keyboard())
    else:
        show_menu(chat_id)


def main():
    if not BOT_TOKEN or not ADMIN_SECRET:
        print("BOT_TOKEN / LICENSE_ADMIN_SECRET missing", flush=True)
        sys.exit(1)
    me = tg("getMe")
    print("bot started:", me["result"].get("username"), flush=True)
    offset = 0
    while True:
        try:
            resp = tg("getUpdates", {"offset": offset, "timeout": 30},
                      timeout=40)
            for upd in resp.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    if "callback_query" in upd:
                        handle_callback(upd["callback_query"])
                    elif "message" in upd:
                        handle_message(upd["message"])
                except Exception as e:
                    print("handle error:", type(e).__name__, flush=True)
        except Exception as e:
            print("poll error:", type(e).__name__, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
