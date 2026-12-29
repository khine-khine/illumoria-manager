"""Backup / restore: manager config + illumoria-users system accounts.

Archive (600, in a 700 dir) contains:
  etc/illumoria-manager/**                       manager DB/config/PKI
  etc/ssh/sshd_config.d/illumoria-manager.conf   sshd drop-in (if present)
  system-users/passwd|shadow|group|gshadow       ONLY the illumoria-users
      group entry and the passwd/shadow entries of its members
      (supplementary members + users whose primary gid is the group).

Restore is merge-based and safe:
  * archive members are allowlisted (no absolute paths, no .., no
    links/devices, nothing outside the paths above);
  * system accounts (uid < 1000, root & friends) are never created or
    overwritten, even if a tampered archive contains them;
  * existing illumoria users get their shadow entry refreshed (password
    hash/expiry) but keep their current uid/gid/home/shell;
  * new users keep their backed-up uid when free, else get a free
    uid >= 1000; the group keeps its backed-up gid when free, else a
    free gid (user primary gids are remapped to match);
  * passwd/shadow/group/gshadow are rewritten atomically, preserving
    existing file modes (shadow stays 640/root:shadow style);
  * home directories for newly restored users are created (750).
"""
import io, os, re, tarfile, time

BACKUP_DIR = "/root/illumoria-backups"
PATHS = ["/etc/illumoria-manager", "/etc/ssh/sshd_config.d/illumoria-manager.conf"]
GROUP = "illumoria-users"
ETC = "/etc"
_USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{2,31}$")
_SYSTEM_NAMES = {"root", "daemon", "bin", "sys", "sync", "games", "man",
                 "lp", "mail", "news", "uucp", "proxy", "www-data",
                 "backup", "list", "irc", "gnats", "nobody", "sshd",
                 "systemd-network", "systemd-resolve", "messagebus"}


def _read_lines(path):
    try:
        with open(path) as f:
            return [l.rstrip("\n") for l in f if l.strip()]
    except OSError:
        return []


def _parse_group(lines):
    for line in lines:
        parts = line.split(":")
        if len(parts) >= 4 and parts[0] == GROUP:
            members = [m for m in parts[3].split(",") if m]
            return line, int(parts[2]), members
    return None, None, []


def collect_system_users(etc=ETC):
    """{filename: text} with only illumoria-users entries, or {} when
    the group does not exist. Pure file parsing (testable)."""
    group_lines = _read_lines(os.path.join(etc, "group"))
    gline, gid, members = _parse_group(group_lines)
    if gline is None:
        return {}
    passwd = _read_lines(os.path.join(etc, "passwd"))
    shadow = _read_lines(os.path.join(etc, "shadow"))
    gshadow = _read_lines(os.path.join(etc, "gshadow"))
    names = set(members)
    passwd_keep = []
    for line in passwd:
        p = line.split(":")
        if len(p) >= 4 and (p[0] in names or
                            (p[3].isdigit() and int(p[3]) == gid)):
            passwd_keep.append(line)
            names.add(p[0])
    shadow_keep = [l for l in shadow if l.split(":")[0] in names]
    out = {"passwd": "\n".join(passwd_keep) + ("\n" if passwd_keep else ""),
           "shadow": "\n".join(shadow_keep) + ("\n" if shadow_keep else ""),
           "group": gline + "\n"}
    g_keep = [l for l in gshadow if l.split(":")[0] == GROUP]
    if g_keep:
        out["gshadow"] = g_keep[0] + "\n"
    return out


# Official closed third-party binaries are download-at-install only:
# never copied into a backup archive (reinstall re-downloads + verifies).
_OFFICIAL_BIN_RE = re.compile(
    r"illumoria-manager/(udp-custom|zivpn|hcr)/bin(/|$)")

def _backup_filter(info):
    return None if _OFFICIAL_BIN_RE.search(info.name) else info

