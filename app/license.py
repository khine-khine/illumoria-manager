"""License activation/verification against the Illumoria license server.

State file: /etc/illumoria-manager/license.json (600).
States: valid | grace (offline, within 7 days of last verify) |
expired | revoked | invalid | none.
Expired/revoked blocks the menu only; SSH/users/protocols keep running.
"""
import json, os, subprocess, time
from datetime import datetime, timezone

SERVER = os.environ.get(
    "ILLUMORIA_LICENSE_SERVER",
    "https://illumoria-license.ko1649101.workers.dev")
CONF_DIR = os.environ.get("ILLUMORIA_CONF_DIR", "/etc/illumoria-manager")
LICENSE_FILE = os.path.join(CONF_DIR, "license.json")
GRACE_DAYS = 7


def _now():
    return time.time()


def _parse_iso(s):
    try:
        return datetime.strptime(
            s.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()
    except Exception:
        try:
            return datetime.strptime(
                s.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp()
        except Exception:
            return 0


def load():
    try:
        with open(LICENSE_FILE) as f:
            return json.load(f)
    except Exception:
        return None


def save(data):
    os.makedirs(CONF_DIR, exist_ok=True)
    tmp = LICENSE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, LICENSE_FILE)


def public_ip():
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            out = subprocess.run(
                ["curl", "-s", "--max-time", "8", url],
                stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
            if out:
                return out
        except Exception:
            pass
    return ""


def _post(path, payload):
    """POST JSON via curl (stdlib urllib is unreliable behind some
    proxies/carriers); returns dict or None on network failure."""
    try:
        out = subprocess.run(
            ["curl", "-s", "--max-time", "20", "-X", "POST",
             "-H", "Content-Type: application/json",
             "-d", json.dumps(payload), SERVER + path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True)
        return json.loads(out.stdout)
    except Exception:
        return None


def activate(key, ip=None):
    key = (key or "").strip().upper()
    ip = ip or public_ip()
    resp = _post("/activate", {"key": key, "ip": ip})
    if resp is None:
        return False, "License server မချိတ်နိုင်ပါ (network). နောက်မှ ပြန်စမ်းပါ။"
    if not resp.get("ok"):
        return False, "License မအောင်မြင်ပါ: %s" % resp.get("error", "unknown")
    save({"key": key, "ip": resp.get("ip") or ip,
          "expires_at": resp.get("expires_at"),
          "status": "active", "last_verified": _now(),
          "sig": resp.get("sig")})
    return True, "License Verified — expiry %s" % (resp.get("expires_at") or "")[:10]


def verify_online():
    data = load()
    if not data or not data.get("key"):
        return "none"
    resp = _post("/verify", {"key": data["key"],
                             "ip": data.get("ip") or public_ip()})
    if resp is None:
        return state()  # offline: fall back to local state/grace
    if resp.get("ok"):
        data["status"] = "active"
        data["expires_at"] = resp.get("expires_at") or data.get("expires_at")
        data["last_verified"] = _now()
        data["sig"] = resp.get("sig")
        save(data)
        return "valid"
    err = resp.get("error", "invalid")
    data["status"] = err
    save(data)
    return err if err in ("expired", "revoked") else "invalid"


def state(now=None):
    """Local state without network."""
    data = load()
    if not data or not data.get("key"):
        return "none"
    now = now if now is not None else _now()
    if data.get("status") in ("revoked",):
        return "revoked"
    exp = _parse_iso(data.get("expires_at") or "")
    if exp and now > exp:
        return "expired"
    last = data.get("last_verified") or 0
    if now - last <= GRACE_DAYS * 86400:
        return "valid"
    return "grace-expired"


def menu_allowed():
    return state() in ("valid",)


def header_line():
    data = load()
    if not data:
        return "License Expiry : not activated"
    exp = (data.get("expires_at") or "")[:10]
    st = state()
    label = {"valid": "(Verified)", "expired": "(Expired)",
             "revoked": "(Revoked)", "grace-expired": "(Verify needed)"}
    return "License Expiry : %s %s" % (exp, label.get(st, ""))
