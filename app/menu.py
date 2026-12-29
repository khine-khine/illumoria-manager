import getpass, os, re, shutil, subprocess, sys, tempfile, time, unicodedata
from . import backup, db, license as lic, official, phase4, protocols, quota, system, tools, users

VERSION = "v1.2.0"
# old color name -> theme role
_ROLE = {"purple": "banner", "cyan": "title", "yellow": "accent",
         "green": "menu", "red": "error", "blue": "line", "dim": "dim"}
_FIXED = {"orange": "38;5;208", "grey": "37", "white": "37"}

def c(color, text):
    theme = tools.THEMES.get(tools.load_config().get("theme", "purple"),
                             tools.THEMES["purple"])
    code = _FIXED.get(color) or theme.get(_ROLE.get(color, "menu"), "32")
    return "\033[%sm%s\033[0m" % (code, text)

BANNER = r"""
  ___ _     _    _   _ __  __  ___  ____  ___    _
 |_ _| |   | |  | | | |  \/  |/ _ \|  _ \|_ _|  / \
  | || |   | |  | | | | |\/| | | | | |_) || |  / _ \
  | || |___| |__| |_| | |  | | |_| |  _ < | | / ___ \
 |___|_____|_____\___/|_|  |_|\___/|_| \_\___/_/   \_\
"""

_ANSI = re.compile(r"\033\[[0-9;]*m")

def _vis(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
               for ch in _ANSI.sub("", text))

def _pad(text, width):
    return text + " " * max(0, width - _vis(text))

def term_width():
    try:
        return shutil.get_terminal_size().columns
    except Exception:
        return 80

