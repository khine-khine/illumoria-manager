#!/usr/bin/env python3
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import checker, db, license as lic, logs as logmod, menu, phase4, protocols, system, tgbot, tools, users, webpanel

def usage():
    print("Usage: menu                      interactive TUI")
    print("       menu add-user USER PASS [DAYS] [QUOTA_GB] [CONN]")
    print("       menu add-trial USER PASS HOURS")
    print("       menu list-users")
    print("       menu del-user USER | lock-user USER | unlock-user USER")
    print("       menu renew-user USER DAYS")
    print("       menu proto-status")
    print("       menu proto-install NAME [MODE] | proto-uninstall NAME | proto-info NAME")
    print("       names: " + " ".join(r[0] for r in protocols.PROTOCOLS))
    print("       MODE: ws-proxy ws|wss|both, openvpn udp|tcp|both, hcr tls|plain")
    print("       extra opts key=value: port=, ws_port_=, wss_port_=, udp_port=,")
    print("         tcp_port=, backend_port=, ns_domain=, ossh_port=, version=,")
    print("         dnat=1, passwords=a,b")
    print("       udp-custom/zivpn/hcr engine=official|equivalent; official")
    print("         (closed third-party binary, no license) also needs")
    print("         official_confirm=1 after reading proto-info warning")
    print("       menu --version")
    print("       menu --cron-check")
    print("       menu traffic | traffic-live | speedtest | online | sysinfo | services")
    print("       menu kick USER")
    print("       menu anti-torrent on|off|status")
    print("       menu auto-backup on|off|status [HH:MM] [KEEP] | auto-backup-run")
    print("       menu auto-reboot on|off|status [HH:MM]")
    print("       menu theme list | theme set NAME")
    print("       menu logs [manager|ssh] [LEVEL] [SEARCH] | logs-export")
    print("       menu tgbot setup TOKEN ADMIN_IDS [daily|weekly|off] | status | run | report")
    print("       menu webpanel setup PASSWORD [PORT] | status | run")
    print("       menu domain [set DOMAIN]")
    print("       menu restart-service NAME")
    print("       menu bulk-create PREFIX COUNT [DAYS] [QUOTA_GB] [CONN]")
    print("       menu edit-user USER [--password P] [--days N] [--quota GB] [--conn N]")
    print("       menu client-config USER [PASSWORD]")
    print("       menu banner [set STYLE [TEXT...]]")
    print("       menu ui-mode [submenu|single]")
    print("       menu license-activate KEY | license-status | license-verify")
    print("       (expired license: 7-day read-only grace, then activation only;")
    print("        --cron-check / auto-backup-run always run, clients keep running)")
    print("       menu update [--yes]   (auto-update, no git needed)")
    print("       menu cf-setup DOMAIN [IP] [--dry-run]  (token via CF_API_TOKEN env)")

