"""Login shell for managed SSH tunneling accounts.
Prints account info banner from a world-readable summary file
(DB itself stays root-only), then holds the session open so SSH
port-forwarding channels stay alive. No interactive shell access.
"""
import os, pwd, signal, subprocess, sys, time

SUMMARY_DIR = "/var/lib/illumoria-manager"

def fmt_bytes(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.2f %s" % (n, unit)
        n /= 1024

def main():
    username = pwd.getpwuid(os.getuid()).pw_name
    data = {}
    try:
        for line in open(os.path.join(SUMMARY_DIR, username + ".txt")):
            k, _, v = line.strip().partition("=")
            data[k] = v
    except OSError:
        pass
    banner = {}
    try:
        for line in open(os.path.join(SUMMARY_DIR, "banner.txt")):
            k, _, v = line.strip().partition("=")
            banner[k] = v
    except OSError:
        pass
    style = banner.get("style", "classic")
    custom = banner.get("text", "").replace("\\n", "\n").replace("\\\\", "\\")
    if style == "minimal":
        print("ILLUMORIA SSH & VPN")
        for line in custom.splitlines():
            print(line)
    elif style == "boxed":
        print("+" + "-" * 50 + "+")
        print("|        ILLUMORIA SSH & VPN SERVICES         |")
        for line in custom.splitlines():
            print("| " + line[:48].ljust(48) + " |")
        print("+" + "-" * 50 + "+")
    else:
        print("=" * 52)
        print("        ILLUMORIA SSH & VPN SERVICES")
        for line in custom.splitlines():
            print("        " + line[:44])
        print("=" * 52)
    print(" User            : %s" % username)
    if data:
        exp = int(data.get("expires_at", 0))
        print(" Expiry Date     : %s" % time.strftime("%Y-%m-%d %H:%M", time.localtime(exp)))
        quota_gb = float(data.get("quota_gb", 0))
        used = int(data.get("used_bytes", 0))
        if quota_gb:
            print(" Quota Remaining : %s / %.1f GB" % (fmt_bytes(max(0, quota_gb * 1024 ** 3 - used)), quota_gb))
        else:
            print(" Quota Remaining : Unlimited")
        try:
            out = subprocess.run(["ps", "-eo", "args="], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True).stdout
            sessions = len([l for l in out.splitlines() if l.strip().startswith("sshd: %s@" % username)])
        except Exception:
            sessions = 0
        print(" Active Sessions : %d / %s" % (sessions, data.get("conn_limit", "1")))
    print("=" * 52)
    print(" Connected. Keep this session open while tunneling.")
    sys.stdout.flush()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
