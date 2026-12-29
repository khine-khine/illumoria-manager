#!/usr/bin/env python3
"""Illumoria UDP-SSH relay v2 (own protocol, NOT ePro UDP Custom / ZiVPN).

ePro UDP Custom and ZiVPN are closed-source Hysteria-1-derived binaries;
no protocol spec is published, so exact client compatibility is not
implementable without running their unknown binaries. This is our own
complete equivalent with the same use case (SSH over UDP):

Handshake datagram:  "ILLU-UDP1 <username> <password>\n"
  (ZiVPN-equivalent mode uses magic ILLU-ZI1, same format)
Server replies "ILLU-UDP1 OK\n" or "ILLU-UDP1 ERR <reason>\n".
Auth is verified against /etc/shadow; locked/expired/quota-exceeded
accounts and connection-limit excess are rejected using the manager's
per-user summary files. Shared-password mode also requires the real
username (handshake user = account name, password = shared password)
so the same checks + per-user usage accounting always apply; the
legacy anonymous users 'zi'/'shared' are rejected. After handshake each datagram is a raw chunk of
the SSH byte stream bridged to 127.0.0.1:22. Per-user byte totals are
kept in /var/lib/illumoria-manager/udp-usage.json.
Usage: udp_relay.py PORT [MAGIC]
"""
import crypt, hashlib, hmac, json, os, socket, sys, threading, time

TARGET = ("127.0.0.1", 22)
SUMMARY_DIR = "/var/lib/illumoria-manager"
USAGE_FILE = os.path.join(SUMMARY_DIR, "udp-usage.json")
sessions = {}
lock = threading.Lock()
MAGIC = b"ILLU-UDP1"

def verify_password(username, password):
    try:
        with open("/etc/shadow") as f:
            for line in f:
                parts = line.rstrip("\n").split(":")
                if parts[0] == username:
                    hashed = parts[1]
                    if not hashed or hashed[0] in "!*":
                        return False
                    return hmac.compare_digest(crypt.crypt(password, hashed), hashed)
    except OSError:
        pass
    return False

def verify_shared(password):
    """single-screen shared password(s): hashes in
    /etc/illumoria-manager/shared-<MAGIC>.sha256, handshake user
    'zi' or 'shared'. SSH login still happens inside the stream."""
    path = "/etc/illumoria-manager/shared-%s.sha256" % MAGIC.decode()
    try:
        hashes = [l.strip() for l in open(path) if l.strip()]
    except OSError:
        return False
    digest = hashlib.sha256(password.encode()).hexdigest()
    return any(hmac.compare_digest(digest, h) for h in hashes)

def read_summary(username):
    vals = {}
    try:
        with open(os.path.join(SUMMARY_DIR, username + ".txt")) as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    vals[k] = v
    except OSError:
        return None
    return vals

def check_account(username):
    s = read_summary(username)
    if s is None:
        return "unknown user"
    if int(s.get("locked", 0)):
        return "account locked"
    if int(s.get("expires_at", 0)) <= int(time.time()):
        return "account expired"
    quota = float(s.get("quota_gb", 0))
    if quota and int(s.get("used_bytes", 0)) >= quota * 1024 ** 3:
        return "quota exceeded"
    limit = int(s.get("conn_limit", 1))
    with lock:
        mine = sum(1 for x in sessions.values() if x.username == username and x.alive)
    if limit and mine >= limit:
        return "connection limit"
    return None

def add_usage(username, nbytes):
    with lock:
        try:
            data = json.load(open(USAGE_FILE))
        except Exception:
            data = {}
        data[username] = data.get(username, 0) + nbytes
        tmp = USAGE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, USAGE_FILE)

class Session:
    def __init__(self, server_sock, addr, username):
        self.addr = addr
        self.username = username
        self.server_sock = server_sock
        self.upstream = socket.create_connection(TARGET, timeout=10)
        self.last = time.time()
        self.alive = True
        self.bytes = 0
        threading.Thread(target=self.pump_down, daemon=True).start()

    def pump_down(self):
        last_check = 0.0
        try:
            while self.alive:
                data = self.upstream.recv(8192)
                if not data:
                    break
                add_usage(self.username, len(data))
                self.bytes += len(data)
                if time.time() - last_check > 5:
                    last_check = time.time()
                    s = read_summary(self.username)
                    if s is not None:
                        quota = float(s.get("quota_gb", 0))
                        # summary used_bytes already includes merged
                        # UDP totals (checker); add only this session
                        used = int(s.get("used_bytes", 0)) + self.bytes
                        if (int(s.get("locked", 0))
                                or int(s.get("expires_at", 0)) <= int(time.time())
                                or (quota and used >= quota * 1024 ** 3)):
                            break
                for i in range(0, len(data), 1200):
                    self.server_sock.sendto(data[i:i + 1200], self.addr)
                self.last = time.time()
        except OSError:
            pass
        self.close()

    def send_up(self, data):
        self.last = time.time()
        add_usage(self.username, len(data))
        self.bytes += len(data)
        self.upstream.sendall(data)

    def close(self):
        if not self.alive:
            return
        self.alive = False
        try:
            self.upstream.close()
        except OSError:
            pass
        with lock:
            if sessions.get(self.addr) is self:
                del sessions[self.addr]

def reaper():
    while True:
        time.sleep(30)
        now = time.time()
        with lock:
            stale = [s for s in sessions.values() if now - s.last > 180]
        for s in stale:
            s.close()

def main():
    global MAGIC
    port = int(sys.argv[1])
    if len(sys.argv) > 2:
        MAGIC = sys.argv[2].encode()
    os.makedirs(SUMMARY_DIR, exist_ok=True)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    print("illumoria udp-relay (%s) listening on %d/udp" % (MAGIC.decode(), port), flush=True)
    threading.Thread(target=reaper, daemon=True).start()
    while True:
        data, addr = sock.recvfrom(65536)
        with lock:
            sess = sessions.get(addr)
        if data.startswith(MAGIC + b" ") or data.rstrip(b"\n") == MAGIC:
            parts = data.decode(errors="replace").strip().split()
            if len(parts) != 3:
                sock.sendto(MAGIC + b" ERR auth required: MAGIC user pass\n", addr)
                continue
            _, username, password = parts
            if username in ("zi", "shared"):
                sock.sendto(MAGIC + b" ERR shared password needs your "
                            b"real username (quota/conn/expiry enforced)\n",
                            addr)
                continue
            if verify_shared(password):
                err = check_account(username)
            elif not verify_password(username, password):
                sock.sendto(MAGIC + b" ERR bad username/password\n", addr)
                continue
            else:
                err = check_account(username)
            if err:
                sock.sendto(MAGIC + (" ERR " + err + "\n").encode(), addr)
                continue
            if sess is not None and sess.alive and sess.username != username:
                sess.close(); sess = None
            if sess is None or not sess.alive:
                try:
                    sess = Session(sock, addr, username)
                except OSError:
                    sock.sendto(MAGIC + b" ERR upstream\n", addr)
                    continue
                with lock:
                    sessions[addr] = sess
            sock.sendto(MAGIC + b" OK\n", addr)
        elif sess is not None and sess.alive:
            try:
                sess.send_up(data)
            except OSError:
                sess.close()
        else:
            sock.sendto(MAGIC + b" NOSESSION\n", addr)

if __name__ == "__main__":
    main()
