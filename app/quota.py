import shutil, subprocess
from . import db

def _iptables(args):
    exe = shutil.which("iptables")
    if not exe:
        return None
    return subprocess.run([exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

def ensure_rule(username):
    """OUTPUT owner-match counter rule for per-user egress traffic."""
    r = _iptables(["-C", "OUTPUT", "-m", "owner", "--uid-owner", username,
                   "-m", "comment", "--comment", "illumoria:" + username, "-j", "ACCEPT"])
    if r is None:
        return False
    if r.returncode != 0:
        r = _iptables(["-A", "OUTPUT", "-m", "owner", "--uid-owner", username,
                       "-m", "comment", "--comment", "illumoria:" + username, "-j", "ACCEPT"])
    return r.returncode == 0

def remove_rule(username):
    for _ in range(5):
        r = _iptables(["-D", "OUTPUT", "-m", "owner", "--uid-owner", username,
                       "-m", "comment", "--comment", "illumoria:" + username, "-j", "ACCEPT"])
        if r is None or r.returncode != 0:
            break

def read_counter(username):
    r = _iptables(["-L", "OUTPUT", "-v", "-n", "-x"])
    if r is None or r.returncode != 0:
        return None
    for line in r.stdout.splitlines():
        if "illumoria:" + username in line:
            parts = line.split()
            # pkts bytes target prot opt in out source destination ...
            try:
                return int(parts[1])
            except (IndexError, ValueError):
                return None
    return None

def sync_usage(user):
    """Update used_bytes from iptables counter, handling counter resets."""
    ensure_rule(user["username"])
    counter = read_counter(user["username"])
    if counter is None:
        return user["used_bytes"]
    used = user["used_bytes"]
    last = user["last_counter"]
    if counter >= last:
        used += counter - last
    else:
        used += counter  # counter reset (reboot/rule recreate)
    db.update_user(user["username"], used_bytes=used, last_counter=counter)
    db.write_summary(user["username"])
    return used
