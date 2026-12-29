import json, os, socket, subprocess, time
from . import db, quota, users

OVPN_DIR = "/etc/illumoria-manager/openvpn"
# proto -> (status log, management port, db counter column)
OVPN = {
    "udp": ("openvpn-udp-status.log", 7506, "ovpn_last_udp"),
    "tcp": ("openvpn-tcp-status.log", 7507, "ovpn_last_tcp"),
}

def _mgmt(port, command):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.settimeout(5)
            buf = b""
            try:
                while b">" not in buf[-8:]:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
            except socket.timeout:
                pass
            s.sendall((command + "\n").encode())
            time.sleep(0.3)
            try:
                return s.recv(65536).decode(errors="replace")
            except socket.timeout:
                return ""
    except OSError:
        return ""

def parse_ovpn_status(path):
    """Return {username: [(cid, total_bytes), ...]} from status-version 2 log."""
    clients = {}
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return clients
    header = None
    for line in lines:
        parts = line.split(",")
        if parts[0] == "HEADER" and len(parts) > 2 and parts[1] == "CLIENT_LIST":
            header = parts[2:]
        elif parts[0] == "CLIENT_LIST" and header:
            row = dict(zip(header, parts[1:]))
            try:
                total = int(row.get("Bytes Received", 0)) + int(row.get("Bytes Sent", 0))
                cid = row.get("Client ID", "")
            except ValueError:
                continue
            clients.setdefault(row.get("Common Name", ""), []).append((cid, total))
    return clients

def sync_openvpn(user):
    """Add OpenVPN byte deltas to used_bytes. Returns (used, {proto: [(cid,total)]})"""
    used = user["used_bytes"]
    sessions = {}
    for proto, (logname, mgmt_port, col) in OVPN.items():
        clients = parse_ovpn_status(os.path.join(OVPN_DIR, logname))
        mine = clients.get(user["username"], [])
        sessions[proto] = mine
        total = sum(t for _, t in mine)
        last = user.get(col) or 0
        if total >= last:
            used += total - last
        else:
            used += total  # server restarted, counters reset
        if total != last or used != user["used_bytes"]:
            db.update_user(user["username"], used_bytes=used, **{col: total})
            user = db.get_user(user["username"]) or user
    if used != user["used_bytes"]:
        db.write_summary(user["username"])
    return used, sessions

def kill_ovpn_sessions(sessions, keep=0):
    killed = 0
    for proto, mine in sessions.items():
        mgmt_port = OVPN[proto][1]
        for cid, _ in mine[keep:]:
            if cid:
                _mgmt(mgmt_port, "client-kill %s" % cid)
                killed += 1
    return killed

UDP_USAGE = "/var/lib/illumoria-manager/udp-usage.json"
UDP_LAST = "/etc/illumoria-manager/udp-usage-last.json"

def sync_udp_usage(user):
    """Merge UDP relay byte totals (both directions) into used_bytes."""
    try:
        totals = json.load(open(UDP_USAGE))
    except Exception:
        return user["used_bytes"]
    try:
        last_map = json.load(open(UDP_LAST))
    except Exception:
        last_map = {}
    name = user["username"]
    total = int(totals.get(name, 0))
    last = int(last_map.get(name, 0))
    if total == last:
        return user["used_bytes"]
    delta = total - last if total >= last else total
    used = user["used_bytes"] + delta
    db.update_user(name, used_bytes=used)
    last_map[name] = total
    try:
        os.makedirs(os.path.dirname(UDP_LAST), exist_ok=True)
        tmp = UDP_LAST + ".tmp"
        with open(tmp, "w") as f:
            json.dump(last_map, f)
        os.replace(tmp, UDP_LAST)
    except OSError:
        pass
    db.write_summary(name)
    return used

def cron_check(verbose=False):
    now = int(time.time())
    actions = []
    for u in db.list_users():
        name = u["username"]
        used = quota.sync_usage(u)
        u = db.get_user(name) or u
        used = sync_udp_usage(u)
        u = db.get_user(name) or u
        used, ovpn_sessions = sync_openvpn(u)
        # expiry / trial cleanup
        if u["expires_at"] <= now:
            if u["trial"]:
                kill_ovpn_sessions(ovpn_sessions)
                users.delete_user(name)
                actions.append("trial expired, deleted " + name)
            elif not u["locked"]:
                kill_ovpn_sessions(ovpn_sessions)
                users.lock_user(name, True)
                actions.append("expired, locked " + name)
            continue
        # quota (SSH egress + OpenVPN bytes)
        if u["quota_gb"] and used >= u["quota_gb"] * 1024 ** 3 and not u["locked"]:
            killed = kill_ovpn_sessions(ovpn_sessions)
            users.lock_user(name, True)
            actions.append("quota exceeded, locked %s (ovpn killed %d)" % (name, killed))
            continue
        # connection limit: SSH sessions + OpenVPN sessions share the limit
        limit = u["conn_limit"] or 0
        if limit > 0:
            ovpn_count = sum(len(v) for v in ovpn_sessions.values())
            if ovpn_count > limit:
                killed = kill_ovpn_sessions(ovpn_sessions, keep=limit)
                actions.append("ovpn conn limit, killed %d session(s) of %s" % (killed, name))
                ovpn_count = limit
            pids = users.active_sessions(name)
            ssh_allow = max(limit - ovpn_count, 0) if ovpn_count else limit
            if len(pids) > ssh_allow and ssh_allow > 0:
                excess = sorted(pids)[ssh_allow:]
                for pid in excess:
                    subprocess.run(["kill", "-KILL", str(pid)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                actions.append("conn limit, killed %d session(s) of %s" % (len(excess), name))
    # Official ZiVPN: password list must follow lock/expiry/quota
    # state decided above (restart only when the list changed).
    try:
        from . import protocols
        if protocols.sync_zivpn_official():
            actions.append("zivpn official passwords re-synced (restarted)")
    except Exception as e:
        actions.append("zivpn official sync failed: %s" % e)
    if verbose:
        for a in actions:
            print(a)
        if not actions:
            print("cron-check: no actions")
    return actions
