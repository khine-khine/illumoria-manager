"""Official-binary download-at-install options (udp-custom / ZiVPN / HCR).

These are CLOSED third-party binaries with NO published license found.
They are NEVER bundled in, mirrored by, or redistributed with this repo:
at install time only, after an explicit opt-in confirmation, the binary
is downloaded from the pinned upstream URL below and verified against a
pinned SHA256 (fail-closed: any mismatch aborts and deletes the download).
Only linux/amd64 is supported (the only arch with a pinned hash).

DTunnel is deliberately NOT here: it is a commercial service that needs
the operator's own DTunnel token and no verified official download
source exists, so only the own DT Proxy-equivalent is offered.
"""
import hashlib, os, platform, secrets, string, tarfile, urllib.request

# name -> pinned download spec. sha256 is of the downloaded file (for HCR
# the release tarball; the extracted hcr-server binary is pinned too).
SPECS = {
    "udp-custom": {
        "label": "ePro UDP Custom (http-custom/udp-custom)",
        "version": "commit c76058cd37c1",
        "url": ("https://raw.githubusercontent.com/http-custom/udp-custom/"
                "c76058cd37c1516b1c869e8ef45cdc952441b962/bin/"
                "udp-custom-linux-amd64"),
        "sha256": ("2a1b5584c7947feb5a02e847e09795751024f63ce7137a353c2"
                   "b9c2a4282d636"),
        "binary_name": "udp-custom",
        "extra_warning": (
            "⚠️ ဒီ binary ကို root နဲ့ run ရင် UDP 1:65535 အကုန် DNAT "
            "ထည့်ပြီး ပြန်မဖျက်ဘူး။ Illumoria က root မဟုတ်တဲ့ dedicated "
            "user နဲ့ run ပြီး DNAT ကို manager ကပဲ (busy port တွေ ချန်ပြီး) "
            "ထည့်/ဖျက်ပေးမယ်။ / Run as root this binary adds a blanket "
            "UDP 1:65535 DNAT and never removes it; Illumoria runs it as "
            "an unprivileged dedicated user and owns the DNAT rules "
            "itself (busy UDP ports excluded, removed on uninstall)."),
    },
    "zivpn": {
        "label": "ZiVPN (zahidbd2/udp-zivpn)",
        "version": "release udp-zivpn_1.4.9 (binary reports 1.5.0)",
        "url": ("https://github.com/zahidbd2/udp-zivpn/releases/download/"
                "udp-zivpn_1.4.9/udp-zivpn-linux-amd64"),
        # TOFU: computed on first download (Amsterdam, 2026-12-29) and
        # pinned here; upstream publishes no checksum file.
        "sha256": ("df6658c195882ff2f6cefb44050e8cb2c238ceb2b6e3fbefb93"
                   "1698f4f0519cb"),
        "binary_name": "udp-zivpn",
        "extra_warning": (
            "ℹ️ ZiVPN attribution: contact@zivpn.com. Upstream publishes "
            "no checksum — the pinned SHA256 was computed on first "
            "download (TOFU) and is enforced fail-closed afterwards."),
    },
    "hcr": {
        "label": "HCR Server (Wyr-Hub/HTTP-Tweak-Server-Installer)",
        "version": "release v0.2.15",
        "url": ("https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer/"
                "releases/download/v0.2.15/"
                "httptweak-server-linux-amd64.tar.gz"),
        "sha256": ("210e7ff5a3edbba8ec8326acdc1d74157dadc1837f38d9aa0d1"
                   "f267403ca0223"),
        "binary_name": "hcr-server",
        "tar_member_suffix": "assets/linux-amd64/hcr-server",
        "binary_sha256": ("d752aba7081672cc54ec97e4e21d5fe21ec33a2f4872c"
                          "753e2638aec5beee124"),
        "extra_warning": (
            "⚠️ Provenance သတိ: ဒီ HCR binary က user ပေးတဲ့ third-party "
            "installer repo က လာတာဖြစ်ပြီး မူရင်း HCR developer ရဲ့ "
            "official release လို့ အတည်ပြုထားတာ မရှိဘူး။ Binary ထဲမှာ "
            "auth မပါဘူး — နောက်က SSH auth ပဲ ရှိတယ်။ / Provenance "
            "warning: this HCR binary comes from a user-supplied "
            "third-party installer repo, not a verified original HCR "
            "developer release. The binary has no auth of its own; SSH "
            "auth behind it is the only gate."),
    },
}

OFFICIAL_PROTOCOLS = tuple(SPECS)
MAX_DOWNLOAD_BYTES = 96 * 1024 * 1024  # HCR tarball is ~58MB


