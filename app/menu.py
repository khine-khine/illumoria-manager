import getpass, os, subprocess, time
from . import backup, db, phase4, protocols, quota, system, tools, users

VERSION = "v0.4.0-phase4"
# old color name -> theme role
_ROLE = {"purple": "banner", "cyan": "title", "yellow": "accent",
         "green": "menu", "orange": "accent", "red": "error",
         "blue": "line", "dim": "dim"}

def c(color, text):
    theme = tools.THEMES.get(tools.load_config().get("theme", "purple"),
                             tools.THEMES["purple"])
    code = theme.get(_ROLE.get(color, "menu"), "32")
    return "\033[%sm%s\033[0m" % (code, text)

BANNER = r"""
  ___ _     _    _   _ __  __  ___  ____  ___    _
 |_ _| |   | |  | | | |  \/  |/ _ \|  _ \|_ _|  / \
  | || |   | |  | | | | |\/| | | | | |_) || |  / _ \
  | || |___| |__| |_| | |  | | |_| |  _ < | | / ___ \
 |___|_____|_____\___/|_|  |_|\___/|_| \_\___/_/   \_\
"""

def header():
    print(c("purple", BANNER))
    print(c("cyan", "        PREMIUM SSH & VPN SERVICES"))
    print(c("yellow", "        Illumoria Manager"))
    print(c("green", "        Version: " + VERSION))
    print(c("blue", "-" * 64))
    managed = len(db.list_users())
    print("OS        %-28s | Uptime: %s" % (system.os_name(), system.uptime_str()))
    print("Memory    %-28s | Online Sessions: %d" % ("%.2f%% Used" % system.mem_percent(), system.online_sessions()))
    print("Users     %-28s | Sys Load (1m): %.2f" % ("%d Managed Accounts" % managed, system.load_avg()))
    print(c("blue", "-" * 64))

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

def ask(label, default=""):
    suffix = " [%s]" % default if default != "" else ""
    try:
        v = input("%s%s: " % (label, suffix)).strip()
    except (EOFError, KeyboardInterrupt):
        return default
    return v if v else default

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

def create_flow(trial=False):
    username = ask("Username")
    password = getpass.getpass("Password: ")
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
    print(c("green" if ok else "red", ("✅ " if ok else "❌ ") + msg))

