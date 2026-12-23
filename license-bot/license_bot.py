#!/usr/bin/env python3
"""Illumoria License Bot — admin-only Telegram bot for license keys.

Stdlib only, long polling. Secrets come from environment variables
(BOT_TOKEN, LICENSE_ADMIN_SECRET) loaded from a root-only env file by
systemd; never hardcode them here.
"""
import hashlib
import json
import os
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

# chat_id -> pending action state, e.g. {"action": "gen_note", "days": 30}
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
                 "User-Agent": "IllumoriaLicenseBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {"ok": False, "error": "http_%d" % e.code}


# --- bot logic (also used by tests) ---

def gen_key(days, note):
    return license_api("POST", "/admin/keys", {"days": days, "note": note})


def list_keys():
    return license_api("GET", "/admin/keys")


def revoke_key(key):
    return license_api("POST", "/admin/revoke", {"key": key.strip().upper()})


def check_key(key):
    """Find a key in the admin list by its SHA-256 hash prefix."""
    h = hashlib.sha256(key.strip().upper().encode()).hexdigest()[:12]
    status, data = list_keys()
    if not data.get("ok"):
        return status, data
    for k in data.get("keys", []):
        if k.get("hash") == h:
            return 200, {"ok": True, "key_info": k}
    return reference, {"ok": False, "error": "invalid_key"}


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


def send(chat_id, text, keyboard=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if keyboard:
        payload["reply_markup"] = keyboard
    try:
        tg("sendMessage", payload)
    except Exception as e:
        print("send error:", type(e).__name__, flush=True)


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def fmt_date(iso):
    return (iso or "")[:10] or "-"


def show_menu(chat_id):
    send(chat_id,
         "🔑 <b>Illumoria License Bot</b>\n"
         "━━━━━━━━━━━━━━━\n"
         "License key စီမံရန် ရွေးပါ:",
         main_keyboard())


def do_list(chat_id):
    status, data = list_keys()
    if not data.get("ok"):
        send(chat_id, "❌ List မရပါ: <code>%s</code>" % esc(data.get("error")))
        return
    keys = data.get("keys", [])
    if not keys:
        send(chat_id, "📋 Key မရှိသေးပါ။", main_keyboard())
        return
    lines = ["📋 <b>License Keys (%d)</b>" % len(keys), "━━━━━━━━━━━━━━━"]
    for k in keys:
        icon = {"active": "✅", "expired": "⏰", "revoked": "🚫"}.get(
            k.get("status"), "❓")
        lines.append(
            "%s <b>%s</b> · %s\n   Expire: %s · IP: %s" % (
                icon, esc(k.get("note") or "(note မရှိ)"),
                esc(k.get("status")), fmt_date(k.get("expires_at")),
                esc(k.get("ip") or "မချိတ်ရသေး")))
    send(chat_id, "\n".join(lines), main_keyboard())


def do_check(chat_id, key):
    status, data = check_key(key)
    if not data.get("ok"):
        send(chat_id, "❌ Key မတွေ့ပါ / မမှန်ပါ။", main_keyboard())
        return
    k = data["key_info"]
    send(chat_id,
         "🔍 <b>Key အခြေအနေ</b>\n━━━━━━━━━━━━━━━\n"
         "Status: <b>%s</b>\nNote: %s\nExpire: %s\nIP lock: %s\n"
         "Activated: %s" % (
             esc(k.get("status")), esc(k.get("note") or "-"),
             fmt_date(k.get("expires_at")), esc(k.get("ip") or "မချိတ်ရသေး"),
             fmt_date(k.get("activated_at"))),
         main_keyboard())


def do_revoke(chat_id, key):
    status, data = revoke_key(key)
    if data.get("ok"):
        send(chat_id, "🚫 Key revoke လုပ်ပြီးပြီ။", main_keyboard())
    else:
        send(chat_id, "❌ Revoke မရပါ: <code>%s</code>" % esc(data.get("error")),
             main_keyboard())


def do_generate(chat_id, days, note):
    status, data = gen_key(days, note)
    if not data.get("ok"):
        send(chat_id, "❌ Key ထုတ်မရပါ: <code>%s</code>" % esc(data.get("error")),
             main_keyboard())
        return
    send(chat_id,
         "✅ <b>Key အသစ် ထုတ်ပြီးပြီ</b>\n━━━━━━━━━━━━━━━\n"
         "<code>%s</code>\n"
         "သက်တမ်း: %d ရက်\nExpire: %s\nNote: %s\n\n"
         "👆 Key ကို နှိပ်ပြီး copy ကူးပါ။" % (
             esc(data["key"]), days, fmt_date(data.get("expires_at")),
             esc(note or "-")),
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
        send(chat_id, "⛔ Admin only.")
        return
    if data == "gen":
        send(chat_id, "🔑 သက်တမ်း ရွေးပါ:", days_keyboard())
    elif data.startswith("days:"):
        days = int(data.split(":")[1])
        STATE[chat_id] = {"action": "gen_note", "days": days}
        send(chat_id, "📝 Note ရေးပို့ပါ (customer နာမည် စသည်) — "
                      "မထည့်ချင်ရင် <code>-</code> ပို့ပါ:")
    elif data == "list":
        do_list(chat_id)
    elif data == "check":
        STATE[chat_id] = {"action": "check"}
        send(chat_id, "🔍 စစ်မယ့် key ပို့ပါ:")
    elif data == "revoke":
        STATE[chat_id] = {"action": "revoke"}
        send(chat_id, "🚫 Revoke လုပ်မယ့် key ပို့ပါ:")
    elif data == "cancel":
        STATE.pop(chat_id, None)
        show_menu(chat_id)


def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]
    text = (msg.get("text") or "").strip()
    if user_id not in ADMIN_IDS:
        send(chat_id, "⛔ Admin only.")
        return
    state = STATE.pop(chat_id, None)
    if state and not text.startswith("/"):
        action = state.get("action")
        if action == "gen_note":
            do_generate(chat_id, state["days"], "" if text == "-" else text)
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
        send(chat_id, "🔑 သက်တမ်း ရွေးပါ:", days_keyboard())
    elif text.startswith("/check"):
        STATE[chat_id] = {"action": "check"}
        send(chat_id, "🔍 စစ်မယ့် key ပို့ပါ:")
    elif text.startswith("/revoke"):
        STATE[chat_id] = {"action": "revoke"}
        send(chat_id, "🚫 Revoke လုပ်မယ့် key ပို့ပါ:")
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