def _center(text, width):
    return " " * max(0, (width - _vis(text)) // 2) + text

def header():
    if sys.stdout.isatty():
        # Full clear incl. scrollback (Termius keeps old header otherwise).
        print("\033[H\033[2J\033[3J", end="", flush=True)
    width = min(term_width(), 78)
    print(c("purple", "-" * width))
    for line in BANNER.strip("\n").split("\n"):
        print(c("purple", _center(line.rstrip(), width)))
    print(c("cyan", _center("PREMIUM SSH & VPN SERVICES", width)))
    print(c("yellow", _center("Developed by: Illumoria \U0001F1F2\U0001F1F2", width)))
    print(c("purple", "-" * width))
    print(_center(c("orange", "Version: ") + c("green", VERSION), width))
    _lic = lic.header_line()
    _lab, _, _val = _lic.partition(":")
    _val = _val.strip()
    # "DATE (Verified, N days left)" -> "DATE (Verified) (N days left)"
    _val = re.sub(r"\(Verified, (\d+ days? left)\)",
                  r"(Verified) (\1)", _val)
    print(_center(c("orange", "System License Expiry : ")
                  + c("green", _val), width))
    if lic.read_only():
        print(c("yellow", "⚠️ License expired — READ-ONLY grace (%d day(s) left). "
                "View only; press L in main menu to activate a new key. "
                "Clients keep running." % lic.grace_days_left()))
    print(c("blue", "-" * width))
    managed = len(db.list_users())
    rows = [
        ("OS", system.os_name(), "Uptime", system.uptime_str()),
        ("Memory", "%.2f%% Used" % system.mem_percent(),
         "Online Sessions", str(system.online_sessions())),
        ("Users", "%d Managed Accounts" % managed,
         "Sys Load (1m)", "%.2f" % system.load_avg()),
    ]
    for label, value, rlabel, rvalue in rows:
        left = _pad("%-10s%s" % (label, c("green", value)), 40)
        print(left + "| %s: %s" % (rlabel, c("green", rvalue)))
    print(c("blue", "-" * width))

def prompt(text="Select an option: "):
    try:
        return input(c("blue", "👉 " + text)).strip()
    except (EOFError, KeyboardInterrupt):
        return "0"

def pause():
    try:
        input(c("dim", "Press Enter to continue..."))
    except (EOFError, KeyboardInterrupt):
        pass

def _ro_blocked():
    """True (with message) when expiry read-only grace blocks a mutation."""
    if lic.read_only():
        print(c("red", "🔒 Read-only grace — license expired, %d day(s) left "
                "to renew. Changes are blocked; view/list/config still work, "
                "clients keep running. Press L in main menu to activate."
                % lic.grace_days_left()))
        return True
    return False

def _activate_flow():
    print("License key အသစ် ထည့်ပါ (blank = cancel):")
    try:
        key = input("Key: ").strip()
    except (EOFError, KeyboardInterrupt):
        return
    if not key:
        print("Cancelled."); return
    ok, msg = lic.activate(key)
    print(c("green" if ok else "red", msg))

def ask(label, default=""):
    suffix = " [%s]" % default if default != "" else ""
    try:
        v = input("%s%s: " % (label, suffix)).strip()
    except (EOFError, KeyboardInterrupt):
        return default
    return v if v else default

def section(title, color="purple"):
    width = min(term_width(), 78)
    label = "[ %s ]" % title
    side = max(3, (width - _vis(label)) // 2)
    print(c(color, "=" * side + label + "=" * side))

def item(num, label, color="green"):
    return " " + c("cyan", "[%2d ]" % num) + " " + c(color, label)

def two_col(pairs):
    """pairs: list of (left(num,label), right(num,label)|None).
    Two columns on wide terminals, single column (numeric order) if narrow."""
    if term_width() < 70:
        flat = []
        for left, right in pairs:
            flat.append(left)
            if right:
                flat.append(right)
        for num, label in sorted(flat):
            print(item(num, label))
        return
    for left, right in pairs:
        line = _pad(item(left[0], left[1]), 39)
        if right:
            line += item(right[0], right[1])
        print(line)

def user_table():
    rows = db.list_users()
    if not rows:
        print(c("yellow", "No managed accounts yet."))
        return rows
    print("%-4s %-18s %-17s %-14s %-14s %-6s %s" % ("No", "Username", "Expiry", "Quota", "Used", "Conn", "Status"))
    now = int(time.time())
    for i, u in enumerate(rows, 1):
        quota_s = "Unlimited" if not u["quota_gb"] else "%.1f GB" % u["quota_gb"]
        status = "Locked" if u["locked"] else ("Expired" if u["expires_at"] <= now else "Active")
        if u["trial"]:
            status += "/Trial"
        print("%-4d %-18s %-17s %-14s %-14s %-6d %s" % (
            i, u["username"], system.fmt_expiry(u["expires_at"]), quota_s,
            system.fmt_bytes(u["used_bytes"]), u["conn_limit"], status))
    return rows

def pick_users(rows, action):
    print("Select users for %s (e.g. 1 3 5 or 1-4, 0 to cancel)" % action)
    sel = prompt("Selection: ")
    if sel == "0":
        return []
    return [rows[i] for i in users.parse_selection(sel, len(rows))]

def pick_one(action):
    rows = user_table()
    if not rows:
        return None
    sel = prompt("Select account number for %s (0 cancel): " % action)
    if sel.isdigit() and 1 <= int(sel) <= len(rows):
        return rows[int(sel) - 1]
    return None

def create_flow(trial=False):
    if _ro_blocked(): return
    username = ask("Username (blank to cancel)")
    if not username:
        print("Cancelled."); return
    try:
        password = getpass.getpass("Password: ")
    except (EOFError, KeyboardInterrupt):
        print("Cancelled."); return
    if not password:
        print("Cancelled."); return
    try:
        if trial:
            print("Trial: 1h / 3h / 6h / 12h / 1d(24) / 3d(72) / custom hours")
            hours = int(ask("Hours", "1") or 1)
            if not (1 <= hours <= 720):
                print(c("red", "Invalid trial hours (1-720)")); return
            ok, msg = users.create_user(username, password, quota_gb=0, conn_limit=1, trial_hours=hours)
        else:
            days = int(ask("Days", "30") or 30)
            quota_gb = float(ask("Quota GB (0=unlimited)", "0") or 0)
            conn = int(ask("Connection limit", "1") or 1)
            ok, msg = users.create_user(username, password, days=days, quota_gb=quota_gb, conn_limit=conn)
    except ValueError:
        print(c("red", "Invalid number.")); return
    print(c("green" if ok else "red", ("✅ " if ok else "❌ ") + msg))

def bulk_flow():
    if _ro_blocked(): return
    prefix = ask("Username prefix (e.g. vip, blank to cancel)")
    if not prefix:
        print("Cancelled."); return
    try:
        count = int(ask("How many accounts", "10") or 10)
        days = int(ask("Days", "30") or 30)
        quota_gb = float(ask("Quota GB (0=unlimited)", "0") or 0)
        conn = int(ask("Connection limit", "1") or 1)
    except ValueError:
        print(c("red", "Invalid number.")); return
    created, path, msg = phase4.bulk_create(prefix, count, days, quota_gb, conn)
    for username, pw in created:
        print("  %s  %s" % (username, pw))
    print(c("green" if created else "red", msg))

def batch_user_flow(action):
    if _ro_blocked(): return
    rows = user_table()
    if not rows:
        return
    picked = pick_users(rows, action)
    if not picked:
        print("Cancelled."); return
    days = None
    if action == "renew":
        try:
            days = int(ask("Add days", "30") or 30)
        except ValueError:
            print(c("red", "Invalid number.")); return
    for u in picked:
        if action == "delete":
            print(users.delete_user(u["username"])[1])
        elif action == "lock":
            print(users.lock_user(u["username"], True)[1])
        elif action == "unlock":
            print(users.lock_user(u["username"], False)[1])
        else:
            print(users.renew_user(u["username"], days)[1])

def edit_flow():
    if _ro_blocked(): return
    u = pick_one("edit")
    if not u:
        print("Cancelled."); return
    print("Leave blank to keep current value.")
    pw = ask("New password", "")
    days = ask("Remaining days", "")
    quota_gb = ask("Quota GB (0=unlimited)", "")
    conn = ask("Connection limit", "")
    try:
        ok, msg = phase4.edit_user(
            u["username"], password=pw or None,
            days=int(days) if days else None,
            quota_gb=float(quota_gb) if quota_gb else None,
            conn_limit=int(conn) if conn else None)
    except ValueError:
        print(c("red", "Invalid number.")); return
    print(c("green" if ok else "red", msg))

def config_flow():
    u = pick_one("client config")
    if not u:
        print("Cancelled."); return
    pw = ask("Password to include (blank = not stored)", "")
    text, path = phase4.client_config(u["username"], pw or None)
    print(text)
    if path:
        print(c("green", "Saved to " + path))

def list_flow():
    for u in db.list_users():
        quota.sync_usage(u)
    user_table()

def bandwidth_flow():
    rows = db.list_users()
    if not rows:
        print(c("yellow", "No managed accounts yet.")); return
    print("%-4s %-18s %-14s %-14s %-8s %s" % ("No", "Username", "Used", "Quota", "Used%", "Expiry"))
    for i, u in enumerate(rows, 1):
        quota.sync_usage(u)
        u = db.get_user(u["username"]) or u
        if u["quota_gb"]:
            pct = "%.1f%%" % (100.0 * u["used_bytes"] / (u["quota_gb"] * 1024 ** 3))
            quota_s = "%.1f GB" % u["quota_gb"]
        else:
            pct, quota_s = "-", "Unlimited"
        print("%-4d %-18s %-14s %-14s %-8s %s" % (
            i, u["username"], system.fmt_bytes(u["used_bytes"]), quota_s,
            pct, system.fmt_expiry(u["expires_at"])))

def _banner_state():
    cfg = tools.load_config()
    dynamic = bool(cfg.get("banner_dynamic_enabled", True))
    style = cfg.get("banner_style", "classic")
    dyn_style = cfg.get("banner_dynamic_style") or \
        (style if style != "minimal" else "classic")
    text = cfg.get("banner_text", "") or ""
    return dynamic, dyn_style, text

def _banner_save(dynamic, dyn_style, text):
    """Persist dynamic on/off + desired style, then apply through
    phase4.set_banner (login-shell banner.txt). Disabled dynamic =
    minimal header; manual text is the custom banner text."""
    cfg = tools.load_config()
    cfg["banner_dynamic_enabled"] = bool(dynamic)
    cfg["banner_dynamic_style"] = dyn_style
    tools.save_config(cfg)
    phase4.set_banner(dyn_style if dynamic else "minimal", text)

def _banner_preview():
    dynamic, dyn_style, text = _banner_state()
    username = ask("Username for preview (blank = sample user)", "")
    u = db.get_user(username) if username else None
    if username and not u:
        print(c("yellow", "User %s not found — sample preview." % username))
    name = u["username"] if u else (username or "sampleuser")
    style = dyn_style if dynamic else "minimal"
    if not dynamic:
        print(c("yellow", "(Dynamic banner Disabled — minimal header)"))
    if style == "minimal":
        print("ILLUMORIA SSH & VPN")
        for line in text.splitlines():
            print(line)
    elif style == "boxed":
        print("+" + "-" * 50 + "+")
        print("|        ILLUMORIA SSH & VPN SERVICES         |")
        for line in text.splitlines():
            print("| " + line[:48].ljust(48) + " |")
        print("+" + "-" * 50 + "+")
    else:
        print("=" * 52)
        print("        ILLUMORIA SSH & VPN SERVICES")
        for line in text.splitlines():
            print("        " + line[:44])
        print("=" * 52)
    print(" User            : %s" % name)
    if u:
        print(" Expiry Date     : %s" % system.fmt_expiry(u["expires_at"]))
        if u["quota_gb"]:
            print(" Quota Remaining : %s / %.1f GB" % (
                system.fmt_bytes(max(0, u["quota_gb"] * 1024 ** 3
                                     - u["used_bytes"])), u["quota_gb"]))
        else:
            print(" Quota Remaining : Unlimited")
        print(" Active Sessions : ? / %s" % u["conn_limit"])
    print("=" * 52)
    print(" Connected. Keep this session open while tunneling.")

def banner_flow():
    while True:
        dynamic, dyn_style, text = _banner_state()
        header()
        print()
        section("\u2699\ufe0f  SSH BANNER CONFIG")
        print(item(1, "Enable Dynamic Login Banner (%s)"
                   % ("Enabled" if dynamic else "Disabled")))
        print(item(2, "Disable Dynamic Login Banner"))
        print(item(3, "Set/Edit Manual Paste Banner (%s)"
                   % ("Enabled" if text.strip() else "Disabled")))
        print(item(4, "View Manual Banner"))
        print(item(5, "Remove Manual Banner"))
        print(item(6, "Preview Dynamic Banner (per user)"))
        print(item(0, "Return"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            if _ro_blocked():
                pass
            elif dynamic:
                print(c("green", "\u2705 Dynamic Login Banner already Enabled"))
            else:
                _banner_save(True, dyn_style, text)
                print(c("green", "\u2705 Dynamic Login Banner Enabled"))
            pause()
        elif choice == "2":
            if _ro_blocked():
                pass
            elif not dynamic:
                print(c("yellow", "Dynamic Login Banner already Disabled"))
            else:
                _banner_save(False, dyn_style, text)
                print(c("green", "\u2705 Dynamic Login Banner Disabled"))
            pause()
        elif choice == "3":
            if _ro_blocked():
                pause(); continue
            style = ask("Style classic/minimal/boxed (blank = keep %s)"
                        % dyn_style, "")
            if style and style not in phase4.BANNER_STYLES:
                print(c("red", "Unknown banner style: %s" % style))
                pause(); continue
            print("Paste banner lines, finish with a line containing only .")
            lines = []
            while True:
                try:
                    line = input()
                except (EOFError, KeyboardInterrupt):
                    break
                if line.strip() == ".":
                    break
                lines.append(line)
            new_text = "\n".join(lines)
            if not new_text.strip():
                print("Cancelled."); pause(); continue
            print("Preview:")
            for line in new_text.splitlines():
                print("  | " + line)
            if ask("Save banner? (y/n)", "y").lower() not in ("y", "yes"):
                print("Cancelled."); pause(); continue
            _banner_save(dynamic, style or dyn_style, new_text)
            print(c("green", "\u2705 Manual Paste Banner saved (Enabled)"))
            pause()
        elif choice == "4":
            if text.strip():
                print("Manual Banner:")
                for line in text.splitlines():
                    print("  | " + line)
            else:
                print(c("yellow", "No Manual Banner set (Disabled)."))
            pause()
        elif choice == "5":
            if _ro_blocked():
                pass
            elif not text.strip():
                print(c("yellow", "No Manual Banner to remove."))
            elif ask("Remove Manual Banner? (y/n)", "n").lower() \
                    in ("y", "yes"):
                _banner_save(dynamic, dyn_style, "")
                print(c("green", "\u2705 Manual Banner removed"))
            else:
                print("Cancelled.")
            pause()
        elif choice == "6":
            _banner_preview(); pause()
        else:
            print(c("red", "Invalid option"))

def cf_flow():
    if _ro_blocked(): return
    print("Creates A (DNS-only) + NS records via Cloudflare API,")
    print("sets domain and issues Let's Encrypt cert.")
    domain = ask("Domain/subdomain (blank to cancel)", "")
    if not domain:
        print("Cancelled."); return
    ip = ask("Server IP (blank = auto-detect)", "")
    stored = os.path.exists(phase4.CF_TOKEN_PATH)
    try:
        token = getpass.getpass(
            "Cloudflare API token (hidden%s): "
            % (", blank = use stored token" if stored else ", stored root-only")).strip()
    except (EOFError, KeyboardInterrupt):
        print("Cancelled."); return
    if not token and stored:
        token = open(phase4.CF_TOKEN_PATH).read().strip()
    if not token:
        print("Cancelled."); return
    try:
        print(phase4.cf_setup_full(token, domain, ip or None))
    except Exception as e:
        print(c("red", "❌ %s" % e))

def anti_torrent_flow():
    cfg = tools.load_config()
    print("Block Torrent (Anti-P2P): %s" % ("ON" if cfg["anti_torrent"] else "OFF"))
    if _ro_blocked(): return
    onoff = ask("Enable anti-torrent? (y/n, blank to cancel)", "")
    if not onoff:
        print("Cancelled."); return
    _safe(lambda: tools.anti_torrent_set(onoff.lower().startswith("y")), do_pause=False)

def auto_reboot_flow():
    while True:
        enabled = bool(tools.load_config()["auto_reboot"]["enabled"])
        header()
        print()
        section("\u2699\ufe0f  AUTO-REBOOT TASK")
        print("Current Status: %s" % ("Enabled" if enabled else "Disabled"))
        print(item(1, "Enable Daily Reboot (00:00 midnight)"))
        print(item(2, "Disable Auto-Reboot"))
        print(item(0, "Return"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            if not _ro_blocked():
                _safe(lambda: tools.auto_reboot_set(True, "00:00"),
                      do_pause=False)
            pause()
        elif choice == "2":
            if not _ro_blocked():
                _safe(lambda: tools.auto_reboot_set(False), do_pause=False)
            pause()
        else:
            print(c("red", "Invalid option"))

def backup_flow():
    print(c("green", "✅ Backup: " + backup.create_backup()))

def restore_flow():
    if _ro_blocked(): return
    items = backup.list_backups()
    if not items:
        print(c("yellow", "No backups yet.")); return
    for i, b in enumerate(items, 1):
        print(" [%d] %s (%s)" % (i, b, system.fmt_bytes(os.path.getsize(b))))
    sel = prompt("Select backup (0 cancel): ")
    if sel.isdigit() and 1 <= int(sel) <= len(items):
        if ask("Type RESTORE to confirm") == "RESTORE":
            summary = backup.restore_backup(items[int(sel) - 1])
            print(c("green", "✅ Restored (system users: group %s, "
                    "created %s, updated %s, skipped %s)"
                    % (summary["group"],
                       ",".join(summary["created"]) or "-",
                       ",".join(summary["updated"]) or "-",
                       ",".join(summary["skipped"]) or "-")))
        else:
            print("Cancelled.")
    else:
        print("Cancelled.")

def cleanup_expired_flow():
    if _ro_blocked(): return
    now = int(time.time())
    expired = [u for u in db.list_users() if u["expires_at"] <= now]
    if not expired:
        print(c("green", "✅ No expired users.")); return
    print(c("yellow", "Expired users (%d):" % len(expired)))
    for u in expired:
        print("  %-18s expired %s%s" % (u["username"],
              system.fmt_expiry(u["expires_at"]), " (locked)" if u["locked"] else ""))
    if ask("Type DELETE to delete all listed") != "DELETE":
        print("Cancelled."); return
    for u in expired:
        print(users.delete_user(u["username"])[1])

UPDATE_URL = ("https://codeload.github.com/khine-khine/illumoria-manager"
              "/tar.gz/refs/heads/main")

def _version_in(src_dir):
    try:
        with open(os.path.join(src_dir, "app", "menu.py")) as f:
            m = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M)
        return m.group(1) if m else "?"
    except Exception:
        return "?"

def tarball_update(confirm=True):
    if _ro_blocked(): return False
    """Auto-update without git: download latest main tarball, extract to
    temp, run its install.sh (idempotent: DB/users/protocols/license/
    domain kept). Download/extract failure keeps the old version —
    nothing is overwritten until a valid new tree is in hand."""
    url = os.environ.get("ILLUMORIA_UPDATE_URL", UPDATE_URL)
    print("Current version: " + VERSION)
    print("Update source: " + url)
    if confirm and ask("Type YES to download + update (sshd restarts briefly)") != "YES":
        print("Cancelled."); return False
    tmp = tempfile.mkdtemp(prefix="illumoria-update-")
    try:
        tarball = os.path.join(tmp, "repo.tar.gz")
        print("Downloading latest version...")
        r = subprocess.run(["curl", "-fL", "--progress-bar",
                            "--connect-timeout", "15", "--max-time", "300",
                            "-o", tarball, url])
        if r.returncode != 0 or not os.path.isfile(tarball) \
                or os.path.getsize(tarball) == 0:
            print(c("red", "❌ Download failed — old version " + VERSION
                    + " kept, nothing changed."))
            return False
        print("Downloaded %s. Extracting..." % system.fmt_bytes(os.path.getsize(tarball)))
        r = subprocess.run(["tar", "-xzf", tarball, "-C", tmp],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True)
        src = None
        if r.returncode == 0:
            for name in sorted(os.listdir(tmp)):
                d = os.path.join(tmp, name)
                if os.path.isdir(d) and os.path.isfile(os.path.join(d, "install.sh")) \
                        and os.path.isfile(os.path.join(d, "manager.py")) \
                        and os.path.isdir(os.path.join(d, "app")):
                    src = d; break
        if not src:
            print(c("red", "❌ Extract failed / invalid package — old version "
                    + VERSION + " kept, nothing changed."))
            return False
        new_version = _version_in(src)
        print("Version: %s -> %s" % (VERSION, new_version))
        print("Installing update (DB/users/protocols/license/domain kept)...")
        r = subprocess.run(["bash", os.path.join(src, "install.sh")])
        if r.returncode != 0:
            print(c("red", "❌ install.sh failed (exit %d) — check output above."
                    % r.returncode))
            return False
        after = _version_in("/opt/illumoria-manager")
        print(c("green", "✅ Updated: %s -> %s. Restart menu to load new version."
                % (VERSION, after)))
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def update_flow():
    if _ro_blocked(): return
    candidates = [os.environ.get("ILLUMORIA_SRC", ""), "/opt/illumoria-manager",
                  "/root/illumoria-manager", os.path.expanduser("~/illumoria-manager")]
    repo = next((d for d in candidates if d and os.path.isdir(os.path.join(d, ".git"))), None)
    if not repo:
        # One-click installs have no git checkout: tarball auto-update.
        tarball_update()
        return
    print("Git checkout: " + repo)
    r = subprocess.run(["git", "-C", repo, "fetch", "--quiet"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    if r.returncode == 0:
        behind = subprocess.run(
            ["git", "-C", repo, "rev-list", "--count", "HEAD..@{u}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True).stdout.strip()
        print("Update check: %s new commit(s) available" % (behind or "?"))
        if behind == "0":
            print(c("green", "✅ Already up to date (" + VERSION + ")"))
            return
    else:
        print(c("yellow", "⚠️ Update check failed (offline/auth?) — pull may still work"))
    if ask("Type YES to git pull + reinstall (sshd restarts briefly)") != "YES":
        print("Cancelled."); return
    r = subprocess.run(["git", "-C", repo, "pull", "--ff-only"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    print(r.stdout)
    if r.returncode != 0:
        print(c("red", "❌ git pull failed")); return
    r = subprocess.run(["bash", os.path.join(repo, "install.sh")],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True)
    print(r.stdout[-2000:])
    print(c("green" if r.returncode == 0 else "red",
            "✅ Updated. Restart menu to load new version." if r.returncode == 0
            else "❌ install.sh failed"))

CRON_PATH = "/etc/cron.d/illumoria-manager"
CHECKER_CRON = ("* * * * * root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1\n"
                "@reboot root /usr/local/bin/menu --cron-check >> /var/log/illumoria-manager.log 2>&1\n")
LICENSE_CRON = "17 3 * * * root /usr/local/bin/menu license-verify >> /var/log/illumoria-manager.log 2>&1\n"
CRON_BODY = CHECKER_CRON + LICENSE_CRON

def _cron_text(path=None):
    try:
        return open(path or CRON_PATH).read()
    except OSError:
        return ""

def auto_execution_status(path=None):
    return "--cron-check" in _cron_text(path)

def write_cron(checker_on, path=None):
    """Write cron file; license daily-verify line ALWAYS kept, even
    when Auto Execution (checker) is OFF."""
    path = path or CRON_PATH
    body = (CHECKER_CRON if checker_on else "") + LICENSE_CRON
    # preserve any other lines an admin added
    for line in _cron_text(path).splitlines(True):
        if "--cron-check" not in line and "license-verify" not in line and line.strip():
            body += line if line.endswith("\n") else line + "\n"
    with open(path, "w") as f:
        f.write(body)
    os.chmod(path, 0o644)

def auto_execution_flow():
    if _ro_blocked(): return
    on = auto_execution_status()
    print("Auto Execution (checker cron: expiry/quota/conn-limit): %s"
          % ("ON" if on else "OFF"))
    onoff = ask("Enable auto execution? (y/n, blank to cancel)", "")
    if not onoff:
        print("Cancelled."); return
    if onoff.lower().startswith("y"):
        write_cron(True)
        print(c("green", "✅ Auto Execution ON (every 1 min + reboot)"))
    else:
        write_cron(False)  # license-verify line stays
        print(c("yellow", "⚠️ Auto Execution OFF — expiry/quota/conn-limit no longer enforced"))

def uninstall_flow():
    if _ro_blocked(): return False
    print(c("red", "⚠️ DANGER: uninstall Illumoria Manager"))
    print("Removes: manager code, menu command, protocol services/units,")
    print("checker cron, sshd drop-ins. Managed user accounts are KEPT")
    print("(their login shell will stop working). DB/config in")
    print("/etc/illumoria-manager are KEPT for reinstall.")
    if ask("Type UNINSTALL to continue") != "UNINSTALL":
        print("Cancelled."); return False
    if ask("Are you sure? Type DELETE to uninstall") != "DELETE":
        print("Cancelled."); return False
    purge = ask("Also purge DB/config in /etc/illumoria-manager? (y/n)", "n") \
        .lower() in ("y", "yes")
    units = [r[5] for r in protocols.PROTOCOLS if r[5]] + [
        "illumoria-openvpn-tcp", "illumoria-ws-proxy-wss", "illumoria-anti-torrent"]
    for unit in sorted(set(units)):
        subprocess.run(["systemctl", "disable", "--now", unit],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for base in ("/etc/systemd/system/%s.service", "/lib/systemd/system/%s.service"):
            try:
                os.remove(base % unit)
            except OSError:
                pass
    for path in (CRON_PATH, "/etc/cron.d/illumoria-auto-backup",
                 "/etc/cron.d/illumoria-auto-reboot",
                 "/etc/ssh/sshd_config.d/illumoria-manager.conf",
                 "/etc/ssh/sshd_config.d/illumoria-ports.conf",
                 "/usr/local/bin/menu", "/usr/local/bin/illumoria-shell"):
        try:
            os.remove(path)
        except OSError:
            pass
    shutil.rmtree("/opt/illumoria-manager", ignore_errors=True)
    if purge:
        shutil.rmtree("/etc/illumoria-manager", ignore_errors=True)
        shutil.rmtree("/var/lib/illumoria-manager", ignore_errors=True)
    subprocess.run(["systemctl", "daemon-reload"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(c("green", "✅ Uninstalled. Managed users kept%s."
            % ("; DB/config purged" if purge else " + /etc/illumoria-manager kept")))
    print("Note: sshd still running with old config until next restart.")
    return True

def _safe(fn, do_pause=True):
    try:
        print(fn())
    except Exception as e:
        print(c("red", "❌ %s" % e))
    if do_pause:
        pause()

def traffic_flow():
    return tools.ensure_vnstat() + "\n" + tools.traffic_report()

def _ask_port(label, default):
    """Port prompt: blank=default, 0=cancel (None), invalid=None."""
    sel = ask("%s (0 to cancel)" % label, str(default))
    if sel == "0":
        return None
    if not sel.isdigit() or not (1 <= int(sel) <= 65535):
        print(c("red", "Invalid port")); return None
    return int(sel)

def _ask_yn(label, default="n"):
    sel = ask(label, default).lower()
    if sel == "0":
        return None
    if sel not in ("y", "yes", "n", "no"):
        print(c("red", "Invalid option")); return None
    return sel in ("y", "yes")


def _flag(code):
    return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in code)

def _psiphon_install_opts():
    """Reference-style Psiphon install: protocol ports (0=disable) with
    busy-port holder warning + re-prompt, location list, port checks."""
    print("--- 🚀 Installing Psiphon Server ---")
    print("🛡️ Protocol ports (0 = disable a protocol, q = cancel):")
    opts, chosen = {}, {}
    for key, label, _proto, transport, default in protocols.PSIPHON_PROTOCOLS:
        while True:
            sel = ask("👉 %s port (%s) [default %d]"
                      % (label, transport, default), str(default))
            if sel.lower() == "q":
                return None
            if not sel.isdigit() or int(sel) > 65535:
                print(c("red", "Invalid port — enter 1-65535 or 0 to disable"))
                continue
            port = int(sel)
            if port == 0:
                opts[key + "_port"] = 0
                break
            if port in chosen:
                print(c("red", "⚠️ Port %d already chosen for %s — "
                        "psiphond needs distinct port numbers"
                        % (port, chosen[port])))
                continue
            holder = protocols.port_holder(port, transport)
            if holder and holder != "psiphond":
                print(c("yellow", "⚠️ Port %d/%s is already used by %s — "
                        "choose another port or 0 to disable %s"
                        % (port, transport, holder, label)))
                continue
            opts[key + "_port"] = port
            chosen[port] = label
            break
    if not any(opts.values()):
        print(c("red", "All protocols disabled — nothing to install"))
        return None
    print("🌐 Server location (label shown in the app; use the country "
          "this VPS is in):")
    detected = protocols.detect_server_country()
    if detected:
        print("📍 Detected server country: %s %s (%s) — default"
              % (_flag(detected), protocols.country_name(detected),
                 detected))
    else:
        print("📍 Could not auto-detect server country — "
              "please pick manually.")
    print(c("yellow", protocols.psiphon_region_warning()))
    locs = protocols.PSIPHON_LOCATIONS
    for i in range(0, len(locs), 2):
        left = "[%2d] %s %s (%s)" % (i + 1, _flag(locs[i][0]),
                                     locs[i][1], locs[i][0])
        right = ""
        if i + 1 < len(locs):
            right = "[%2d] %s %s (%s)" % (i + 2, _flag(locs[i + 1][0]),
                                          locs[i + 1][1], locs[i + 1][0])
        print(" %-38s %s" % (left, right))
    print("Or type any 2-letter country code, or 'none' for no location.")
    if detected:
        default_sel = detected
        default_label = "%s %s - %s" % (
            _flag(detected), detected, protocols.country_name(detected))
    else:
        default_sel = "1"
        default_label = "🇸🇬 SG - Singapore"
    while True:
        sel = ask("👉 Select location [default %s]" % default_label,
                  default_sel)
        if sel.lower() == "q":
            return None
        if sel.isdigit() and 1 <= int(sel) <= len(locs):
            location = locs[int(sel) - 1][0]
        elif sel.lower() == "none":
            location = "none"
        elif len(sel) == 2 and sel.isalpha():
            location = sel.upper()
        else:
            print(c("red", "Invalid location — number 1-%d, 2-letter "
                    "code, or 'none'" % len(locs)))
            continue
        if detected and location != "none" and location != detected:
            print(c("yellow", protocols.psiphon_region_warning(
                location, detected)))
            confirm = ask(
                "⚠️ Label %s ထားပြီး exit က %s ပဲ ထွက်မှာ သေချာလား? "
                "Continue with label %s while exit country is %s? "
                "[y/N]" % (location, detected, location, detected),
                "n").lower()
            if confirm not in ("y", "yes"):
                print("Location ပြန်ရွေးပါ / Please choose again.")
                continue
        opts["location"] = location
        break
    for key, label, _proto, transport, _default in protocols.PSIPHON_PROTOCOLS:
        port = opts[key + "_port"]
        if not port:
            continue
        print("🔍 Checking if port %d is available..." % port)
        holder = protocols.port_holder(port, transport)
        if holder and holder != "psiphond":
            print(c("red", "❌ Port %d/%s is used by %s"
                    % (port, transport, holder)))
            return None
        print(c("green", "✅ Port %d is free to use." % port))
        print(protocols.firewall_note())
    print("⚙️ Setting up Psiphon server...")
    return opts

_ENGINE_LABELS = {
    "udp-custom": ("Illumoria equivalent (own ILLU-UDP1 relay)",
                   "Official ePro UDP Custom binary"),
    "zivpn": ("Illumoria equivalent (own ILLU-ZI1 tunnel)",
              "Official ZiVPN binary"),
    "hcr": ("Illumoria equivalent (own plain/TLS tunnel)",
            "Official HCR Server binary"),
}

def _ask_engine(name):
    """Official binary vs Illumoria equivalent. Returns opts dict
    (engine [+ official_confirm]) or None to cancel. Equivalent is
    the default; official needs the warning + explicit opt-in."""
    equivalent_label, official_label = _ENGINE_LABELS[name]
    print("Select engine:")
    print(item(1, equivalent_label))
    print(item(2, official_label + " (closed third-party, download at install)"))
    print(item(0, "Cancel"))
    sel = ask("Enter engine number", "1")
    if sel == "0":
        return None
    if sel == "1":
        return {"engine": "equivalent"}
    if sel != "2":
        print(c("red", "Invalid option")); return None
    print(c("yellow", official.warning_text(name)))
    if ask("I understand — download and install the official binary? "
           "(y/n, blank to cancel)", "").lower() not in ("y", "yes"):
        print("Cancelled — nothing downloaded.")
        return None
    return {"engine": "official", "official_confirm": True}

def _install_opts(name):
    """single-screen install prompts. Returns opts dict, or None to cancel.
    Blank = labelled default, 0 = cancel."""
    if name == "ws-proxy":
        print("Select Websockets Proxy version:")
        print(item(1, "v1.2-RustFast"))
        print(item(2, "v1"))
        print(item(3, "v0-WebSockets"))
        print(item(0, "Cancel"))
        vsel = ask("Enter version number", "1")
        if vsel == "0":
            return None
        if vsel not in ("1", "2", "3"):
            print(c("red", "Invalid option")); return None
        # Backend engines: v1 (header target port) | legacy (SSH only).
        # v1.2-RustFast/v1 both run the own v1 engine (no Rust binary
        # bundled); v0-WebSockets is the legacy engine.
        version = "legacy" if vsel == "3" else "v1"
        if vsel == "1":
            print(c("dim", "(v1.2-RustFast runs the own v1 engine)"))
        print("Select mode:")
        print(item(1, "WS only"))
        print(item(2, "WSS only (TLS)"))
        print(item(3, "Both WS + WSS"))
        print(item(0, "Cancel"))
        sel = ask("Enter mode number", "3")
        modes = {"1": "ws", "2": "wss", "3": "both"}
        if sel == "0":
            return None
        if sel not in modes:
            print(c("red", "Invalid option")); return None
        opts = {"mode": modes[sel], "version": version}
        if modes[sel] in ("ws", "both"):
            default = ",".join(str(x) for x in protocols.ws_ports())
            raw = ask("Enter WS listen port(s), comma-separated "
                      "(0 to cancel)", default)
            if raw == "0":
                return None
            ports = []
            for x in raw.split(","):
                x = x.strip()
                if not x.isdigit() or not (1 <= int(x) <= 65535):
                    print(c("red", "Invalid port: " + x)); return None
                if int(x) not in ports:
                    ports.append(int(x))
            for x in ports:
                holder = protocols.port_holder(x, "tcp")
                if holder and holder not in ("python3", "python"):
                    print(c("red", "❌ Port %d/tcp is already used by %s "
                            "— choose another port." % (x, holder)))
                    return None
                print(c("green", "✅ Port %d is free to use." % x))
            opts["ports"] = ports
        if modes[sel] in ("wss", "both"):
            p = _ask_port("Enter WSS port", protocols.wss_port())
            if p is None:
                return None
            holder = protocols.port_holder(p, "tcp")
            if holder and holder not in ("python3", "python"):
                print(c("red", "❌ Port %d/tcp is already used by %s "
                        "— choose another port." % (p, holder)))
                return None
            opts["wss_port_"] = p
        return opts
    if name == "openvpn":
        print("Select OpenVPN protocol:")
        print(item(1, "UDP only"))
        print(item(2, "TCP only"))
        print(item(3, "UDP + TCP"))
        print(item(0, "Cancel"))
        sel = ask("Enter protocol number", "1")
        modes = {"1": "udp", "2": "tcp", "3": "both"}
        if sel == "0":
            return None
        if sel not in modes:
            print(c("red", "Invalid option")); return None
        opts = {"mode": modes[sel]}
        if modes[sel] in ("udp", "both"):
            p = _ask_port("Enter OpenVPN UDP port", protocols.openvpn_udp_port())
            if p is None:
                return None
            opts["udp_port"] = p
        if modes[sel] in ("tcp", "both"):
            p = _ask_port("Enter OpenVPN TCP port", protocols.openvpn_tcp_port())
            if p is None:
                return None
            opts["tcp_port"] = p
        return opts
    if name == "hcr":
        engine_opts = _ask_engine(name)
        if engine_opts is None:
            return None
        p = _ask_port("Enter HCR server port", protocols.hcr_port())
        if p is None:
            return None
        if engine_opts["engine"] == "official":
            print("Official HCR: transport auto (TLS+plain), "
                  "self-signed cert — no TLS on/off choice.")
            return dict(engine_opts, port=p)
        tls = _ask_yn("Enable TLS? (y/n, 0 to cancel)", "n")
        if tls is None:
            return None
        return dict(engine_opts, port=p, tls=tls)
    if name == "ssl-tunnel":
        p = _ask_port("Enter the port for the SSL tunnel", protocols.ssl_port())
        return None if p is None else {"port": p}
    if name == "dnstt":
        print("DNSTT forward traffic to:")
        print(item(1, "SSH (port 22)"))
        print(item(2, "V2Ray/custom backend port"))
        print(item(0, "Cancel"))
        sel = ask("Enter your choice", "2")
        if sel == "0":
            return None
        if sel == "1":
            backend = 22
        elif sel == "2":
            backend = _ask_port("Enter backend port", 8787)
            if backend is None:
                return None
        else:
            print(c("red", "Invalid option")); return None
        ns = ask("SlowDNS NS domain (0 to cancel)",
                 protocols.dnstt_ns_domain())
        if ns == "0" or not ns:
            return None
        print("DNS note: NS record for %s must point to this server; "
              "menu [16] creates it with your own Cloudflare token." % ns)
        return {"backend_port": backend, "ns_domain": ns}
    if name in ("udp-custom", "zivpn"):
        engine_opts = _ask_engine(name)
        if engine_opts is None:
            return None
        if engine_opts["engine"] == "official":
            rng = ("UDP 1-65535 except busy/fixed ports -> 36712"
                   if name == "udp-custom"
                   else "UDP 6000-50000 -> 5667")
            dnat = _ask_yn("Enable manager DNAT (%s)? (y/n, 0 to cancel)"
                           % rng, "y")
            if dnat is None:
                return None
            return dict(engine_opts, dnat=dnat)
        pw = ask("Shared passwords separated by commas "
                 "(blank = SSH account auth only, 0 to cancel)", "")
        if pw == "0":
            return None
        passwords = [x.strip() for x in pw.split(",") if x.strip()]
        rng = "all UDP" if name == "udp-custom" else "UDP 6000-50000"
        dnat = _ask_yn("Enable DNAT (%s -> relay, shadows other UDP "
                       "services)? (y/n, 0 to cancel)" % rng, "y")
        if dnat is None:
            return None
        return dict(engine_opts, passwords=passwords, dnat=dnat)
    if name == "psiphon":
        return _psiphon_install_opts()
    if name in protocols.PANELS:
        print(item(1, "Install the latest version"))
        print(item(2, "Install a specific version"))
        print(item(0, "Cancel"))
        sel = ask("Enter version choice", "1")
        if sel == "0":
            return None
        if sel == "2":
            ver = ask("Enter version tag (e.g. v3.0.0, blank to cancel)", "")
            if not ver:
                return None
            return {"version": ver}
        if sel != "1":
            print(c("red", "Invalid option")); return None
        return {"version": "latest"}
    if name == "nginx":
        p = _ask_port("Enter Nginx proxy port", protocols.nginx_port())
        return None if p is None else {"port": p}
    return {}

def _protocol_action(name, verb):
    row = next((r for r in protocols.status() if r["name"] == name), None)
    print(protocols.info(name))
    if _ro_blocked(): return
    try:
        if verb == "install":
            if row and row["active"] and name in official.OFFICIAL_PROTOCOLS:
                if ask("%s is Active (engine: %s) — reinstall / switch "
                       "engine (official binary <-> Illumoria "
                       "equivalent)? (y/n, blank to cancel)"
                       % (row["label"], protocols.engine(name)), "") \
                        .lower() not in ("y", "yes"):
                    print("Cancelled."); return
            elif row and row["active"] and name != "psiphon":
                print(c("green", "\u2705 Already Active (no reinstall needed)"))
                return
            if row and row["active"] and name == "psiphon":
                if ask("Psiphon is Active — reinstall/reconfigure "
                       "protocols, ports and location? Old config/entry "
                       "is backed up first (y/n, blank to cancel)", "") \
                        .lower() not in ("y", "yes"):
                    print("Cancelled."); return
            free = protocols.disk_free_mb()
            need = protocols.disk_min_mb(name)
            print("Disk free: %dMB (minimum required: %dMB)" % (free, need))
            if 0 <= free < need:
                print(c("red", "\u274c FAILED: not enough disk space — "
                        "install aborted, nothing changed."))
                return
            conflict = protocols.panel_conflict(name)
            if conflict:
                print(c("yellow", "\u26a0\ufe0f " + conflict))
                return
            opts = _install_opts(name)
            if opts is None:
                print("Cancelled."); return
            if name in protocols.PANELS:
                print("This downloads the official %s release tarball "
                      "(no upstream install script, no system update), "
                      "random port + credentials stored root-only."
                      % row["label"])
                if ask("Install %s? (y/n, blank to cancel)" % row["label"],
                       "").lower() not in ("y", "yes"):
                    print("Cancelled."); return
            print(c("yellow", "Installing... (may take a few minutes)"))
            print(c("green", "\u2705 SUCCESS: " + protocols.install(name, **opts)))
        else:
            if row and not row["installed"]:
                print(c("yellow", "\u2139\ufe0f %s is not installed, "
                        "nothing to do." % row["label"]))
                return
            if ask("Uninstall %s? (y/n, blank to cancel)" % name, "") \
                    .lower() not in ("y", "yes"):
                print("Cancelled."); return
            print(c("green", "\u2705 " + protocols.uninstall(name)))
    except Exception as e:
        print(c("red", "\u274c %s" % e))

def _nginx_manage():
    """reference Nginx submenu: stop/start, restart, reinstall+port,
    SSL request/renew, uninstall."""
    while True:
        print(protocols.info("nginx"))
        active = protocols.service_active("nginx")
        print(item(1, "🛑 Stop Nginx Service" if active else "▶️ Start Nginx Service"))
        print(item(2, "🔄 Restart Nginx Service"))
        print(item(3, "⚙️ Re-install/Re-configure (Change Ports)"))
        print(item(4, "🔒 Request/Renew SSL (Let's Encrypt)"))
        print(item(5, "🔥 Uninstall/Purge Nginx"))
        print(item(0, "↩️  Return to previous menu"))
        choice = prompt()
        try:
            if choice == "0":
                return
            elif _ro_blocked():
                pass
            elif choice == "1":
                print(protocols.service_action(
                    "nginx", "stop" if active else "start"))
            elif choice == "2":
                print(protocols.service_action("nginx", "restart"))
            elif choice == "3":
                opts = _install_opts("nginx")
                if opts is None:
                    print("Cancelled.")
                else:
                    print("Disk free: %dMB (minimum required: %dMB)"
                          % (protocols.disk_free_mb(),
                             protocols.disk_min_mb("nginx")))
                    print(c("yellow", "Installing... (may take a few minutes)"))
                    print(c("green", "✅ SUCCESS: "
                            + protocols.install("nginx", **opts)))
            elif choice == "4":
                if ask("Request/renew Let's Encrypt cert for %s? "
                       "(WS proxy :80 pauses briefly) (y/n)" % protocols.DOMAIN,
                       "").lower() in ("y", "yes"):
                    print(protocols.install("letsencrypt"))
                else:
                    print("Cancelled.")
            elif choice == "5":
                _protocol_action("nginx", "uninstall")
                return
            else:
                print(c("red", "Invalid option"))
        except Exception as e:
            print(c("red", "❌ %s" % e))
        pause()

# (number, emoji, label, protocol name, verb) in exact reference manager
# v1.0.17 screen order (France live findings): 1-11, 16/17 ZiVPN, 22/23
# HCR, 18-21 Psiphon/OpenVPN, 24/25 OpenVPN Payload Proxy, panels
# 12-15 last. HCR/OpenVPN/Psiphon ports in labels are dynamic.
# DT Proxy is NOT here — it lives on main menu [13], like reference.
_PROTOCOL_ROWS = [
    (1, "\U0001F680", "Install badvpn (UDP 7300)", "badvpn", "install"),
    (2, "\U0001F5D1\uFE0F", "Uninstall badvpn", "badvpn", "uninstall"),
    (3, "\U0001F680", "Install udp-custom", "udp-custom", "install"),
    (4, "\U0001F5D1\uFE0F", "Uninstall udp-custom", "udp-custom", "uninstall"),
    (5, "\U0001F512", "Install SSL Tunnel (Port 444)", "ssl-tunnel", "install"),
    (6, "\U0001F5D1\uFE0F", "Uninstall SSL Tunnel", "ssl-tunnel", "uninstall"),
    (7, "\U0001F4E1", "Install/View DNSTT (Port 53)", "dnstt", "install"),
    (8, "\U0001F5D1\uFE0F", "Uninstall DNSTT", "dnstt", "uninstall"),
    (9, "\U0001F985", "Install Websockets Proxy (Select Version)", "ws-proxy", "install"),
    (10, "\U0001F5D1\uFE0F", "Uninstall Websockets Proxy", "ws-proxy", "uninstall"),
    (11, "\U0001F310", "Install/Manage Nginx Proxy (80/443)", "nginx", "manage"),
    (16, "\U0001F6E1\uFE0F", "Install ZiVPN (UDP 5667)", "zivpn", "install"),
    (17, "\U0001F5D1\uFE0F", "Uninstall ZiVPN", "zivpn", "uninstall"),
    (22, "\U0001F680", "Install HCR Server (Port 8080)", "hcr", "install"),
    (23, "\U0001F5D1\uFE0F", "Uninstall HCR Server", "hcr", "uninstall"),
    (18, "\U0001F6E1\uFE0F", "Install Psiphon Server", "psiphon", "install"),
    (19, "\U0001F5D1\uFE0F", "Uninstall Psiphon Server", "psiphon", "uninstall"),
    (20, "\U0001F6E1\uFE0F", "Install OpenVPN Server (UDP 1194)", "openvpn", "install"),
    (21, "\U0001F5D1\uFE0F", "Uninstall OpenVPN Server", "openvpn", "uninstall"),
    (24, "\U0001F6E1\uFE0F", "Install OpenVPN Payload Proxy (Port 2053)", "ovpn-payload", "install"),
    (25, "\U0001F5D1\uFE0F", "Uninstall OpenVPN Payload Proxy", "ovpn-payload", "uninstall"),
]
_PANEL_ROWS = [
    (12, "\U0001F4BB", "Install X-UI Panel", "x-ui", "install"),
    (13, "\U0001F5D1\uFE0F", "Uninstall X-UI Panel", "x-ui", "uninstall"),
    (14, "\U0001F4BB", "Install 3X-UI Panel", "3x-ui", "install"),
    (15, "\U0001F5D1\uFE0F", "Uninstall 3X-UI Panel", "3x-ui", "uninstall"),
]

def _psiphon_label(row):
    """'Install Psiphon Server (\U0001F1FA\U0001F1F8 US, OSSH 8443)' when the
    installed location/OSSH port are known, else the plain label."""
    if not row or not row.get("installed"):
        return "Install Psiphon Server"
    try:
        loc = protocols.psiphon_location()
    except Exception:
        loc = None
    try:
        ossh = (protocols.psiphon_ports() or {}).get("ossh")
    except Exception:
        ossh = None
    if loc and len(loc) == 2 and loc.isalpha() and ossh:
        return "Install Psiphon Server (%s %s, OSSH %d)" % (
            _flag(loc.upper()), loc.upper(), ossh)
    if loc and len(loc) == 2 and loc.isalpha():
        return "Install Psiphon Server (%s %s)" % (
            _flag(loc.upper()), loc.upper())
    if ossh:
        return "Install Psiphon Server (OSSH %d)" % ossh
    return "Install Psiphon Server"

def protocol_menu():
    """reference-style single column, header repeated, status
    right-aligned. Panels show (Not Installed) when absent."""
    by_num = {r[0]: r for r in _PROTOCOL_ROWS + _PANEL_ROWS}
    while True:
        header()
        print()
        section("\U0001F50C PROTOCOL & PANEL MANAGEMENT")
        status = {r["name"]: r for r in protocols.status()}
        width = min(term_width(), 78)
        print(c("orange", "  --- TUNNELLING PROTOCOLS---"))
        for num, emoji, label, name, verb in _PROTOCOL_ROWS:
            if name == "hcr":
                label = label.replace("8080", str(protocols.hcr_port()))
            elif name == "openvpn":
                label = label.replace(
                    "1194", str(protocols.openvpn_udp_port()))
            elif name == "ssl-tunnel":
                label = label.replace(
                    "(Port 444)", "(Port %d)" % protocols.ssl_port())
            elif name == "psiphon" and verb == "install":
                label = _psiphon_label(status.get(name))
            line = " " + c("cyan", "[%2d ]" % num) + " " + emoji + " " + c("green", label)
            if verb in ("install", "manage"):
                state = ("(Active)" if (status.get(name) or {}).get("active")
                         else "(Inactive)")
                line = _pad(line, width - len(state)) + c("grey", state)
            print(line)
        print(c("orange", "  --- \U0001F4BB MANAGEMENT PANELS ---"))
        for num, emoji, label, name, verb in _PANEL_ROWS:
            line = " " + c("cyan", "[%2d ]" % num) + " " + emoji + " " + c("green", label)
            if verb == "install":
                row = status[name]
                state = ("(Active)" if row["active"] else
                         "(Inactive)" if row["installed"]
                         else "(Not Installed)")
                line = _pad(line, width - len(state)) + c("grey", state)
            print(line)
        print(c("purple", "~" * width))
        print(item(0, "\u21A9\uFE0F  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice.isdigit() and int(choice) in by_num:
            _num, _emoji, _label, name, verb = by_num[int(choice)]
            if verb == "manage":
                _nginx_manage()
            else:
                _protocol_action(name, verb)
            pause()
        else:
            print(c("red", "Invalid option"))

def dt_proxy_menu():
    """Main menu [13], single-screen numbering 1/2/3/0."""
    while True:
        header()
        print()
        row = next(r for r in protocols.status() if r["name"] == "dt-proxy")
        state = ("Active" if row["active"] else
                 "Inactive" if row["installed"] else "Not Installed")
        section("DT Proxy Management (%s)" % state)
        print(c("yellow", official.DTUNNEL_NOTE))
        for warning in official.dtunnel_defensive_warnings():
            print(c("red", warning))
        print(item(1, "Install DT Tunnel (Mod + Proxy)"))
        print(item(2, "Launch DT Tunnel Management Menu"))
        print(item(3, "Uninstall DT Tunnel (Mod + Proxy)"))
        print(item(0, "\u21A9\uFE0F  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            _protocol_action("dt-proxy", "install"); pause()
        elif choice == "2":
            _dt_manage()
        elif choice == "3":
            _protocol_action("dt-proxy", "uninstall"); pause()
        else:
            print(c("red", "Invalid option"))

def _dt_manage():
    while True:
        print(protocols.info("dt-proxy"))
        active = protocols.service_active("illumoria-dt-proxy")
        print(item(1, "🛑 Stop DT Tunnel" if active else "▶️ Start DT Tunnel"))
        print(item(2, "🔄 Restart DT Tunnel"))
        print(item(0, "↩️  Return"))
        choice = prompt()
        if choice == "0":
            return
        elif _ro_blocked():
            pause()
        elif choice == "1":
            print(protocols.service_action(
                "illumoria-dt-proxy", "stop" if active else "start")); pause()
        elif choice == "2":
            print(protocols.service_action("illumoria-dt-proxy", "restart")); pause()
        else:
            print(c("red", "Invalid option"))

def user_menu():
    """Old submenu mode (kept as ui_mode=submenu option)."""
    while True:
        header()
        print()
        section("👤 USER MANAGEMENT")
        for num, label in [(1, "Create Account"), (2, "Create Trial Account"),
                           (3, "List Accounts"), (4, "Delete Account(s)"),
                           (5, "Lock Account(s)"), (6, "Unlock Account(s)"),
                           (7, "Renew Account(s)"), (8, "Bulk Create Accounts"),
                           (9, "Edit Account"), (10, "Generate Client Config"),
                           (11, "Banner Options")]:
            print(item(num, label))
        print(item(0, "↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            create_flow(); pause()
        elif choice == "2":
            create_flow(trial=True); pause()
        elif choice == "3":
            list_flow(); pause()
        elif choice in ("4", "5", "6", "7"):
            batch_user_flow({"4": "delete", "5": "lock", "6": "unlock", "7": "renew"}[choice]); pause()
        elif choice == "8":
            bulk_flow(); pause()
        elif choice == "9":
            edit_flow(); pause()
        elif choice == "10":
            config_flow(); pause()
        elif choice == "11":
            banner_flow()
        else:
            print(c("red", "Invalid option"))

def backup_menu():
    while True:
        header()
        print()
        section("💾 BACKUP & RESTORE")
        print(" " + tools.auto_backup_status())
        print(item(1, "Create Backup"))
        print(item(2, "List Backups"))
        print(item(3, "Restore Backup"))
        print(item(4, "Auto Backup ON/OFF + Schedule"))
        print(item(0, "↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            backup_flow(); pause()
        elif choice == "2":
            items = backup.list_backups()
            if not items:
                print(c("yellow", "No backups yet."))
            for i, b in enumerate(items, 1):
                print(" [%d] %s (%s)" % (i, b, system.fmt_bytes(os.path.getsize(b))))
            pause()
        elif choice == "3":
            restore_flow(); pause()
        elif choice == "4":
            auto_backup_flow(); pause()
        else:
            print(c("red", "Invalid option"))

def auto_backup_flow():
    ab = tools.load_config()["auto_backup"]
    print(tools.auto_backup_status())
    if _ro_blocked(): return
    onoff = ask("Enable auto backup? (y/n, blank to cancel)", "")
    if not onoff:
        print("Cancelled."); return
    when = ask("Daily time HH:MM", ab["time"])
    keep = ask("Keep last N backups", str(ab["keep"]))
    try:
        print(c("green", "✅ " + tools.auto_backup_set(
            onoff.lower().startswith("y"), when, int(keep))))
    except Exception as e:
        print(c("red", "❌ %s" % e))

def system_menu():
    """More Tools: extras not on the reference main screen."""
    while True:
        cfg = tools.load_config()
        header()
        print()
        section("🖥️  MORE TOOLS")
        print(item(1, "📊 Traffic Monitor (vnstat + top users)"))
        print(item(2, "📡 Live Bandwidth"))
        print(item(3, "👥 Online Users / Kick"))
        print(item(4, "🚫 Anti-Torrent: %s" % ("ON" if cfg["anti_torrent"] else "OFF")))
        print(item(5, "⚡ Speedtest"))
        print(item(6, "🖥️  System Info (disk/RAM/CPU)"))
        print(item(7, "🔧 Service Status"))
        print(item(8, "🔄 Restart a Service"))
        print(item(9, "📜 Logs (manager / ssh)"))
        print(item(10, "⏰ Auto Reboot: %s" % (
            ("ON " + cfg["auto_reboot"]["time"]) if cfg["auto_reboot"]["enabled"] else "OFF")))
        print(item(11, "🎨 Menu Theme: %s" % cfg["theme"]))
        print(item(12, "🌐 Domain: %s" % cfg["domain"]))
        print(item(13, "🩺 Run Checker Now (expiry/quota/conn)"))
        print(item(14, "🖥️  UI Mode: %s (single/submenu)" % cfg.get("ui_mode", "single")))
        print(item(15, "☁️  Cloudflare Domain Auto-Setup"))
        print(item(16, "💾 Auto Backup: %s" % tools.auto_backup_status()))
        print(item(17, "💾 Backup & Restore Menu"))
        print(item(18, "🤖 Telegram Management Bot"))
        print(item(19, "🌐 ZiVPN Web Panel"))
        print(item(0, "↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice in ("4", "8", "10", "11", "12", "13", "14", "15", "16", "18", "19") \
                and _ro_blocked():
            pause()
        elif choice == "1":
            _safe(traffic_flow)
        elif choice == "2":
            _safe(lambda: tools.live_bandwidth(samples=5))
        elif choice == "3":
            print(tools.online_report())
            rows = tools.online_users()
            if rows and lic.read_only():
                _ro_blocked()
            elif rows:
                for i, r in enumerate(rows, 1):
                    print(" [%d] Kick %s" % (i, r["username"]))
                sel = prompt("Kick which? (0 = none): ")
                if sel.isdigit() and 1 <= int(sel) <= len(rows):
                    print(tools.kick_user(rows[int(sel) - 1]["username"]))
            pause()
        elif choice == "4":
            anti_torrent_flow(); pause()
        elif choice == "5":
            print(c("yellow", "Running speedtest..."))
            _safe(tools.speedtest)
        elif choice == "6":
            _safe(tools.sysinfo)
        elif choice == "7":
            _safe(tools.services_report)
        elif choice == "8":
            for i, unit in enumerate(tools.SERVICE_UNITS, 1):
                print(" [%2d] %s" % (i, unit))
            sel = prompt("Restart which? (0 cancel): ")
            if sel.isdigit() and 1 <= int(sel) <= len(tools.SERVICE_UNITS):
                unit = tools.SERVICE_UNITS[int(sel) - 1]
                if ask("Type YES to restart %s" % unit) == "YES":
                    _safe(lambda: tools.restart_service(unit))
                else:
                    print("Cancelled."); pause()
            else:
                pause()
        elif choice == "9":
            from . import logs as logmod
            which = ask("Which log? (manager/ssh)", "manager")
            level = ask("Level (ALL/ERROR/WARN/INFO)", "ALL")
            search = ask("Search (blank = none)", "")
            print(logmod.report(which if which in ("manager", "ssh") else "manager",
                                level, search or None))
            if ask("Export to file? (y/n)", "n") == "y":
                print("Saved: " + logmod.export(which, level, search or None))
            pause()
        elif choice == "10":
            auto_reboot_flow()
        elif choice == "11":
            names = list(tools.THEMES)
            for i, name in enumerate(names, 1):
                mark = " (current)" if name == cfg["theme"] else ""
                print(" [%d] %s%s" % (i, name, mark))
            sel = prompt("Select theme (0 cancel): ")
            if sel.isdigit() and 1 <= int(sel) <= len(names):
                tools.set_config("theme", names[int(sel) - 1])
                print(c("green", "✅ Theme: " + names[int(sel) - 1]))
            pause()
        elif choice == "12":
            domain = ask("Domain (blank to cancel)", "")
            if domain:
                _safe(lambda: tools.set_domain(domain))
            else:
                print("Cancelled."); pause()
        elif choice == "13":
            from . import checker
            checker.cron_check(verbose=True); pause()
        elif choice == "14":
            mode = ask("UI mode (single/submenu, blank to cancel)", "")
            if mode in ("submenu", "single"):
                tools.set_config("ui_mode", mode)
                print(c("green", "✅ UI mode: " + mode + " (applies at main menu)"))
            elif mode:
                print(c("red", "Invalid mode"))
            else:
                print("Cancelled.")
            pause()
        elif choice == "15":
            cf_flow(); pause()
        elif choice == "16":
            auto_backup_flow(); pause()
        elif choice == "17":
            backup_menu()
        elif choice == "18":
            from . import tgbot
            print(tgbot.status())
            if ask("Setup bot? (y/n)", "n") == "y":
                token = ask("Bot token (from BotFather)", "")
                admins = ask("Admin Telegram IDs (comma)", "")
                report = ask("Scheduled report (daily/weekly/off)", "daily")
                if token and admins:
                    print(tgbot.setup(token, [x.strip() for x in admins.split(",") if x.strip()], report))
            pause()
        elif choice == "19":
            from . import webpanel
            print(webpanel.status())
            if ask("Setup web panel? (y/n)", "n") == "y":
                pw = ask("Panel password", "")
                port = ask("Port", "8888")
                if pw:
                    print(webpanel.setup(pw, int(port or 8888)))
            pause()
        else:
            print(c("red", "Invalid option"))

def _main_actions():
    return {
        "1": lambda: create_flow(),
        "2": lambda: batch_user_flow("delete"),
        "3": lambda: batch_user_flow("renew"),
        "4": lambda: batch_user_flow("lock"),
        "5": lambda: batch_user_flow("unlock"),
        "6": edit_flow,
        "7": list_flow,
        "8": config_flow,
        "9": lambda: create_flow(trial=True),
        "10": bandwidth_flow,
        "11": bulk_flow,
        "12": protocol_menu,
        "13": dt_proxy_menu,
        "14": lambda: _safe(traffic_flow, do_pause=False),
        "15": anti_torrent_flow,
        "16": cf_flow,
        "17": banner_flow,
        "18": auto_reboot_flow,
        "19": backup_flow,
        "20": restore_flow,
        "21": cleanup_expired_flow,
        "22": update_flow,
        "23": auto_execution_flow,
        "24": system_menu,
    }

_FLOW_TITLES = {
    "1": "👤 CREATE NEW USER", "2": "👤 DELETE USER",
    "3": "👤 RENEW USER ACCOUNT", "4": "👤 LOCK USER ACCOUNT",
    "5": "👤 UNLOCK USER ACCOUNT", "6": "👤 EDIT USER DETAILS",
    "7": "👤 LIST MANAGED USERS", "8": "👤 GENERATE CLIENT CONFIG",
    "9": "👤 CREATE TRIAL ACCOUNT", "10": "👤 VIEW USER BANDWIDTH",
    "11": "👤 BULK CREATE USERS", "14": "🌐 TRAFFIC MONITOR (LITE)",
    "15": "🌐 BLOCK TORRENT (ANTI-P2P)", "16": "⚙️  CLOUDFLARE FREE DOMAIN",
    "17": "⚙️  SSH BANNER CONFIG", "18": "⚙️  AUTO-REBOOT TASK",
    "19": "⚙️  BACKUP USER DATA", "20": "⚙️  RESTORE USER DATA",
    "21": "⚙️  CLEANUP EXPIRED USERS", "22": "⚙️  UPDATE SCRIPT",
    "23": "⚙️  AUTO EXECUTION",
}

def _single_screen_menu():
    """single-screen main screen: every category numbered on one screen."""
    actions = _main_actions()
    while True:
        header()
        cfg = tools.load_config()
        print()
        section("👤 USER MANAGEMENT")
        two_col([
            ((1, "Create New User"), (6, "Edit User Details")),
            ((2, "Delete User"), (7, "List Managed Users")),
            ((3, "Renew User Account"), (8, "Generate Client Config")),
            ((4, "Lock User Account"), (9, "Create Trial Account")),
            ((5, "Unlock User Account"), (10, "View User Bandwidth")),
            ((11, "Bulk Create Users"), None),
        ])
        print()
        section("🌐 VPN & PROTOCOLS")
        two_col([
            ((12, "Protocol Manager"), (14, "Traffic Monitor (Lite)")),
            ((13, "DT Proxy Manager"), (15, "Block Torrent (Anti-P2P)")),
        ])
        print()
        section("⚙️  SYSTEM SETTINGS")
        auto_exec = "Enabled" if auto_execution_status() else "Disabled"
        two_col([
            ((16, "CloudFlare Free Domain"), (19, "Backup User Data")),
            ((17, "SSH Banner Config"), (20, "Restore User Data")),
            ((18, "Auto-Reboot Task"), (21, "Cleanup Expired Users")),
            ((22, "Update Script"), None),
            ((23, "Auto Execution (%s)" % auto_exec), None),
            # [24] More Tools hidden (action kept in _main_actions)
        ])
        print()
        section("🔥 DANGER ZONE", color="red")
        if term_width() < 70:
            print(" " + c("cyan", "[99 ]") + " " + c("red", "Uninstall Script"))
            print(item(0, "Exit"))
        else:
            print(_pad(" " + c("cyan", "[99 ]") + " " + c("red", "Uninstall Script"), 39)
                  + item(0, "Exit"))
        choice = prompt()
        if choice == "0":
            print(c("cyan", "Goodbye."))
            return
        elif choice.lower() == "l":
            _activate_flow(); pause()
        elif choice == "99":
            if uninstall_flow():
                return
            pause()
        elif choice in actions:
            if choice not in ("12", "13", "17", "18", "24"):
                print()
                section(_FLOW_TITLES.get(choice, "ILLUMORIA MANAGER"))
            actions[choice]()
            if choice not in ("12", "13", "17", "18", "24"):
                pause()
        else:
            print(c("red", "Invalid option"))

def _license_gate():
    """True if menu may open. Expired/revoked/none blocks menu only;
    SSH/users/protocols keep running. Offers key entry."""
    st = lic.state()
    if st == "grace-expired":
        st = lic.verify_online()
        if st == "valid":
            return True
    if lic.read_only():
        header()
        print(c("yellow", "⚠️ License expired — read-only grace (%d day(s) "
                "left). View only, clients keep running. "
                "Press L in main menu to activate a new key."
                % lic.grace_days_left()))
        pause()
        return True
    if lic.menu_allowed():
        return True
    header()
    print(c("red", "🔑 License %s — menu ပိတ်ထားပါတယ်။" % st))
    print("SSH account/protocol တွေ ဆက် run နေပါတယ်၊ customer မပျက်ပါ။")
    print("License key အသစ် ထည့်ပါ (blank = exit):")
    try:
        key = input("Key: ").strip()
    except (EOFError, KeyboardInterrupt):
        return False
    if not key:
        return False
    ok, msg = lic.activate(key)
    print(msg)
    return ok


def main_menu():
    if not _license_gate():
        return
    if tools.load_config().get("ui_mode") == "submenu":
        while True:
            header()
            section("📋 MAIN MENU")
            print(item(1, "👤 User Management"))
            print(item(2, "🌐 Protocol & Panel Management"))
            print(item(3, "💾 Backup & Restore"))
            print(item(4, "🖥️  System Tools"))
            print(item(0, "❌ Exit"))
            choice = prompt()
            if choice == "0":
                print(c("cyan", "Goodbye."))
                return
            elif choice.lower() == "l":
                _activate_flow(); pause()
            elif choice == "1":
                user_menu()
            elif choice == "2":
                protocol_menu()
            elif choice == "3":
                backup_menu()
            elif choice == "4":
                system_menu()
            else:
                print(c("red", "Invalid option"))
        return
    _single_screen_menu()
