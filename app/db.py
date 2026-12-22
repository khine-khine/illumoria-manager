import os, sqlite3, time

DB_DIR = os.environ.get("ILLUMORIA_DB_DIR", "/etc/illumoria-manager")
DB_PATH = os.path.join(DB_DIR, "manager.db")
GROUP = "illumoria-users"
SHELL = "/usr/local/bin/illumoria-shell"

def connect():
    os.makedirs(DB_DIR, exist_ok=True)
    try:
        os.chmod(DB_DIR, 0o700)
    except OSError:
        pass
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS users(
        username TEXT PRIMARY KEY,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        quota_gb REAL NOT NULL DEFAULT 0,
        conn_limit INTEGER NOT NULL DEFAULT 1,
        locked INTEGER NOT NULL DEFAULT 0,
        trial INTEGER NOT NULL DEFAULT 0,
        used_bytes INTEGER NOT NULL DEFAULT 0,
        last_counter INTEGER NOT NULL DEFAULT 0
    )""")
    cols = [r[1] for r in con.execute("PRAGMA table_info(users)")]
    for col in ("ovpn_last_udp", "ovpn_last_tcp"):
        if col not in cols:
            con.execute("ALTER TABLE users ADD COLUMN %s INTEGER NOT NULL DEFAULT 0" % col)
    con.commit()
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass
    return con

def list_users():
    con = connect()
    rows = con.execute("SELECT * FROM users ORDER BY username").fetchall()
    con.close()
    return [dict(r) for r in rows]

def get_user(username):
    con = connect()
    row = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    con.close()
    return dict(row) if row else None

def upsert_user(u):
    con = connect()
    con.execute("""INSERT INTO users(username,created_at,expires_at,quota_gb,conn_limit,locked,trial,used_bytes,last_counter)
        VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(username) DO UPDATE SET expires_at=excluded.expires_at,
        quota_gb=excluded.quota_gb, conn_limit=excluded.conn_limit,
        locked=excluded.locked, trial=excluded.trial""",
        (u["username"], u.get("created_at", int(time.time())), u["expires_at"],
         u.get("quota_gb", 0), u.get("conn_limit", 1), u.get("locked", 0),
         u.get("trial", 0), u.get("used_bytes", 0), u.get("last_counter", 0)))
    con.commit(); con.close()

def update_user(username, **fields):
    if not fields:
        return
    con = connect()
    sets = ", ".join("%s=?" % k for k in fields)
    con.execute("UPDATE users SET %s WHERE username=?" % sets,
                list(fields.values()) + [username])
    con.commit(); con.close()

def delete_user_row(username):
    con = connect()
    con.execute("DELETE FROM users WHERE username=?", (username,))
    con.commit(); con.close()
    try:
        os.remove(os.path.join(SUMMARY_DIR, username + ".txt"))
    except OSError:
        pass

SUMMARY_DIR = "/var/lib/illumoria-manager"

def write_summary(username):
    """World-readable per-user banner summary (no secrets; DB stays root-only)."""
    u = get_user(username)
    if not u:
        return
    os.makedirs(SUMMARY_DIR, exist_ok=True)
    try:
        os.chmod(SUMMARY_DIR, 0o755)
    except OSError:
        pass
    path = os.path.join(SUMMARY_DIR, username + ".txt")
    with open(path, "w") as f:
        f.write("expires_at=%d\nquota_gb=%s\nused_bytes=%d\nconn_limit=%d\nlocked=%d\n" % (
            u["expires_at"], u["quota_gb"], u["used_bytes"], u["conn_limit"], u["locked"]))
    os.chmod(path, 0o644)