def create_backup(backup_dir=None, paths=None, etc=ETC):
    backup_dir = backup_dir or BACKUP_DIR
    os.makedirs(backup_dir, exist_ok=True)
    try:
        os.chmod(backup_dir, 0o700)
    except OSError:
        pass
    name = "illumoria-backup-%s.tar.gz" % time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(backup_dir, name)
    with tarfile.open(path, "w:gz") as tar:
        for p in (paths if paths is not None else PATHS):
            src, arc = p if isinstance(p, tuple) else (p, p.lstrip("/"))
            if os.path.exists(src):
                tar.add(src, arcname=arc, filter=_backup_filter)
        for fname, text in sorted(collect_system_users(etc).items()):
            data = text.encode()
            info = tarfile.TarInfo("system-users/" + fname)
            info.size = len(data)
            info.mode = 0o600
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(data))
    os.chmod(path, 0o600)
    return path


def list_backups(backup_dir=None):
    backup_dir = backup_dir or BACKUP_DIR
    if not os.path.isdir(backup_dir):
        return []
    return sorted(os.path.join(backup_dir, f) for f in os.listdir(backup_dir)
                  if f.endswith(".tar.gz"))


def _allowed_member(name):
    if name.startswith("/") or ".." in name.split("/"):
        return False
    if name in ("system-users", "system-users/passwd", "system-users/shadow",
                "system-users/group", "system-users/gshadow"):
        return True
    if name == "etc/ssh/sshd_config.d/illumoria-manager.conf":
        return True
    return name == "etc/illumoria-manager" or \
        name.startswith("etc/illumoria-manager/")


def _free_id(used, start=1000):
    n = start
    while n in used:
        n += 1
    return n


def _atomic_write(path, text, default_mode):
    mode = default_mode
    owner = None
    try:
        st = os.stat(path)
        mode = st.st_mode & 0o777
        owner = (st.st_uid, st.st_gid)
    except OSError:
        pass
    tmp = path + ".illumoria-restore.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        os.write(fd, text.encode())
    finally:
        os.close(fd)
    os.chmod(tmp, mode)
    if owner is not None:
        try:
            os.chown(tmp, owner[0], owner[1])
        except OSError:
            pass
    os.replace(tmp, path)