def warning_text(name):
    """Explicit opt-in warning shown before any official download."""
    spec = SPECS[name]
    lines = [
        "⚠️⚠️ OFFICIAL BINARY — CLOSED THIRD-PARTY SOFTWARE ⚠️⚠️",
        "⚠️ ဒါက ပိတ်ထားတဲ့ (closed-source) third-party binary ဖြစ်ပါတယ်။ "
        "License ထုတ်ပြထားတာ မရှိဘူး။ Illumoria Manager repo ထဲမှာ "
        "မပါဘူး၊ mirror လည်း မလုပ်ဘူး — install လုပ်ချိန်မှာပဲ upstream "
        "ကနေ တိုက်ရိုက် download ဆွဲပြီး pinned SHA256 နဲ့ စစ်မယ်။ "
        "ကိုယ့်တာဝန်နဲ့ကိုယ် သုံးပါ။",
        "⚠️ This is a closed third-party binary with no published "
        "license. It is NOT bundled in or mirrored by Illumoria Manager; "
        "it is downloaded at install time only, from the pinned upstream "
        "URL, and verified against a pinned SHA256 (fail-closed). "
        "Use at your own risk; you are responsible for your right to "
        "use it.",
        "Source : %s (%s)" % (spec["label"], spec["version"]),
        "URL    : %s" % spec["url"],
        "SHA256 : %s" % spec["sha256"],
        "Arch   : linux/amd64 only",
        spec["extra_warning"],
    ]
    return "\n".join(lines)