def main(argv):
    if argv and argv[0] in ("--version", "version"):
        print("Illumoria Manager " + menu.VERSION)
        return 0
    if os.geteuid() != 0:
        print("Run as root (sudo -i first).")
        return 1
    if not argv:
        menu.main_menu()
        return 0
    cmd, args = argv[0], argv[1:]
    # License gate for CLI (menu has its own): valid = everything;
    # expired-grace (expiry+7d) = view commands only, mutations blocked;
    # past grace / revoked / none = license activation only.
    # System jobs (--cron-check, auto-backup-run, anti-torrent
    # apply-if-enabled) always run so clients keep working.
    _always = ("--cron-check", "auto-backup-run",
               "license-activate", "license-status", "license-verify",
               "-h", "--help", "help")
    _view = ("list-users", "proto-status", "proto-info", "traffic",
             "traffic-live", "speedtest", "online", "sysinfo",
             "services", "logs", "logs-export", "client-config")
    _view_conditional = (
        (cmd == "anti-torrent" and args and args[0] in
         ("status", "apply-if-enabled")) or
        (cmd == "auto-backup" and args and args[0] == "status") or
        (cmd == "auto-reboot" and args and args[0] == "status") or
        (cmd == "theme" and args and args[0] == "list") or
        (cmd == "domain" and not (args and args[0] == "set")) or
        (cmd == "banner" and not (args and args[0] == "set")) or
        (cmd == "ui-mode" and not args))
    if cmd not in _always and not lic.mutations_allowed():
        if lic.read_only() and (cmd in _view or _view_conditional):
            pass  # read-only grace: view allowed
        elif lic.read_only():
            print("🔒 Read-only grace — license expired, %d day(s) left "
                  "to renew. Changes blocked; view commands still work, "
                  "clients keep running. Activate: menu license-activate KEY"
                  % lic.grace_days_left())
            return 1
        else:
            print("🔑 License %s — activation only. "
                  "Run: menu license-activate KEY "
                  "(clients keep running)" % lic.state())
            return 1
    if cmd == "--cron-check":
        checker.cron_check(verbose=True)
    elif cmd == "add-user" and len(args) >= 2:
        days = int(args[2]) if len(args) > 2 else 30
        quota_gb = float(args[3]) if len(args) > 3 else 0
        conn = int(args[4]) if len(args) > 4 else 1
        ok, msg = users.create_user(args[0], args[1], days=days, quota_gb=quota_gb, conn_limit=conn)
        print(msg); return 0 if ok else 1
    elif cmd == "add-trial" and len(args) >= 3:
        ok, msg = users.create_user(args[0], args[1], trial_hours=int(args[2]))
        print(msg); return 0 if ok else 1
    elif cmd == "list-users":
        menu.user_table()
    elif cmd == "del-user" and args:
        print(users.delete_user(args[0])[1])
    elif cmd == "lock-user" and args:
        print(users.lock_user(args[0], True)[1])
    elif cmd == "unlock-user" and args:
        print(users.lock_user(args[0], False)[1])
    elif cmd == "renew-user" and len(args) >= 2:
        print(users.renew_user(args[0], int(args[1]))[1])
    elif cmd == "proto-status":
        for r in protocols.status():
            state = ("Active" if r["active"] else
                     "Inactive" if r["installed"] else "Not Installed")
            print("%-12s %-38s %-16s %s%s" % (
                r["name"], r["label"], r["ports"], state,
                " (placeholder)" if r["placeholder"] else ""))
    elif cmd in ("proto-install", "proto-uninstall", "proto-info") and args:
        try:
            if cmd == "proto-install":
                opts = {}
                for extra in args[1:]:
                    if "=" in extra:
                        k, v = extra.split("=", 1)
                        if k in ("port", "ws_port_", "wss_port_", "udp_port",
                                 "tcp_port", "backend_port", "ossh_port",
                                 "ssh_port", "quic_port", "tls_port"):
                            opts[k] = int(v)
                        elif k in ("dnat", "official_confirm"):
                            opts[k] = v in ("1", "y", "yes", "true")
                        elif k == "passwords":
                            opts[k] = [x for x in v.split(",") if x]
                        elif k == "tls":
                            opts[k] = v not in ("0", "n", "no", "plain")
                        else:
                            opts[k] = v
                    elif args[0] in ("ws-proxy", "openvpn"):
                        opts["mode"] = extra
                    elif args[0] == "hcr":
                        opts["tls"] = extra != "plain"
                print(protocols.install(args[0], **opts))
            elif cmd == "proto-uninstall":
                print(protocols.uninstall(args[0]))
            else:
                print(protocols.info(args[0]))
        except Exception as e:
            print("ERROR: %s" % e); return 1

    elif cmd == "traffic":
        print(tools.ensure_vnstat())
        print(tools.traffic_report())
    elif cmd == "traffic-live":
        print(tools.live_bandwidth(samples=int(args[0]) if args else 3))
    elif cmd == "speedtest":
        print(tools.speedtest())
    elif cmd == "online":
        print(tools.online_report())
    elif cmd == "kick" and args:
        print(tools.kick_user(args[0]))
    elif cmd == "sysinfo":
        print(tools.sysinfo())
    elif cmd == "services":
        print(tools.services_report())
    elif cmd == "anti-torrent" and args:
        if args[0] == "status":
            print(tools.anti_torrent_status())
        elif args[0] == "apply-if-enabled":
            if tools.load_config()["anti_torrent"]:
                tools._anti_torrent_apply()
                print("anti-torrent rules applied")
            else:
                print("anti-torrent disabled, nothing applied")
        else:
            print(tools.anti_torrent_set(args[0] == "on"))
    elif cmd == "auto-backup" and args:
        if args[0] == "status":
            print(tools.auto_backup_status())
        else:
            when = args[1] if len(args) > 1 else None
            keep = int(args[2]) if len(args) > 2 else None
            print(tools.auto_backup_set(args[0] == "on", when, keep))
    elif cmd == "auto-backup-run":
        print(tools.auto_backup_run())
    elif cmd == "auto-reboot" and args:
        if args[0] == "status":
            print(tools.auto_reboot_status())
        else:
            when = args[1] if len(args) > 1 else None
            print(tools.auto_reboot_set(args[0] == "on", when))
    elif cmd == "theme" and args:
        if args[0] == "list":
            cur = tools.load_config()["theme"]
            for name in tools.THEMES:
                print(name + (" (current)" if name == cur else ""))
        elif args[0] == "set" and len(args) > 1:
            if args[1] not in tools.THEMES:
                print("unknown theme: " + args[1]); return 1
            tools.set_config("theme", args[1])
            print("Theme set: " + args[1])
    elif cmd == "logs":
        print(logmod.report(args[0] if args else "manager",
                            args[1] if len(args) > 1 else "ALL",
                            args[2] if len(args) > 2 else None))
    elif cmd == "logs-export":
        print(logmod.export(args[0] if args else "manager",
                            args[1] if len(args) > 1 else "ALL",
                            args[2] if len(args) > 2 else None))
    elif cmd == "tgbot" and args:
        if args[0] == "setup" and len(args) >= 3:
            print(tgbot.setup(args[1], args[2].split(","),
                              args[3] if len(args) > 3 else "daily"))
        elif args[0] == "status":
            print(tgbot.status())
        elif args[0] == "run":
            return tgbot.run()
        elif args[0] == "report":
            print(tgbot.send_report(tgbot.load_cfg()))
        else:
            usage(); return 2
    elif cmd == "webpanel" and args:
        if args[0] == "setup" and len(args) >= 2:
            print(webpanel.setup(args[1], int(args[2]) if len(args) > 2 else 8888))
        elif args[0] == "status":
            print(webpanel.status())
        elif args[0] == "run":
            return webpanel.run()
        else:
            usage(); return 2
    elif cmd == "domain":
        if args and args[0] == "set" and len(args) > 1:
            print(tools.set_domain(args[1]))
        else:
            print(tools.load_config()["domain"])
    elif cmd == "restart-service" and args:
        try:
            print(tools.restart_service(args[0]))
        except Exception as e:
            print("ERROR: %s" % e); return 1
    elif cmd == "bulk-create" and len(args) >= 2:
        days = int(args[2]) if len(args) > 2 else 30
        quota_gb = float(args[3]) if len(args) > 3 else 0
        conn = int(args[4]) if len(args) > 4 else 1
        created, path, msg = phase4.bulk_create(args[0], int(args[1]), days, quota_gb, conn)
        for username, pw in created:
            print("%s %s" % (username, pw))
        print(msg); return 0 if created else 1
    elif cmd == "edit-user" and args:
        kw = {}
        rest = args[1:]
        while rest:
            flag = rest.pop(0)
            if flag == "--password" and rest: kw["password"] = rest.pop(0)
            elif flag == "--days" and rest: kw["days"] = int(rest.pop(0))
            elif flag == "--quota" and rest: kw["quota_gb"] = float(rest.pop(0))
            elif flag == "--conn" and rest: kw["conn_limit"] = int(rest.pop(0))
            else:
                print("unknown flag: " + flag); return 2
        ok, msg = phase4.edit_user(args[0], **kw)
        print(msg); return 0 if ok else 1
    elif cmd == "client-config" and args:
        text, path = phase4.client_config(args[0], args[1] if len(args) > 1 else None)
        if text is None:
            print(path); return 1
        print(text)
        if path:
            print("Saved to " + path)
    elif cmd == "banner":
        if args and args[0] == "set" and len(args) > 1:
            print(phase4.set_banner(args[1], " ".join(args[2:]) if len(args) > 2 else None))
        else:
            print(phase4.banner_status())
    elif cmd == "ui-mode":
        if args and args[0] in ("submenu", "single"):
            tools.set_config("ui_mode", args[0])
            print("UI mode: " + args[0])
        else:
            print(tools.load_config().get("ui_mode", "submenu"))
    elif cmd == "cf-setup" and args:
        dry = "--dry-run" in args
        pos = [a for a in args if a != "--dry-run"]
        token = os.environ.get("CF_API_TOKEN", "")
        if not dry and not token:
            print("Set CF_API_TOKEN env (never stored in shell history files by us)"); return 2
        try:
            print(phase4.cf_setup_full(token, pos[0],
                                       pos[1] if len(pos) > 1 else None,
                                       dry_run=dry))
        except Exception as e:
            print("ERROR: %s" % e); return 1
    elif cmd == "update":
        return 0 if menu.tarball_update(confirm="--yes" not in args) else 1
    elif cmd == "license-activate" and args:
        ok, msg = lic.activate(args[0]); print(msg); return 0 if ok else 1
    elif cmd == "license-status":
        print(lic.header_line()); print("state:", lic.state())
        print("days_left:", lic.days_left(),
              "grace_days_left:", lic.grace_days_left(),
              "read_only:", lic.read_only())
    elif cmd == "license-verify":
        print("state:", lic.verify_online())
    elif cmd in ("-h", "--help", "help"):
        usage()
    else:
        usage(); return 2
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