def restore_system_users(entries, etc=ETC, make_homes=True):
    """Merge backed-up illumoria-users entries into etc/passwd etc.
    entries: {filename: text}. Returns summary dict."""
    summary = {"group": "absent", "created": [], "updated": [],
               "skipped": []}
    if not entries.get("group"):
        return summary
    gline, backed_gid, members = _parse_group(
        [l for l in entries["group"].splitlines() if l.strip()])
    if gline is None:
        return summary

    passwd = _read_lines(os.path.join(etc, "passwd"))
    shadow = _read_lines(os.path.join(etc, "shadow"))
    group = _read_lines(os.path.join(etc, "group"))
    gshadow = _read_lines(os.path.join(etc, "gshadow"))

    # --- group: keep existing gid, else backed gid if free, else free gid
    cur_gline, cur_gid, _cur_members = _parse_group(group)
    if cur_gline is not None:
        gid = cur_gid
        summary["group"] = "existing gid %d" % gid
    else:
        used_gids = {int(l.split(":")[2]) for l in group
                      if len(l.split(":")) >= 3 and l.split(":")[2].isdigit()}
        gid = backed_gid if backed_gid not in used_gids else _free_id(used_gids)
        group.append("%s:x:%d:%s" % (GROUP, gid, ",".join(members)))
        summary["group"] = "created gid %d" % gid
    if not any(l.split(":")[0] == GROUP for l in gshadow):
        backed_g = [l for l in entries.get("gshadow", "").splitlines()
                    if l.split(":")[0] == GROUP]
        gshadow.append(backed_g[0] if backed_g else "%s:!::" % GROUP)

    # --- users
    by_name = {}
    used_uids = set()
    for line in passwd:
        p = line.split(":")
        if len(p) >= 3 and p[2].isdigit():
            by_name[p[0]] = line
            used_uids.add(int(p[2]))
    shadow_by_name = {l.split(":")[0]: l for l in shadow}
    backed_shadow = {l.split(":")[0]: l
                     for l in entries.get("shadow", "").splitlines()
                     if l.strip()}

    for line in entries.get("passwd", "").splitlines():
        if not line.strip():
            continue
        p = line.split(":")
        if len(p) != 7 or not _USERNAME_RE.match(p[0]) \
                or p[0] in _SYSTEM_NAMES \
                or not p[2].isdigit() or not p[3].isdigit() \
                or int(p[2]) < 1000:
            summary["skipped"].append(p[0] if p else "?")
            continue
        name, uid = p[0], int(p[2])
        if name in by_name:
            # Refresh password/expiry only; keep current uid/gid/home/shell.
            if name in backed_shadow:
                shadow_by_name[name] = backed_shadow[name]
            summary["updated"].append(name)
            continue
        if uid in used_uids:
            uid = _free_id(used_uids)
        used_uids.add(uid)
        # Primary gid: remap backed group gid to the live group gid;
        # other primary gids are kept only if that gid exists, else
        # fall back to the illumoria-users gid.
        pgid = int(p[3])
        if pgid == backed_gid:
            pgid = gid
        elif pgid not in {int(l.split(":")[2]) for l in group
                          if len(l.split(":")) >= 3
                          and l.split(":")[2].isdigit()}:
            pgid = gid
        home = p[5] if p[5].startswith("/home/") else "/home/" + name
        shell = p[6] or "/usr/local/bin/illumoria-shell"
        passwd.append(":".join([name, "x", str(uid), str(pgid),
                                p[4], home, shell]))
        by_name[name] = passwd[-1]
        if name in backed_shadow:
            shadow_by_name[name] = backed_shadow[name]
        summary["created"].append(name)
        if make_homes and etc == ETC:
            try:
                os.makedirs(home, exist_ok=True)
                os.chown(home, uid, pgid)
                os.chmod(home, 0o750)
            except OSError:
                pass

    # Supplementary membership: ensure every restored user is listed in
    # the group member list (primary-gid users included, harmless).
    restored = summary["created"] + summary["updated"]
    new_group = []
    for line in group:
        p = line.split(":")
        if p[0] == GROUP and len(p) >= 4:
            mem = [m for m in p[3].split(",") if m]
            for name in restored:
                if name not in mem:
                    mem.append(name)
            line = ":".join([p[0], p[1], p[2], ",".join(mem)])
        new_group.append(line)

    _atomic_write(os.path.join(etc, "group"),
                  "\n".join(new_group) + "\n", 0o644)
    _atomic_write(os.path.join(etc, "gshadow"),
                  "\n".join(gshadow) + "\n", 0o640)
    _atomic_write(os.path.join(etc, "passwd"),
                  "\n".join(passwd) + "\n", 0o644)
    # Shadow: original order, refreshed entries in place, new appended.
    seen, shadow_out = set(), []
    for line in shadow:
        name = line.split(":")[0]
        shadow_out.append(shadow_by_name.get(name, line))
        seen.add(name)
    for name in restored:
        if name not in seen and name in shadow_by_name:
            shadow_out.append(shadow_by_name[name])
    _atomic_write(os.path.join(etc, "shadow"),
                  "\n".join(shadow_out) + "\n", 0o640)
    return summary


def restore_backup(path, root="/", etc=None):
    """Restore config files under root and merge system users into etc
    (default <root>/etc). Returns summary dict."""
    etc = etc or os.path.join(root, "etc")
    entries = {}
    with tarfile.open(path, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            if not _allowed_member(member.name):
                raise ValueError("unsafe path in archive: " + member.name)
            if not (member.isfile() or member.isdir()):
                raise ValueError("unsafe member type in archive: "
                                 + member.name)
        for member in members:
            if member.name.startswith("system-users/") and member.isfile():
                entries[member.name.split("/", 1)[1]] = \
                    tar.extractfile(member).read().decode()
        file_members = [m for m in members
                        if not m.name.startswith("system-users")]
        for m in file_members:  # never trust archive owner/mode bits
            m.uid = m.gid = 0
            m.uname = m.gname = "root"
            m.mode &= 0o777
        tar.extractall(root, members=file_members)
    summary = restore_system_users(entries, etc=etc,
                                   make_homes=(root == "/"))
    # Restored manager config must stay root-only.
    conf = os.path.join(root, "etc/illumoria-manager")
    if os.path.isdir(conf):
        try:
            os.chmod(conf, 0o700)
        except OSError:
            pass
    return summary
