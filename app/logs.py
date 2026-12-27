"""Log viewing with level filter, search and export."""
import os, re, subprocess, time

LEVELS = ("ERROR", "WARN", "INFO", "DEBUG")
_PAT = re.compile(r"\b(ERROR|ERR|WARN|WARNING|INFO|DEBUG|CRITICAL|FATAL)\b", re.I)
_ALIAS = {"ERR": "ERROR", "WARNING": "WARN", "CRITICAL": "ERROR", "FATAL": "ERROR"}

def level_of(line):
    m = _PAT.search(line or "")
    if not m:
        return "INFO"
    lv = m.group(1).upper()
    return _ALIAS.get(lv, lv)

def filter_lines(lines, level=None, search=None):
    out = []
    lv = (level or "ALL").upper()
    for line in lines:
        if lv != "ALL" and level_of(line) != lv:
            continue
        if search and search.lower() not in line.lower():
            continue
        out.append(line)
    return out

def read_lines(which="manager", lines=500):
    if which == "ssh":
        try:
            r = subprocess.run(["journalctl", "-u", "ssh", "-u", "sshd",
                                "-n", str(lines), "--no-pager"],
                               capture_output=True, text=True, timeout=30)
            return (r.stdout or r.stderr or "").splitlines()
        except Exception as e:
            return ["ERROR reading journal: %s" % e]
    for path in ("/var/log/illumoria-manager.log",):
        if os.path.exists(path):
            try:
                with open(path, errors="replace") as f:
                    return f.read().splitlines()[-lines:]
            except OSError as e:
                return ["ERROR reading %s: %s" % (path, e)]
    return ["INFO no manager log yet"]

def report(which="manager", level="ALL", search=None, lines=200):
    rows = filter_lines(read_lines(which, max(lines, 500)), level, search)[-lines:]
    head = "Logs (%s) level=%s%s — %d line(s)" % (
        which, (level or "ALL").upper(),
        (" search=%r" % search) if search else "", len(rows))
    return head + "\n" + ("\n".join(rows) if rows else "(no matching lines)")

def export(which="manager", level="ALL", search=None, dest_dir="/root"):
    os.makedirs(dest_dir, exist_ok=True)
    name = "illumoria-logs-%s-%s.log" % (which, time.strftime("%Y%m%d-%H%M%S"))
    path = os.path.join(dest_dir, name)
    with open(path, "w") as f:
        f.write(report(which, level, search, lines=5000) + "\n")
    os.chmod(path, 0o600)
    return path
