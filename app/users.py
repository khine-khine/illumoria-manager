import os, pwd, re, subprocess, time
from . import db

USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{2,31}$")

def run(cmd, input_text=None, check=False):
    return subprocess.run(cmd, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=check)

def system_user_exists(username):
    try:
        pwd.getpwnam(username); return True
    except KeyError:
        return False

def ensure_group():
    if run(["getent", "group", db.GROUP]).returncode != 0:
        run(["groupadd", db.GROUP])

def create_user(username, password, days=30, quota_gb=0, conn_limit=1, trial_hours=0):
    if not USERNAME_RE.match(username):
        return False, "Invalid username (lowercase letters, digits, _ -, 3-32 chars)"
    if db.get_user(username) or system_user_exists(username):
        return False, "User already exists"
    if not password:
        return False, "Password required"
    ensure_group()
    now = int(time.time())
    expires = now + (trial_hours * 3600 if trial_hours else days * 86400)
    r = run(["useradd", "-m", "-s", db.SHELL, "-G", db.GROUP, username])
    if r.returncode != 0:
        return False, "useradd failed: " + (r.stderr or r.stdout).strip()
    r = run(["chpasswd"], input_text="%s:%s\n" % (username, password))
    if r.returncode != 0:
        run(["userdel", username])
        return False, "chpasswd failed"
    exp_date = time.strftime("%Y-%m-%d", time.localtime(expires))
    run(["usermod", "-e", exp_date, username])
    db.upsert_user({"username": username, "created_at": now, "expires_at": expires,
                    "quota_gb": float(quota_gb), "conn_limit": int(conn_limit),
                    "locked": 0, "trial": 1 if trial_hours else 0})
    from . import quota
    quota.ensure_rule(username)
    db.write_summary(username)
    return True, "Created %s, expires %s" % (username, time.strftime("%Y-%m-%d %H:%M", time.localtime(expires)))

def delete_user(username):
    run(["pkill", "-KILL", "-u", username])
    from . import quota
    quota.remove_rule(username)  # before userdel: iptables resolves username
    if system_user_exists(username):
        run(["userdel", "-rf", username])
    db.delete_user_row(username)
    return True, "Deleted " + username

def lock_user(username, lock=True):
    if system_user_exists(username):
        run(["usermod", "-L" if lock else "-U", username])
    if lock:
        run(["pkill", "-KILL", "-u", username])
    db.update_user(username, locked=1 if lock else 0)
    db.write_summary(username)
    return True, ("Locked " if lock else "Unlocked ") + username

def renew_user(username, days):
    u = db.get_user(username)
    if not u:
        return False, "No such user"
    base = max(u["expires_at"], int(time.time()))
    expires = base + days * 86400
    db.update_user(username, expires_at=expires, trial=0)
    db.write_summary(username)
    if system_user_exists(username):
        run(["usermod", "-e", time.strftime("%Y-%m-%d", time.localtime(expires)), username])
    return True, "Renewed %s until %s" % (username, time.strftime("%Y-%m-%d %H:%M", time.localtime(expires)))

def parse_selection(text, count):
    """Parse '1 3 5' and '1-4' into sorted unique 0-based indexes."""
    out = set()
    for part in text.replace(",", " ").split():
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                a, b = int(a), int(b)
            except ValueError:
                continue
            for n in range(min(a, b), max(a, b) + 1):
                if 1 <= n <= count:
                    out.add(n - 1)
        else:
            try:
                n = int(part)
            except ValueError:
                continue
            if 1 <= n <= count:
                out.add(n - 1)
    return sorted(out)

def active_sessions(username):
    """PIDs of sshd session processes for this user (sshd: user@...)."""
    r = run(["ps", "-eo", "pid=,args="])
    pids = []
    # session titles: "sshd: user@notty", "sshd: user@pts/0", or bare
    # "sshd: user" (shell-hold sessions); exclude "[priv]"/"[net]" helpers
    pat = re.compile(r"^sshd: %s(@|\s|$)" % re.escape(username))
    for line in r.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and pat.match(parts[1]) \
                and "[priv]" not in parts[1] and "[net]" not in parts[1]:
            pids.append(int(parts[0]))
    return pids