def check_arch(machine=None):
    """Return 'amd64' or raise — official binaries are amd64-only."""
    if machine is None:
        machine = platform.machine()
    machine = (machine or "").lower()
    if machine in ("x86_64", "amd64"):
        return "amd64"
    raise RuntimeError(
        "FAILED: official binary is linux/amd64 only, this server is "
        "%s — nothing downloaded or changed. Use the Illumoria "
        "equivalent instead." % (machine or "unknown"))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_verified(name, dest_path, opener=None):
    """Download pinned URL -> dest_path, SHA256 fail-closed.

    Raises RuntimeError on any problem and leaves no partial/binary
    file behind. Returns the verified sha256 of the installed binary.
    """
    spec = SPECS[name]
    check_arch()
    if not spec["url"].startswith("https://"):
        raise RuntimeError("FAILED: pinned URL is not https")
    dest_dir = os.path.dirname(dest_path)
    os.makedirs(dest_dir, exist_ok=True)
    tmp = dest_path + ".download"
    for p in (tmp,):
        if os.path.exists(p):
            os.remove(p)
    req = urllib.request.Request(
        spec["url"], headers={"User-Agent": "illumoria-manager"})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=120) as resp, open(tmp, "wb") as out:
            total = 0
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError(
                        "FAILED: download exceeds %dMB cap — aborted, "
                        "nothing installed" % (MAX_DOWNLOAD_BYTES // 1048576))
                out.write(chunk)
        got = _sha256_file(tmp)
        if got != spec["sha256"]:
            raise RuntimeError(
                "FAILED: SHA256 mismatch for %s (expected %s, got %s) — "
                "download deleted, nothing installed (fail-closed)"
                % (name, spec["sha256"], got))
        if "tar_member_suffix" in spec:
            _extract_member(tmp, spec["tar_member_suffix"], dest_path)
            os.remove(tmp)
            got_bin = _sha256_file(dest_path)
            if got_bin != spec["binary_sha256"]:
                os.remove(dest_path)
                raise RuntimeError(
                    "FAILED: extracted binary SHA256 mismatch for %s "
                    "(expected %s, got %s) — deleted, nothing installed "
                    "(fail-closed)" % (name, spec["binary_sha256"], got_bin))
            got = got_bin
        else:
            os.replace(tmp, dest_path)
    except BaseException:
        for p in (tmp,):
            if os.path.exists(p):
                os.remove(p)
        raise
    os.chmod(dest_path, 0o755)
    return got


def _extract_member(tar_path, member_suffix, dest_path):
    """Extract exactly one named member (no path traversal, no links)."""
    with tarfile.open(tar_path, "r:gz") as tar:
        member = None
        for m in tar.getmembers():
            if m.name.endswith("/" + member_suffix) or \
                    m.name == member_suffix:
                member = m
                break
        if member is None or not member.isfile() or member.issym() \
                or member.islnk():
            raise RuntimeError(
                "FAILED: %s not found as a regular file in tarball — "
                "nothing installed" % member_suffix)
        src = tar.extractfile(member)
        if src is None:
            raise RuntimeError("FAILED: cannot read %s in tarball"
                               % member_suffix)
        tmp = dest_path + ".extract"
        with open(tmp, "wb") as out:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(tmp, dest_path)


# ------------------------------------------------------------- configs
def udp_custom_config():
    """ePro udp-custom config.json (PAM/passwords auth, port 36712)."""
    return {"listen": ":36712",
            "stream_buffer": 33554432,
            "receive_buffer": 83886080,
            "auth": {"mode": "passwords"}}


def zivpn_config(passwords, cert_path, key_path):
    """ZiVPN config.json: password-list auth (no username), obfs zivpn."""
    return {"listen": ":5667",
            "cert": cert_path,
            "key": key_path,
            "obfs": "zivpn",
            "auth": {"mode": "passwords", "config": list(passwords)}}


def hcr_args(binary, port, cert_path, key_path):
    """HCR server argv: auto transport (TLS+plain one port), finite caps."""
    return [binary,
            "--listen", "0.0.0.0:%d" % int(port),
            "--target", "127.0.0.1:22",
            "--transport", "auto",
            "--tls-cert", cert_path,
            "--tls-key", key_path,
            "--max-connections", "512",
            "--max-sessions", "64",
            "--max-sessions-per-ip", "8"]


# ------------------------------------------------- ZiVPN password sync
def _new_password():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(20))


def zivpn_eligible(user, now):
    """Manager user may use official ZiVPN: not locked/expired/quota-out."""
    if user.get("locked"):
        return False
    if int(user.get("expires_at") or 0) <= int(now):
        return False
    quota_gb = float(user.get("quota_gb") or 0)
    if quota_gb and int(user.get("used_bytes") or 0) >= quota_gb * 1024 ** 3:
        return False
    return True


def sync_zivpn_meta(users, existing_meta, now):
    """(meta, passwords, changed): per-user random ZiVPN passwords.

    ZiVPN auth is a bare password list (no username), so each eligible
    manager user gets their own random password, kept in root-only meta
    with expiry/quota snapshot. Locked/expired/quota-exceeded/deleted
    users drop out (checker re-runs this every minute and restarts the
    service on change). Existing passwords are kept stable.
    """
    existing_meta = existing_meta or {}
    meta = {}
    for user in users:
        name = user["username"]
        if not zivpn_eligible(user, now):
            continue
        old = existing_meta.get(name) or {}
        meta[name] = {
            "password": old.get("password") or _new_password(),
            "expires_at": int(user.get("expires_at") or 0),
            "quota_gb": float(user.get("quota_gb") or 0),
            "used_bytes": int(user.get("used_bytes") or 0),
        }
    if not meta:
        # Binary needs a non-empty list to listen; placeholder is never
        # shown to any user and is replaced once a real user exists.
        old = existing_meta.get("_placeholder") or {}
        meta["_placeholder"] = {
            "password": old.get("password") or _new_password(),
            "expires_at": 0, "quota_gb": 0, "used_bytes": 0}
    passwords = sorted(v["password"] for v in meta.values())
    old_passwords = sorted(v.get("password")
                           for v in existing_meta.values()
                           if isinstance(v, dict) and v.get("password"))
    return meta, passwords, passwords != old_passwords


# ------------------------------------------------------------- DNAT plan
UDP_FIXED_EXCLUDES = (53, 7300, 5667, 1194, 443, 36712)


def udp_dnat_excludes(listening_udp_ports, openvpn_udp_port=None):
    """Ports official udp-custom DNAT must never shadow: fixed service
    ports + every UDP port already listening at install time."""
    excludes = set(UDP_FIXED_EXCLUDES) | set(listening_udp_ports or ())
    if openvpn_udp_port:
        excludes.add(int(openvpn_udp_port))
    return sorted(p for p in excludes if 1 <= int(p) <= 65535)


def zivpn_dnat_excludes(listening_udp_ports):
    """Busy UDP ports inside the ZiVPN DNAT range. The app hops
    20000-50000 (hardcoded) and installers use 6000-19999, so cover
    6000-50000 except busy ports (e.g. Psiphon QUIC 8444)."""
    return sorted(p for p in set(listening_udp_ports or ())
                  if 6000 <= int(p) <= 50000)


# --------------------------------------------------------------- DTunnel
DTUNNEL_NOTE = (
    "DTunnel official binary: NOT integrated. DTunnel is a commercial "
    "service — it requires your own DTunnel token/account, and no "
    "verified official download source was confirmed (newer official "
    "repo returns 404). Only the Illumoria DT Proxy-equivalent (HTTP "
    "payload/CONNECT -> SSH) is offered; the official DTunnel app in "
    "DTunnel-protocol mode will NOT connect, SSH+payload mode will. "
    "DTunnel official binary မထည့်ထားဘူး — ကိုယ့် DTunnel token "
    "လိုပြီး official download source အတည်ပြုလို့မရလို့ပါ။")

_DTUNNEL_CERT_PATHS = (
    "/etc/ssl/certs/falconfire.crt", "/etc/falconfire.crt",
    "/usr/local/etc/falconfire.crt", "/root/falconfire.crt",
    "/etc/illumoria-manager/falconfire.crt")


def dtunnel_defensive_warnings(hosts_text=None, cert_paths=None,
                               exists=os.path.exists):
    """Warn if a previous DTunnel/falconproxy install left traces:
    /etc/hosts pins or a falconfire.crt trust anchor. Read-only."""
    warnings = []
    if hosts_text is None:
        try:
            hosts_text = open("/etc/hosts").read()
        except OSError:
            hosts_text = ""
    for line in (hosts_text or "").splitlines():
        low = line.lower()
        if "dtunnel" in low or "falcon" in low:
            warnings.append(
                "⚠️ /etc/hosts pin found (possible leftover DTunnel/"
                "falconproxy redirect, left untouched): " + line.strip())
    for path in (cert_paths if cert_paths is not None
                 else _DTUNNEL_CERT_PATHS):
        if exists(path):
            warnings.append(
                "⚠️ %s exists — a leftover falconfire.crt trust anchor "
                "from another installer; review/remove it yourself if "
                "you did not install it (left untouched)." % path)
    return warnings
