"""License activation/verification against the Illumoria license server.

State file: /etc/illumoria-manager/license.json (600).
States: valid | expired-grace (expired <=7 days ago, menu read-only) |
expired (past expiry+7d, activation only) | revoked | invalid | none |
grace-expired (offline, last verify >7 days ago).
Expired/revoked blocks the menu only; SSH/users/protocols keep running.
During expired-grace the menu opens read-only: view/list/config/status
allowed, every mutation blocked. Clients keep running throughout.
"""
import json, math, os, subprocess, time
from datetime import datetime, timezone

SERVER = os.environ.get(
    "ILLUMORIA_LICENSE_SERVER",
    "https://illumoria-license.ko1649101.workers.dev")
CONF_DIR = os.environ.get("ILLUMORIA_CONF_DIR", "/etc/illumoria-manager")
LICENSE_FILE = os.path.join(CONF_DIR, "license.json")
GRACE_DAYS = 7            # offline verify grace (last_verified age)
EXPIRY_GRACE_DAYS = 7     # read-only grace after expires_at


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
        return state()
    err = resp.get("error", "invalid")
    data["status"] = err
    if resp.get("expires_at"):
        data["expires_at"] = resp["expires_at"]
    save(data)
    if err == "expired":
        return state()  # expired-grace (read-only) or expired
    return err if err in ("revoked",) else "invalid"


def expiry_ts(data=None):
    data = load() if data is None else data
    if not data:
        return 0
    return _parse_iso(data.get("expires_at") or "")


def days_left(now=None, data=None):
    """Whole days until expiry: ceil while valid (last day = 1),
    0 on the expiry day boundary, negative days ago once expired.
    None when no expiry is recorded."""
    exp = expiry_ts(data)
    if not exp:
        return None
    now = now if now is not None else _now()
    diff = exp - now
    if diff > 0:
        return int(math.ceil(diff / 86400.0))
    return -int((-diff) // 86400) if diff < 0 else 0


def grace_days_left(now=None, data=None):
    """Days of read-only grace remaining after expiry (0 when none)."""
    exp = expiry_ts(data)
    if not exp:
        return 0
    now = now if now is not None else _now()
    if now <= exp:
        return 0
    left = exp + EXPIRY_GRACE_DAYS * 86400 - now
    return int(math.ceil(left / 86400.0)) if left > 0 else 0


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
        if now <= exp + EXPIRY_GRACE_DAYS * 86400:
            return "expired-grace"
        return "expired"
    last = data.get("last_verified") or 0
    if now - last <= GRACE_DAYS * 86400:
        return "valid"
    return "grace-expired"


def menu_allowed(now=None):
    """Menu opens when valid, or read-only during expiry grace."""
    return state(now) in ("valid", "expired-grace")


def read_only(now=None):
    return state(now) == "expired-grace"


def mutations_allowed(now=None):
    return state(now) == "valid"


_last_online_check = 0.0
ONLINE_RECHECK_SECONDS = 300


def gate(now=None, online=True):
    """Gate for long-running services (web panel / TG bot).

    Re-evaluated on every call from local state, and re-verified
    online at most every ONLINE_RECHECK_SECONDS so expiry/revoke
    takes effect in a running process without a restart.
    Returns (state, mutations_allowed, read_allowed)."""
    global _last_online_check
    now = now if now is not None else _now()
    if online and now - _last_online_check >= ONLINE_RECHECK_SECONDS:
        _last_online_check = now
        try:
            verify_online()
        except Exception:
            pass  # offline: local state/grace decides
    st = state(now)
    return st, st == "valid", st in ("valid", "expired-grace")


def header_line(now=None):
    data = load()
    if not data:
        return "License Expiry : not activated"
    exp = (data.get("expires_at") or "")[:10]
    st = state(now)
    left = days_left(now, data)
    if st == "valid":
        suffix = "(Verified, %d day%s left)" % (
            left, "" if left == 1 else "s") if left is not None \
            else "(Verified)"
    elif st == "expired-grace":
        suffix = ("(Expired — read-only grace, %d day%s left to renew)"
                  % (grace_days_left(now, data),
                     "" if grace_days_left(now, data) == 1 else "s"))
    elif st == "expired":
        suffix = ("(Expired today)" if left == 0 else
                  "(Expired %d day%s ago)" % (
                      -left, "" if left == -1 else "s")) \
            if left is not None else "(Expired)"
    elif st == "revoked":
        suffix = "(Revoked)"
    elif st == "grace-expired":
        suffix = "(Verify needed)"
    else:
        suffix = ""
    return "License Expiry : %s %s" % (exp, suffix)