def user_menu():
    while True:
        print()
        print(c("purple", "==========[ 👤 USER MANAGEMENT ]=========="))
        print(c("green", " [ 1 ] Create Account"))
        print(c("green", " [ 2 ] Create Trial Account"))
        print(c("green", " [ 3 ] List Accounts"))
        print(c("green", " [ 4 ] Delete Account(s)"))
        print(c("green", " [ 5 ] Lock Account(s)"))
        print(c("green", " [ 6 ] Unlock Account(s)"))
        print(c("green", " [ 7 ] Renew Account(s)"))
        print(c("green", " [ 8 ] Bulk Create Accounts"))
        print(c("green", " [ 9 ] Edit Account"))
        print(c("green", " [10 ] Generate Client Config"))
        print(c("green", " [11 ] Banner Options"))
        print(c("green", " [ 0 ] ↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            create_flow(); pause()
        elif choice == "2":
            create_flow(trial=True); pause()
        elif choice == "3":
            for u in db.list_users():
                quota.sync_usage(u)
            user_table(); pause()
        elif choice in ("4", "5", "6", "7"):
            rows = user_table()
            if not rows:
                pause(); continue
            action = {"4": "delete", "5": "lock", "6": "unlock", "7": "renew"}[choice]
            picked = pick_users(rows, action)
            if choice == "7" and picked:
                days = int(ask("Add days", "30") or 30)
            for u in picked:
                if choice == "4":
                    print(users.delete_user(u["username"])[1])
                elif choice == "5":
                    print(users.lock_user(u["username"], True)[1])
                elif choice == "6":
                    print(users.lock_user(u["username"], False)[1])
                else:
                    print(users.renew_user(u["username"], days)[1])
            pause()
        elif choice == "8":
            prefix = ask("Username prefix (e.g. vip)")
            count = int(ask("How many accounts", "10") or 10)
            days = int(ask("Days", "30") or 30)
            quota_gb = float(ask("Quota GB (0=unlimited)", "0") or 0)
            conn = int(ask("Connection limit", "1") or 1)
            created, path, msg = phase4.bulk_create(prefix, count, days, quota_gb, conn)
            for username, pw in created:
                print("  %s  %s" % (username, pw))
            print(c("green" if created else "red", msg)); pause()
        elif choice in ("9", "10"):
            rows = user_table()
            if not rows:
                pause(); continue
            sel = prompt("Select account number (0 cancel): ")
            if not (sel.isdigit() and 1 <= int(sel) <= len(rows)):
                pause(); continue
            u = rows[int(sel) - 1]
            if choice == "9":
                print("Leave blank to keep current value.")
                pw = ask("New password", "")
                days = ask("Remaining days", "")
                quota_gb = ask("Quota GB (0=unlimited)", "")
                conn = ask("Connection limit", "")
                ok, msg = phase4.edit_user(
                    u["username"], password=pw or None,
                    days=int(days) if days else None,
                    quota_gb=float(quota_gb) if quota_gb else None,
                    conn_limit=int(conn) if conn else None)
                print(c("green" if ok else "red", msg))
            else:
                pw = ask("Password to include (blank = not stored)", "")
                text, path = phase4.client_config(u["username"], pw or None)
                print(text)
                if path:
                    print(c("green", "Saved to " + path))
            pause()
        elif choice == "11":
            print(phase4.banner_status())
            style = ask("Style classic/minimal/boxed", tools.load_config().get("banner_style", "classic"))
            text = ask("Custom banner text line", tools.load_config().get("banner_text", ""))
            print(c("green", "✅ " + phase4.set_banner(style, text))); pause()
        else:
            print(c("red", "Invalid option"))

def protocol_menu():
    while True:
        print()
        print(c("purple", "==========[ 🔌 PROTOCOL & PANEL MANAGEMENT ]=========="))
        print(c("orange", " --- TUNNELLING PROTOCOLS ---"))
        rows = protocols.status()
        for i, r in enumerate(rows, 1):
            state = c("green", "(Active)") if r["active"] else c("dim", "(Inactive)")
            verb = "Manage" if r["active"] else "Install"
            print(c("green", " [%2d ] %s %s" % (i, verb, r["label"])).ljust(70) + state)
        print(c("green", " [ 0 ] ↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        if not (choice.isdigit() and 1 <= int(choice) <= len(rows)):
            print(c("red", "Invalid option")); continue
        row = rows[int(choice) - 1]
        print()
        print(protocols.info(row["name"]))
        print(c("green", " [ 1 ] Install / Reinstall"))
        print(c("green", " [ 2 ] Uninstall"))
        print(c("green", " [ 0 ] ↩️  Back"))
        sub = prompt()
        try:
            if sub == "1":
                print(c("yellow", "Installing %s ... (may take a few minutes)" % row["label"]))
                print(c("green", "✅ " + protocols.install(row["name"])))
            elif sub == "2":
                print(c("green", "✅ " + protocols.uninstall(row["name"])))
        except Exception as e:
            print(c("red", "❌ %s" % e))
        pause()

def backup_menu():
    while True:
        print()
        print(c("purple", "==========[ 💾 BACKUP & RESTORE ]=========="))
        print(" " + tools.auto_backup_status())
        print(c("green", " [ 1 ] Create Backup"))
        print(c("green", " [ 2 ] List Backups"))
        print(c("green", " [ 3 ] Restore Backup"))
        print(c("green", " [ 4 ] Auto Backup ON/OFF + Schedule"))
        print(c("green", " [ 0 ] ↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            print(c("green", "✅ Backup: " + backup.create_backup())); pause()
        elif choice == "2":
            items = backup.list_backups()
            if not items:
                print(c("yellow", "No backups yet."))
            for i, b in enumerate(items, 1):
                print(" [%d] %s (%s)" % (i, b, system.fmt_bytes(os.path.getsize(b))))
            pause()
        elif choice == "3":
            items = backup.list_backups()
            for i, b in enumerate(items, 1):
                print(" [%d] %s" % (i, b))
            sel = prompt("Select backup (0 cancel): ")
            if sel.isdigit() and 1 <= int(sel) <= len(items):
                if ask("Type RESTORE to confirm") == "RESTORE":
                    backup.restore_backup(items[int(sel) - 1])
                    print(c("green", "✅ Restored"))
            pause()
        elif choice == "4":
            ab = tools.load_config()["auto_backup"]
            onoff = ask("Enable auto backup? (y/n)", "y" if ab["enabled"] else "n")
            when = ask("Daily time HH:MM", ab["time"])
            keep = ask("Keep last N backups", str(ab["keep"]))
            try:
                print(c("green", "✅ " + tools.auto_backup_set(
                    onoff.lower().startswith("y"), when, int(keep))))
            except Exception as e:
                print(c("red", "❌ %s" % e))
            pause()

def _safe(fn):
    try:
        print(fn())
    except Exception as e:
        print(c("red", "❌ %s" % e))
    pause()

def system_menu():
    while True:
        cfg = tools.load_config()
        print()
        print(c("purple", "==========[ 🖥️  SYSTEM TOOLS ]=========="))
        print(c("green", " [ 1 ] 📊 Traffic Monitor (vnstat + top users)"))
        print(c("green", " [ 2 ] 📡 Live Bandwidth"))
        print(c("green", " [ 3 ] 👥 Online Users / Kick"))
        print(c("green", " [ 4 ] 🚫 Anti-Torrent: %s" % ("ON" if cfg["anti_torrent"] else "OFF")))
        print(c("green", " [ 5 ] ⚡ Speedtest"))
        print(c("green", " [ 6 ] 🖥️  System Info (disk/RAM/CPU)"))
        print(c("green", " [ 7 ] 🔧 Service Status"))
        print(c("green", " [ 8 ] 🔄 Restart a Service"))
        print(c("green", " [ 9 ] 📜 Logs (manager / ssh)"))
        print(c("green", " [10 ] ⏰ Auto Reboot: %s" % (
            ("ON " + cfg["auto_reboot"]["time"]) if cfg["auto_reboot"]["enabled"] else "OFF")))
        print(c("green", " [11 ] 🎨 Menu Theme: %s" % cfg["theme"]))
        print(c("green", " [12 ] 🌐 Domain: %s" % cfg["domain"]))
        print(c("green", " [13 ] 🩺 Run Checker Now (expiry/quota/conn)"))
        print(c("green", " [14 ] 🖥️  UI Mode: %s (submenu/single)" % cfg.get("ui_mode", "submenu")))
        print(c("green", " [15 ] ☁️  Cloudflare Domain Auto-Setup"))
        print(c("green", " [ 0 ] ↩️  Return to Main Menu"))
        choice = prompt()
        if choice == "0":
            return
        elif choice == "1":
            def _traffic():
                print(tools.ensure_vnstat())
                return tools.traffic_report()
            _safe(_traffic)
        elif choice == "2":
            _safe(lambda: tools.live_bandwidth(samples=5))
        elif choice == "3":
            print(tools.online_report())
            rows = tools.online_users()
            if rows:
                for i, r in enumerate(rows, 1):
                    print(" [%d] Kick %s" % (i, r["username"]))
                sel = prompt("Kick which? (0 = none): ")
                if sel.isdigit() and 1 <= int(sel) <= len(rows):
                    print(tools.kick_user(rows[int(sel) - 1]["username"]))
            pause()
        elif choice == "4":
            onoff = ask("Enable anti-torrent? (y/n)",
                        "y" if cfg["anti_torrent"] else "n")
            _safe(lambda: tools.anti_torrent_set(onoff.lower().startswith("y")))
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
            which = ask("Which log? (manager/ssh)", "manager")
            _safe(lambda: tools.logs_report(which if which in ("manager", "ssh") else "manager"))
        elif choice == "10":
            ar = cfg["auto_reboot"]
            onoff = ask("Enable auto reboot? (y/n)", "y" if ar["enabled"] else "n")
            when = ask("Daily time HH:MM", ar["time"])
            _safe(lambda: tools.auto_reboot_set(onoff.lower().startswith("y"), when))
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
            domain = ask("Domain", cfg["domain"])
            _safe(lambda: tools.set_domain(domain))
        elif choice == "13":
            from . import checker
            checker.cron_check(verbose=True); pause()
        elif choice == "14":
            mode = ask("UI mode (submenu/single)", cfg.get("ui_mode", "submenu"))
            if mode in ("submenu", "single"):
                tools.set_config("ui_mode", mode)
                print(c("green", "✅ UI mode: " + mode + " (applies at main menu)"))
            else:
                print(c("red", "Invalid mode"))
            pause()
        elif choice == "15":
            print("Creates A (DNS-only) + NS records via Cloudflare API,")
            print("sets domain and issues Let's Encrypt cert.")
            domain = ask("Domain/subdomain", cfg["domain"])
            ip = ask("Server IP (blank = auto-detect)", "")
            token = getpass.getpass("Cloudflare API token (hidden, stored root-only): ").strip()
            try:
                print(phase4.cf_setup_full(token, domain, ip or None))
            except Exception as e:
                print(c("red", "❌ %s" % e))
            pause()
        else:
            print(c("red", "Invalid option"))


def _single_screen_menu():
    """404-style: every category on one screen, numbered."""
    while True:
        header()
        rows = protocols.status()
        actions = []
        def add(label, fn):
            actions.append((label, fn))
            print(c("green", " [%2d ] %s" % (len(actions), label)))
        print(c("orange", " --- USER MANAGEMENT ---"))
        add("Create Account", lambda: create_flow())
        add("Create Trial Account", lambda: create_flow(trial=True))
        add("List Accounts", lambda: user_table())
        add("User Menu (delete/lock/renew/bulk/edit/config/banner)", user_menu)
        print(c("orange", " --- PROTOCOL & PANEL ---"))
        for r in rows:
            state = "(Active)" if r["active"] else "(Inactive)"
            add("%s %s" % (r["label"], state),
                (lambda name: lambda: _protocol_action(name))(r["name"]))
        print(c("orange", " --- SYSTEM ---"))
        add("Backup & Restore", backup_menu)
        add("System Tools (traffic/theme/domain/CF/UI...)", system_menu)
        print(c("green", " [ 0 ] ❌ Exit"))
        choice = prompt()
        if choice == "0":
            print(c("cyan", "Goodbye."))
            return
        if choice.isdigit() and 1 <= int(choice) <= len(actions):
            actions[int(choice) - 1][1]()
            pause()
        else:
            print(c("red", "Invalid option"))

def _protocol_action(name):
    print(protocols.info(name))
    print(c("green", " [ 1 ] Install / Reinstall"))
    print(c("green", " [ 2 ] Uninstall"))
    print(c("green", " [ 0 ] ↩️  Back"))
    sub = prompt()
    try:
        if sub == "1":
            print(c("green", "✅ " + protocols.install(name)))
        elif sub == "2":
            print(c("green", "✅ " + protocols.uninstall(name)))
    except Exception as e:
        print(c("red", "❌ %s" % e))

def main_menu():
    if tools.load_config().get("ui_mode") == "single":
        _single_screen_menu()
        return
    while True:
        header()
        print(c("purple", "==========[ 📋 MAIN MENU ]==========="))
        print(c("green", " [ 1 ] 👤 User Management"))
        print(c("green", " [ 2 ] 🔌 Protocol & Panel Management"))
        print(c("green", " [ 3 ] 💾 Backup & Restore"))
        print(c("green", " [ 4 ] 🖥️  System Tools"))
        print(c("green", " [ 0 ] ❌ Exit"))
        choice = prompt()
        if choice == "0":
            print(c("cyan", "Goodbye."))
            return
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
