"""Unit tests: OS detection/dry-run, menu cancel-safety, protocol
markers/verify targets, DNAT ranges, nginx config, shared passwords,
banner encoding. Run: python3 -m unittest discover -s tests -v"""
import hashlib, io, json, os, subprocess, sys, tarfile, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app import backup, menu, official, phase4, protocols


def run_installer(os_release_text, *args, **env_extra):
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write(os_release_text)
        path = f.name
    env = dict(os.environ, ILLUMORIA_OS_RELEASE=path, **env_extra)
    try:
        return subprocess.run(["bash", os.path.join(ROOT, "install.sh")]
                              + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,
                              universal_newlines=True, env=env, timeout=30)
    finally:
        os.unlink(path)


class TestInstaller(unittest.TestCase):
    def test_bash_syntax(self):
        r = subprocess.run(["bash", "-n", os.path.join(ROOT, "install.sh")])
        self.assertEqual(r.returncode, 0)

    def test_os_detection(self):
        cases = [
            ('ID=ubuntu\nID_LIKE=debian\n', "debian", "apt-get"),
            ('ID=debian\n', "debian", "apt-get"),
            ('ID="almalinux"\nID_LIKE="rhel centos fedora"\n', "rhel", "dnf"),
            ('ID="rocky"\nID_LIKE="rhel centos fedora"\n', "rhel", "dnf"),
            ('ID="rhel"\nID_LIKE="fedora"\n', "rhel", "dnf"),
        ]
        for text, family, mgr in cases:
            r = run_installer(text, "--dry-run")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("OS family      : " + family, r.stdout)
            self.assertIn(mgr, r.stdout)
            self.assertIn("DRY-RUN OK", r.stdout)

    def test_unsupported_os(self):
        r = run_installer('ID=arch\n', "--dry-run")
        self.assertEqual(r.returncode, 1)
        self.assertIn("unsupported OS", r.stdout)

    def test_dry_run_domain_optional(self):
        r = run_installer('ID=ubuntu\n', "--dry-run")
        self.assertIn("server IP will be used", r.stdout)
        r = run_installer('ID=ubuntu\n', "--dry-run", "--domain", "x.example.com")
        self.assertIn("x.example.com", r.stdout)

    def _dry_run_with_listeners(self, listeners_text):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write(listeners_text)
            lpath = f.name
        try:
            return run_installer('ID=ubuntu\n', "--dry-run",
                                 ILLUMORIA_LISTENERS_FILE=lpath)
        finally:
            os.unlink(lpath)

    def test_occupied_443_skipped(self):
        # Amsterdam case: 443 held by an existing HTTPS service.
        r = self._dry_run_with_listeners(
            'LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))\n'
            'LISTEN 0 511 0.0.0.0:443 0.0.0.0:* users:(("nginx",pid=2,fd=6))\n')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("SSH ports      : 22 2222", r.stdout)
        self.assertNotIn("22 2222 443", r.stdout)

    def test_occupied_2222_and_443_skipped(self):
        r = self._dry_run_with_listeners(
            'LISTEN 0 511 *:2222 *:* users:(("xray",pid=2,fd=6))\n'
            'LISTEN 0 511 [::]:443 [::]:* users:(("caddy",pid=3,fd=6))\n')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("SSH ports      : 22 (", r.stdout)

    def test_free_and_sshd_held_ports_kept(self):
        r = self._dry_run_with_listeners(
            'LISTEN 0 4096 0.0.0.0:443 0.0.0.0:* users:(("sshd",pid=1,fd=3))\n')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("SSH ports      : 22 2222 443", r.stdout)
        r = self._dry_run_with_listeners('')
        self.assertIn("SSH ports      : 22 2222 443", r.stdout)


class TestMenuCancelSafety(unittest.TestCase):
    def _opts(self, name, answers):
        it = iter(answers)
        def fake_ask(label, default=""):
            v = next(it, "")
            return v if v else default  # real ask(): blank = default
        with mock.patch.object(menu, "ask", side_effect=fake_ask), \
             mock.patch.object(protocols, "port_holder", return_value=None), \
             mock.patch.object(protocols, "detect_server_country",
                               return_value="SG"), \
             mock.patch.object(protocols, "firewall_note",
                               return_value="fw note"):
            return menu._install_opts(name)

    def test_cancel_everywhere(self):
        for name in ("ws-proxy", "openvpn", "hcr", "ssl-tunnel", "dnstt",
                     "udp-custom", "zivpn", "nginx", "x-ui", "3x-ui"):
            self.assertIsNone(self._opts(name, ["0"]), name)
        # Psiphon: 0 disables a protocol, q cancels the install
        self.assertIsNone(self._opts("psiphon", ["q"]))
        self.assertIsNone(self._opts("psiphon", ["0", "0", "0", "0"]))

    def test_defaults(self):
        self.assertEqual(self._opts("ssl-tunnel", [""]), {"port": 444})
        self.assertEqual(self._opts("hcr", ["", "", ""]),
                         {"engine": "equivalent", "port": 8080,
                          "tls": False})
        self.assertEqual(self._opts("x-ui", [""]), {"version": "latest"})
        opts = self._opts("dnstt", ["", "", ""])
        self.assertEqual(opts["backend_port"], 8787)
        opts = self._opts("udp-custom", ["", "", ""])
        self.assertEqual(opts, {"engine": "equivalent", "passwords": [],
                                "dnat": True})
        self.assertEqual(self._opts("psiphon", ["", "", "", "", ""]),
                         {"ossh_port": 8443, "ssh_port": 2222,
                          "quic_port": 8444, "tls_port": 8445,
                          "location": "SG"})

    def test_invalid_port_cancels(self):
        self.assertIsNone(self._opts("ssl-tunnel", ["99999"]))
        self.assertIsNone(self._opts("ssl-tunnel", ["abc"]))

    def _psiphon_opts_detected(self, answers, detected):
        it = iter(answers)
        def fake_ask(label, default=""):
            v = next(it, "")
            return v if v else default
        with mock.patch.object(menu, "ask", side_effect=fake_ask), \
             mock.patch.object(protocols, "port_holder", return_value=None), \
             mock.patch.object(protocols, "detect_server_country",
                               return_value=detected), \
             mock.patch.object(protocols, "firewall_note",
                               return_value="fw note"):
            return menu._install_opts("psiphon")

    def test_psiphon_default_is_detected_country(self):
        # BG not in the 16-country list: blank still defaults to BG
        opts = self._psiphon_opts_detected(["", "", "", "", ""], "BG")
        self.assertEqual(opts["location"], "BG")
        # NL in list: blank defaults to NL, not SG
        opts = self._psiphon_opts_detected(["", "", "", "", ""], "NL")
        self.assertEqual(opts["location"], "NL")

    def test_psiphon_mismatch_needs_confirm(self):
        # pick US (12) on NL server, confirm y -> US label kept
        opts = self._psiphon_opts_detected(
            ["", "", "", "", "12", "y"], "NL")
        self.assertEqual(opts["location"], "US")
        # confirm n -> re-prompt, then blank = detected NL
        opts = self._psiphon_opts_detected(
            ["", "", "", "", "12", "n", ""], "NL")
        self.assertEqual(opts["location"], "NL")


class TestProtocols(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._base = protocols.BASE
        protocols.BASE = self.tmp

    def tearDown(self):
        protocols.BASE = self._base

    def test_port_markers(self):
        self.assertEqual(protocols.ssl_port(), 444)
        protocols._write_marker("ssl-tunnel/port", "8443")
        self.assertEqual(protocols.ssl_port(), 8443)
        protocols._write_marker("ssl-tunnel/port", "junk")
        self.assertEqual(protocols.ssl_port(), 444)
        self.assertEqual(protocols._verify_targets("ssl-tunnel"),
                         [("illumoria-ssl-tunnel", 444, "tcp")])

    def test_dnat_ranges(self):
        self.assertEqual(protocols._dnat_ranges([53, 1194, 5667, 36712]),
                         [(1, 52), (54, 1193), (1195, 5666),
                          (5668, 36711), (36713, 65535)])
        self.assertEqual(protocols._dnat_ranges([5667], 6000, 19999),
                         [(6000, 19999)])

    def test_nginx_config(self):
        conf = protocols.nginx_config(8880)
        self.assertIn("listen 8880;", conf)
        self.assertIn("403", conf)  # allowlist, not any-port
        conf = protocols.nginx_config(9999)
        self.assertIn("listen 9999;", conf)

    def test_shared_passwords_hash_only(self):
        msg = protocols.set_shared_passwords("ILLU-ZI1", ["secretpw"])
        self.assertIn("1 set", msg)
        content = open(os.path.join(self.tmp, "shared-ILLU-ZI1.sha256")).read()
        self.assertNotIn("secretpw", content)
        self.assertEqual(len(content.strip()), 64)
        protocols.set_shared_passwords("ILLU-ZI1", [])
        self.assertFalse(os.path.exists(
            os.path.join(self.tmp, "shared-ILLU-ZI1.sha256")))

    def test_panel_conflict(self):
        with mock.patch.object(protocols, "panel_kind", return_value="3x-ui"):
            self.assertIsNotNone(protocols.panel_conflict("x-ui"))
            self.assertIsNone(protocols.panel_conflict("3x-ui"))
            self.assertIsNone(protocols.panel_conflict("nginx"))

    def test_disk_check(self):
        with mock.patch.object(protocols, "disk_free_mb", return_value=10):
            with self.assertRaises(RuntimeError):
                protocols.check_disk("nginx")
            with self.assertRaises(RuntimeError):
                protocols.check_disk("3x-ui")
        with mock.patch.object(protocols, "disk_free_mb", return_value=9999):
            self.assertEqual(protocols.check_disk("nginx"), 9999)


class TestBannerAndConfig(unittest.TestCase):
    def test_banner_multiline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            public = os.path.join(tmp, "banner.txt")
            with mock.patch.object(phase4, "BANNER_PUBLIC", public), \
                 mock.patch.object(phase4.tools, "load_config",
                                   return_value={"banner_style": "classic",
                                                 "banner_text": ""}), \
                 mock.patch.object(phase4.tools, "save_config",
                                   side_effect=lambda cfg: cfg):
                phase4.set_banner("boxed", "line one\nline=two \\ end")
            raw = open(public).read()
            text = [l[5:] for l in raw.splitlines()
                    if l.startswith("text=")][0]
            decoded = text.replace("\\n", "\n").replace("\\\\", "\\")
            self.assertEqual(decoded, "line one\nline=two \\ end")


if __name__ == "__main__":
    unittest.main()

class LicenseStateTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from app import license as lic
        self.lic = lic
        self.tmp = tempfile.mkdtemp()
        self.old = (lic.CONF_DIR, lic.LICENSE_FILE)
        lic.CONF_DIR = self.tmp
        lic.LICENSE_FILE = self.tmp + "/license.json"

    def tearDown(self):
        self.lic.CONF_DIR, self.lic.LICENSE_FILE = self.old

    def _save(self, **kw):
        import time
        d = {"key": "ILLU-TEST", "ip": "1.2.3.4", "status": "active",
             "expires_at": "2099-01-01T00:00:00.000Z",
             "last_verified": time.time()}
        d.update(kw)
        self.lic.save(d)

    def test_none(self):
        self.assertEqual(self.lic.state(), "none")
        self.assertFalse(self.lic.menu_allowed())

    def test_valid(self):
        self._save()
        self.assertEqual(self.lic.state(), "valid")
        self.assertTrue(self.lic.menu_allowed())
        self.assertIn("2099-01-01 (Verified,", self.lic.header_line())
        self.assertIn("days left)", self.lic.header_line())

    def test_expired(self):
        self._save(expires_at="2020-01-01T00:00:00.000Z")
        self.assertEqual(self.lic.state(), "expired")
        self.assertFalse(self.lic.menu_allowed())

    def test_revoked(self):
        self._save(status="revoked")
        self.assertEqual(self.lic.state(), "revoked")

    def test_grace_expired(self):
        import time
        self._save(last_verified=time.time() - 8 * 86400)
        self.assertEqual(self.lic.state(), "grace-expired")
        self._save(last_verified=time.time() - 6 * 86400)
        self.assertEqual(self.lic.state(), "valid")


class TestClientConfig(unittest.TestCase):
    USER = {"username": "t1", "quota_gb": 10, "used_bytes": 0,
            "conn_limit": 2, "expires_at": 4102444800}

    def _config(self, active, listening, domain="91.103.253.223",
                base=None, ssh_ports=(22, 2222)):
        rows = [{"name": n, "active": n in active} for n in
                ("badvpn", "udp-custom", "ssl-tunnel", "dnstt", "ws-proxy",
                 "nginx", "zivpn", "hcr", "psiphon", "openvpn", "dt-proxy")]
        with mock.patch.object(phase4.db, "get_user", return_value=self.USER), \
             mock.patch.object(phase4.tools, "load_config",
                               return_value={"domain": domain}), \
             mock.patch.object(protocols, "detect_server_country",
                               return_value="NL"), \
             mock.patch.object(protocols, "installed", return_value=True):
            text, _ = phase4.client_config(
                "t1", "pw", save=False, status_rows=rows,
                listening_ports=set(listening), base=base or "/nonexistent",
                ssh_ports=list(ssh_ports))
        return text

    def test_none_active_ssh_only(self):
        text = self._config(set(), {(22, "tcp"), (2222, "tcp")})
        self.assertIn("SSH Direct  : 91.103.253.223 port 22 / 2222", text)
        for absent in ("SSH + SSL", "SSH + WS", "SlowDNS", "OpenVPN",
                       "BadVPN", "Nginx Proxy", "Psiphon", "443"):
            self.assertNotIn(absent, text)

    def test_some_active_only_those(self):
        text = self._config({"ssl-tunnel", "psiphon", "dnstt"},
                            {(22, "tcp"), (444, "tcp"), (8444, "tcp"),
                             (53, "udp")})
        self.assertIn("SSH + SSL", text)
        self.assertIn("Psiphon", text)
        self.assertIn("Server entry: (missing on server", text)
        self.assertNotIn("SlowDNS", text)  # IP domain -> no dns.<IP>
        self.assertNotIn("dns.91.103.253.223", text)
        self.assertNotIn("OpenVPN", text)

    def test_psiphon_entry_decoded(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "psiphon"))
            entry = '0 0 0 0 {"tag":"fixture","ipAddress":"192.0.2.1"}'
            with open(os.path.join(d, "psiphon", "server-entry.dat"), "w") as f:
                f.write(entry.encode().hex())
            text = self._config({"psiphon"}, {(22, "tcp"), (8444, "tcp")},
                                base=d)
        self.assertIn(entry, text)
        self.assertIn("keep private", text)
        self.assertIn("Exit IP     : 192.0.2.1", text)
        self.assertIn("Exit country: NL (Netherlands)", text)

    def test_psiphon_region_mismatch_visible(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "psiphon"))
            with open(os.path.join(d, "psiphon", "location"), "w") as f:
                f.write("US\n")
            entry = '0 0 0 0 {"tag":"fixture","ipAddress":"192.0.2.9"}'
            with open(os.path.join(d, "psiphon", "server-entry.dat"), "w") as f:
                f.write(entry.encode().hex())
            text = self._config({"psiphon"}, {(22, "tcp"), (8444, "tcp")},
                                base=d)
        self.assertIn("Region label: US (United States)", text)
        self.assertIn("Exit IP     : 192.0.2.9", text)
        self.assertIn("Exit country: NL (Netherlands)", text)
        self.assertIn("Region label ≠ exit country", text)

    def test_slowdns_real_domain(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "dnstt"))
            with open(os.path.join(d, "dnstt", "server.pub"), "w") as f:
                f.write("abc123pubkey")
            with mock.patch.object(protocols, "dnstt_ns_domain",
                                   return_value="dns.example.com"):
                text = self._config({"dnstt"}, {(22, "tcp"), (53, "udp")},
                                    domain="example.com", base=d)
        self.assertIn("SlowDNS     : NS dns.example.com", text)
        self.assertIn("abc123pubkey", text)


class TestTarballUpdate(unittest.TestCase):
    def _run_update(self, curl_rc, make_tarball=None):
        calls = []
        real_run = subprocess.run
        def fake_run(cmd, **kw):
            calls.append(cmd)
            if cmd[0] == "curl":
                if make_tarball:
                    make_tarball(cmd[cmd.index("-o") + 1])
                return subprocess.CompletedProcess(cmd, curl_rc)
            if cmd[0] == "tar":
                return real_run(cmd, **kw)
            return subprocess.CompletedProcess(cmd, 0)
        with mock.patch.object(menu.subprocess, "run", side_effect=fake_run):
            ok = menu.tarball_update(confirm=False)
        return ok, calls

    def test_download_failure_keeps_old(self):
        ok, calls = self._run_update(curl_rc=22)
        self.assertFalse(ok)
        self.assertEqual([c[0] for c in calls], ["curl"])  # install never run

    def test_invalid_package_keeps_old(self):
        def junk(path):
            with open(path, "wb") as f:
                f.write(b"not a tarball")
        ok, calls = self._run_update(curl_rc=0, make_tarball=junk)
        self.assertFalse(ok)
        self.assertNotIn("bash", [c[0] for c in calls])

    def test_success_runs_installer(self):
        import tarfile, io
        def make(path):
            with tarfile.open(path, "w:gz") as tf:
                for name, body in [
                        ("illumoria-manager-main/install.sh", "#!/bin/bash\n"),
                        ("illumoria-manager-main/manager.py", "# x\n"),
                        ("illumoria-manager-main/app/menu.py",
                         'VERSION = "v9.9.9"\n')]:
                    data = body.encode()
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    tf.addfile(info, io.BytesIO(data))
        ok, calls = self._run_update(curl_rc=0, make_tarball=make)
        self.assertTrue(ok)
        self.assertEqual([c[0] for c in calls], ["curl", "tar", "bash"])


class TestPsiphonMulti(unittest.TestCase):
    def test_validate_ports(self):
        self.assertEqual(
            protocols.validate_psiphon_ports(
                {"ossh": 8443, "ssh": 2222, "quic": 8444, "tls": 8445}),
            {"ossh": 8443, "ssh": 2222, "quic": 8444, "tls": 8445})
        self.assertEqual(
            protocols.validate_psiphon_ports({"ossh": 8444, "ssh": 0}),
            {"ossh": 8444})
        with self.assertRaises(ValueError):  # duplicate number tcp vs udp
            protocols.validate_psiphon_ports({"ossh": 8444, "quic": 8444})
        with self.assertRaises(ValueError):  # all disabled
            protocols.validate_psiphon_ports(
                {"ossh": 0, "ssh": 0, "quic": 0, "tls": 0})
        with self.assertRaises(ValueError):
            protocols.validate_psiphon_ports({"ossh": 70000})

    def test_port_holder(self):
        ss = ("Netid State Recv-Q Send-Q Local Address:Port Peer "
              "Address:Port Process\n"
              'tcp LISTEN 0 4096 0.0.0.0:2222 0.0.0.0:* '
              'users:(("sshd",pid=1,fd=5))\n'
              'udp UNCONN 0 0 0.0.0.0:8444 0.0.0.0:* '
              'users:(("psiphond",pid=2,fd=9))\n')
        self.assertEqual(protocols.port_holder(2222, "tcp", ss), "sshd")
        self.assertEqual(protocols.port_holder(8444, "udp", ss), "psiphond")
        self.assertIsNone(protocols.port_holder(8444, "tcp", ss))
        self.assertIsNone(protocols.port_holder(9999, "tcp", ss))

    def test_entry_region_roundtrip(self):
        entry = '0 0 0 0 {"tag":"fixture","ipAddress":"192.0.2.1"}'
        out = protocols._psiphon_entry_with_region(entry.encode().hex(), "SG")
        decoded = bytes.fromhex(out).decode()
        self.assertIn('"region":"SG"', decoded)
        out2 = protocols._psiphon_entry_with_region(out, None)
        self.assertNotIn("region", bytes.fromhex(out2).decode())

    def test_markers_legacy_and_upgraded(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "psiphon"))
            with open(os.path.join(d, "psiphon", "ossh-port"), "w") as f:
                f.write("8444\n")
            self.assertEqual(protocols.psiphon_ports(d), {"ossh": 8444})
            for key, val in (("ssh", "2223"), ("quic", "8446"),
                             ("tls", "0"), ("location", "BG")):
                with open(os.path.join(d, "psiphon", key + "-port"
                                       if key != "location" else "location"),
                          "w") as f:
                    f.write(val + "\n")
            self.assertEqual(protocols.psiphon_ports(d),
                             {"ossh": 8444, "ssh": 2223, "quic": 8446})
            self.assertEqual(protocols.psiphon_location(d), "BG")
            self.assertIn("QUIC-OSSH 8446/udp",
                          protocols.psiphon_ports_display(d))

    def test_detect_country_mocked_and_cached(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []
            def fetch(url):
                calls.append(url)
                return "BG\n" if "ipapi" in url else ""
            self.assertEqual(
                protocols.detect_server_country(d, fetch=fetch), "BG")
            # cached: second call must not fetch again
            self.assertEqual(
                protocols.detect_server_country(
                    d, fetch=lambda u: "US"), "BG")
            self.assertEqual(
                protocols.detect_server_country(d, cache_only=True), "BG")
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(
                protocols.detect_server_country(d, cache_only=True))
            # JSON endpoint shape + fallback order
            def fetch2(url):
                return '{"country":"NL"}' if "country.is" in url else "junk"
            self.assertEqual(
                protocols.detect_server_country(d, fetch=fetch2), "NL")
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(protocols.detect_server_country(
                d, fetch=lambda u: ""))

    def test_region_warning_text(self):
        w = protocols.psiphon_region_warning("US", "NL")
        self.assertIn("label/filter", w)
        self.assertIn("does NOT change", w)
        self.assertIn("US", w)
        self.assertIn("NL", w)
        self.assertNotIn("≠", protocols.psiphon_region_warning("NL", "NL"))

    def test_glibc_incompatible_detected(self):
        fake = mock.Mock(stdout="", stderr=(
            "/usr/local/bin/psiphond: /lib64/libc.so.6: version "
            "`GLIBC_2.34' not found (required by psiphond)"))
        with mock.patch.object(protocols.os.path, "exists",
                               return_value=True), \
             mock.patch.object(protocols.subprocess, "run",
                               return_value=fake):
            ok, detail = protocols._psiphond_compatible("/x/psiphond")
        self.assertFalse(ok)
        self.assertIn("GLIBC_2.34", detail)

    def test_busy_port_refused_nothing_changed(self):
        with mock.patch.object(protocols, "port_holder",
                               return_value="sshd"):
            with self.assertRaises(RuntimeError) as cm:
                protocols.install_psiphon(ossh_port=8444, ssh_port=2222,
                                          quic_port=0, tls_port=0)
        self.assertIn("already used by sshd", str(cm.exception))

    def test_menu_opts_busy_reprompt_and_location(self):
        answers = iter(["8443", "2222", "2223", "8446", "8447", "12"])
        holders = {(2222, "tcp"): "sshd"}
        with mock.patch.object(menu, "ask",
                               side_effect=lambda *a, **k: next(answers)), \
             mock.patch.object(protocols, "port_holder",
                               side_effect=lambda p, t="tcp", **k:
                               holders.get((p, t))), \
             mock.patch.object(protocols, "firewall_note",
                               return_value="fw note"):
            opts = menu._psiphon_install_opts()
        self.assertEqual(opts, {"ossh_port": 8443, "ssh_port": 2223,
                                "quic_port": 8446, "tls_port": 8447,
                                "location": "US"})


class PhaseALicenseGraceTest(unittest.TestCase):
    """Expiry+7d read-only grace + days-left header (Phase A)."""
    def setUp(self):
        from app import license as lic
        self.lic = lic
        self.tmp = tempfile.mkdtemp()
        self.old = (lic.CONF_DIR, lic.LICENSE_FILE)
        lic.CONF_DIR = self.tmp
        lic.LICENSE_FILE = self.tmp + "/license.json"

    def tearDown(self):
        self.lic.CONF_DIR, self.lic.LICENSE_FILE = self.old

    def _save_expired_days_ago(self, days):
        import time
        from datetime import datetime, timezone
        exp = time.time() - days * 86400
        iso = datetime.fromtimestamp(exp, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.000Z")
        self.lic.save({"key": "ILLU-TEST", "ip": "1.2.3.4",
                       "status": "active", "expires_at": iso,
                       "last_verified": time.time()})

    def test_expired_within_7d_is_read_only_grace(self):
        self._save_expired_days_ago(3)
        self.assertEqual(self.lic.state(), "expired-grace")
        self.assertTrue(self.lic.menu_allowed())
        self.assertTrue(self.lic.read_only())
        self.assertFalse(self.lic.mutations_allowed())
        self.assertEqual(self.lic.grace_days_left(), 4)
        self.assertIn("read-only grace, 4 days left",
                      self.lic.header_line())

    def test_expired_past_7d_activation_only(self):
        self._save_expired_days_ago(8)
        self.assertEqual(self.lic.state(), "expired")
        self.assertFalse(self.lic.menu_allowed())
        self.assertFalse(self.lic.read_only())
        self.assertEqual(self.lic.grace_days_left(), 0)
        self.assertIn("Expired 8 days ago", self.lic.header_line())

    def test_days_left_header(self):
        import time
        from datetime import datetime, timezone
        exp = time.time() + 19.5 * 86400
        iso = datetime.fromtimestamp(exp, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.000Z")
        self.lic.save({"key": "ILLU-TEST", "ip": "1.2.3.4",
                       "status": "active", "expires_at": iso,
                       "last_verified": time.time()})
        self.assertEqual(self.lic.days_left(), 20)
        self.assertIn("(Verified, 20 days left)", self.lic.header_line())
        self.assertTrue(self.lic.mutations_allowed())

    def test_menu_mutation_blocked_in_grace_view_allowed(self):
        self._save_expired_days_ago(1)
        with mock.patch.object(menu.lic, "LICENSE_FILE",
                               self.lic.LICENSE_FILE), \
             mock.patch.object(menu.lic, "CONF_DIR", self.tmp):
            self.assertTrue(menu._ro_blocked())
            # mutating flow returns without prompting
            with mock.patch.object(menu, "ask",
                                   side_effect=AssertionError("prompted")):
                menu.create_flow()
                menu.restore_flow()
            # view flow still runs
            with mock.patch.object(menu.db, "list_users", return_value=[]):
                menu.list_flow()


class PhaseAOpenVpnTest(unittest.TestCase):
    def test_server_common_hardening(self):
        cfg = protocols.openvpn_server_common(
            "/etc/illumoria-manager/openvpn/pki", "/plugin.so",
            "/etc/illumoria-manager/openvpn/tls-crypt.key")
        for needle in ("dh none", "ecdh-curve prime256v1",
                       "tls-crypt /etc/illumoria-manager/openvpn/tls-crypt.key",
                       "data-ciphers AES-256-GCM:AES-128-GCM",
                       "auth SHA256"):
            self.assertIn(needle, cfg)
        self.assertNotIn("dh.pem", cfg)

    def test_single_ovpn_connection_blocks(self):
        cfg = protocols.openvpn_client_config(
            "bg.example.com", 1194, 7505, "CA-PEM\n", "TLS-KEY\n", "both")
        self.assertEqual(cfg.count("<connection>"), 2)
        self.assertLess(cfg.index("proto udp"), cfg.index("proto tcp-client"))
        self.assertIn("remote bg.example.com 1194", cfg)
        self.assertIn("remote bg.example.com 7505", cfg)
        self.assertIn("data-ciphers AES-256-GCM:AES-128-GCM", cfg)
        self.assertIn("auth SHA256", cfg)
        self.assertIn("<tls-crypt>\nTLS-KEY\n</tls-crypt>", cfg)
        self.assertIn("<ca>\nCA-PEM\n</ca>", cfg)
        udp_only = protocols.openvpn_client_config(
            "bg.example.com", 1194, 7505, "CA\n", "K\n", "udp")
        self.assertEqual(udp_only.count("<connection>"), 1)
        self.assertNotIn("tcp-client", udp_only)


class PhaseABackupSystemUsersTest(unittest.TestCase):
    def _etc(self, files):
        d = tempfile.mkdtemp()
        for name, text in files.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        return d

    SRC = {
        "passwd": "root:x:0:0:root:/root:/bin/bash\n"
                  "alice:x:1001:1005::/home/alice:/usr/local/bin/illumoria-shell\n"
                  "bob:x:1002:1002::/home/bob:/usr/local/bin/illumoria-shell\n"
                  "carol:x:1003:1003::/home/carol:/bin/bash\n",
        "shadow": "root:!:19000:0:99999:7:::\n"
                  "alice:$6$hashA:19000:0:99999:7::21000:\n"
                  "bob:$6$hashB:19000:0:99999:7::21000:\n"
                  "carol:$6$hashC:19000:0:99999:7:::\n",
        "group": "root:x:0:\nillumoria-users:x:1005:alice,bob\n",
        "gshadow": "root:!::\nillumoria-users:!::alice,bob\n",
    }

    def test_collect_only_illumoria_users(self):
        from app import backup
        etc = self._etc(self.SRC)
        entries = backup.collect_system_users(etc)
        self.assertIn("alice", entries["passwd"])
        self.assertIn("bob", entries["passwd"])   # supplementary member
        self.assertNotIn("carol", entries["passwd"])
        self.assertNotIn("root", entries["passwd"])
        self.assertNotIn("hashC", entries["shadow"])
        self.assertEqual(entries["group"].strip(),
                         "illumoria-users:x:1005:alice,bob")

    def test_backup_archive_600_and_restore_fresh(self):
        import stat, tarfile
        from app import backup
        etc = self._etc(self.SRC)
        conf = tempfile.mkdtemp()
        with open(os.path.join(conf, "manager.db"), "w") as f:
            f.write("db")
        bdir = tempfile.mkdtemp()
        path = backup.create_backup(backup_dir=bdir, etc=etc,
                                    paths=[(conf, "etc/illumoria-manager")])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with tarfile.open(path) as tar:
            names = tar.getnames()
        self.assertIn("system-users/passwd", names)
        self.assertIn("system-users/shadow", names)
        # fresh server: no illumoria group/users, uid 1001 taken by other
        root = tempfile.mkdtemp()
        retc = os.path.join(root, "etc")
        os.makedirs(retc)
        for name, text in {
                "passwd": "root:x:0:0:root:/root:/bin/bash\n"
                          "other:x:1001:1001::/home/other:/bin/bash\n",
                "shadow": "root:!:19000:0:99999:7:::\n"
                          "other:$6$hashO:19000:0:99999:7:::\n",
                "group": "root:x:0:\nother:x:1001:\n",
                "gshadow": "root:!::\n"}.items():
            with open(os.path.join(retc, name), "w") as f:
                f.write(text)
        summary = backup.restore_backup(path, root=root)
        self.assertEqual(sorted(summary["created"]), ["alice", "bob"])
        passwd = open(os.path.join(retc, "passwd")).read()
        shadow = open(os.path.join(retc, "shadow")).read()
        group = open(os.path.join(retc, "group")).read()
        self.assertIn("illumoria-users:x:1005:", group)
        self.assertIn("hashA", shadow)
        self.assertIn("hashO", shadow)          # existing user untouched
        self.assertNotIn("carol", passwd)
        alice = [l for l in passwd.splitlines()
                 if l.startswith("alice:")][0].split(":")
        self.assertNotEqual(alice[2], "1001")   # uid clash remapped
        self.assertEqual(alice[3], "1005")      # primary gid = group

    def test_restore_never_touches_system_accounts(self):
        from app import backup
        etc = self._etc({
            "passwd": "root:x:0:0:root:/root:/bin/bash\n",
            "shadow": "root:!:19000:0:99999:7:::\n",
            "group": "root:x:0:\n", "gshadow": "root:!::\n"})
        summary = backup.restore_system_users({
            "group": "illumoria-users:x:1005:root,evil\n",
            "passwd": "root:x:0:0:root:/root:/bin/bash\n"
                      "evil:x:1009:1005::/home/evil:/bin/bash\n",
            "shadow": "root:$6$pwned:19000:0:99999:7:::\n"
                      "evil:$6$hashE:19000:0:99999:7:::\n",
        }, etc=etc, make_homes=False)
        self.assertEqual(summary["skipped"], ["root"])
        self.assertEqual(summary["created"], ["evil"])
        shadow = open(os.path.join(etc, "shadow")).read()
        self.assertNotIn("pwned", shadow)
        self.assertIn("root:!:", shadow)

    def test_restore_rejects_unsafe_archive(self):
        import io, tarfile
        from app import backup
        path = os.path.join(tempfile.mkdtemp(), "bad.tar.gz")
        with tarfile.open(path, "w:gz") as tar:
            data = b"pwned"
            info = tarfile.TarInfo("etc/passwd")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        with self.assertRaises(ValueError):
            backup.restore_backup(path, root=tempfile.mkdtemp())

class PhaseBCTest(unittest.TestCase):
    def test_logs_filter_search_export(self):
        from app import logs as L
        lines = ["INFO ok", "ERROR boom", "WARNING careful", "INFO needle here"]
        self.assertEqual(L.filter_lines(lines, "ERROR"), ["ERROR boom"])
        self.assertEqual(L.filter_lines(lines, "WARN"), ["WARNING careful"])
        self.assertEqual(L.filter_lines(lines, "ALL", "needle"), ["INFO needle here"])
        import tempfile
        p = L.export("manager", "ALL", None, dest_dir=tempfile.mkdtemp())
        self.assertTrue(os.path.exists(p))
        self.assertEqual(oct(os.stat(p).st_mode)[-3:], "600")

    def test_tgbot_admin_only_and_stats(self):
        from app import tgbot
        cfg = {"token": "x", "admins": [1], "report": "daily", "last_report": 0}
        self.assertIn("Admin only", tgbot.handle(cfg, {"chat": {"id": 9}, "from": {"id": 2}, "text": "/stats"}, {}))
        self.assertTrue(tgbot.report_due(cfg, now=90000))
        cfg["last_report"] = 90000
        self.assertFalse(tgbot.report_due(cfg, now=90001))

    def test_webpanel_auth_i18n_page(self):
        from app import webpanel
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "webpanel.json")
        salt = "testsalt"
        webpanel.save_cfg({"salt": salt, "hash": webpanel._hash("pw123", salt), "port": 8888}, path)
        cfg = webpanel.load_cfg(path)
        self.assertTrue(webpanel.check_password("pw123", cfg))
        self.assertFalse(webpanel.check_password("wrong", cfg))
        for lang in ("en", "my", "th"):
            self.assertIn("Illumoria", webpanel.page(lang, "light", "x"))
        self.assertIn("not compatible", webpanel.I18N["en"]["note"])

class TestWsProxyV1(unittest.TestCase):
    def _mod(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "ws_proxy", os.path.join(ROOT, "servers", "ws_proxy.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_header_target_parse(self):
        m = self._mod()
        self.assertEqual(m.parse_target_port(b"GET / HTTP/1.1\r\nHost: x"), 22)
        self.assertEqual(m.parse_target_port(
            b"GET / HTTP/1.1\r\nx-illumoria-port: 7505"), 7505)
        self.assertEqual(m.parse_target_port(
            b"GET / HTTP/1.1\r\nX-Channel404-Port: 1194"), 1194)
        with self.assertRaises(ValueError):
            m.parse_target_port(b"GET / HTTP/1.1\r\nx-illumoria-port: 443")
        with self.assertRaises(ValueError):
            m.parse_target_port(b"GET / HTTP/1.1\r\nx-illumoria-port: abc")
        m.LEGACY = True
        self.assertEqual(m.parse_target_port(
            b"GET / HTTP/1.1\r\nx-illumoria-port: 7505"), 22)

    def test_menu_opts_v1_custom_ports(self):
        it = iter(["1", "1", "8080,8888"])
        def fake_ask(label, default=""):
            v = next(it, "")
            return v if v else default
        with mock.patch.object(menu, "ask", side_effect=fake_ask), \
             mock.patch.object(protocols, "port_holder", return_value=None):
            opts = menu._install_opts("ws-proxy")
        self.assertEqual(opts, {"mode": "ws", "version": "v1",
                                "ports": [8080, 8888]})

    def test_menu_opts_busy_port_cancels(self):
        it = iter(["1", "1", "80"])
        def fake_ask(label, default=""):
            v = next(it, "")
            return v if v else default
        with mock.patch.object(menu, "ask", side_effect=fake_ask), \
             mock.patch.object(protocols, "port_holder",
                               return_value="nginx"):
            self.assertIsNone(menu._install_opts("ws-proxy"))


class TestMustFix20261229(unittest.TestCase):
    """7 must-fix bugs from parity audit 2026-12-29."""

    def _tg(self, text=None, doc=None):
        m = {"chat": {"id": 1}, "from": {"id": 9}}
        if text is not None:
            m["text"] = text
        if doc:
            m["document"] = doc
        return m

    def test_tgbot_restore_not_swallowed_by_wizard(self):
        from app import tgbot
        cfg = {"token": "x", "admins": [9]}
        state = {1: {"steps": ["Username?"], "answers": []}}
        with mock.patch("app.license.gate",
                        return_value=("valid", True, True)):
            r = tgbot.handle(cfg, self._tg("/restore"), state)
            self.assertIn("Send the backup", r)
            # pending restore + confirm, wizard state present
            state = {1: {"restore": "/root/b.tar.gz", "steps": [],
                         "answers": []}}
            with mock.patch("app.backup.restore_backup",
                            return_value="restored") as rb:
                r = tgbot.handle(cfg, self._tg("/confirm-restore"), state)
            self.assertEqual(r, "restored")
            rb.assert_called_once()
            # document during adduser wizard reaches restore flow
            state = {1: {"steps": ["Username?"], "answers": []}}
            with mock.patch.object(tgbot, "_api",
                                   return_value={"result": {
                                       "file_path": "f/b.tar.gz"}}), \
                 mock.patch("urllib.request.urlopen") as uo, \
                 mock.patch("builtins.open", mock.mock_open()), \
                 mock.patch("os.chmod"):
                uo.return_value.__enter__.return_value.read.return_value = b"x"
                r = tgbot.handle(cfg, self._tg(doc={
                    "file_name": "b.tar.gz", "file_id": "1"}), state)
            self.assertIn("/confirm-restore", r)
            self.assertIn("restore", state[1])

    def test_tgbot_license_gate_blocks_mutations(self):
        from app import tgbot
        cfg = {"token": "x", "admins": [9]}
        with mock.patch("app.license.gate",
                        return_value=("expired-grace", False, True)):
            r = tgbot.handle(cfg, self._tg("/adduser a b"), {})
            self.assertIn("read-only", r)
        with mock.patch("app.license.gate",
                        return_value=("revoked", False, False)):
            r = tgbot.handle(cfg, self._tg("/stats"), {})
            self.assertIn("disabled", r)

    def test_webpanel_expiry_and_filtered_download(self):
        from app import webpanel
        self.assertEqual(
            webpanel._fmt_expiry({"expires_at": 1798761600}), "2027-01-01")
        src = open(os.path.join(ROOT, "app/webpanel.py")).read()
        self.assertIn("/logs/download?level=%s&q=%s", src)
        self.assertIn('logmod.export("manager", q.get("level"', src)
        self.assertIn("lic.gate()", src)

    def test_license_gate_states(self):
        from app import license as lic
        with mock.patch.object(lic, "state", return_value="expired-grace"):
            self.assertEqual(lic.gate(online=False),
                             ("expired-grace", False, True))
        with mock.patch.object(lic, "state", return_value="revoked"):
            self.assertEqual(lic.gate(online=False),
                             ("revoked", False, False))

    def test_cron_toggle_keeps_license_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cron")
            menu.write_cron(True, p)
            self.assertTrue(menu.auto_execution_status(p))
            self.assertIn("license-verify", open(p).read())
            menu.write_cron(False, p)
            body = open(p).read()
            self.assertFalse(menu.auto_execution_status(p))
            self.assertIn("license-verify", body)
            self.assertNotIn("--cron-check", body)

    def test_nginx_tls_listener(self):
        c = protocols.nginx_config(
            8880, cert=("/x/fullchain.pem", "/x/privkey.pem"), ssl_port=8881)
        self.assertIn("listen 8881 ssl;", c)
        self.assertIn("ssl_certificate /x/fullchain.pem;", c)
        self.assertNotIn("ssl;", protocols.nginx_config(8880, cert=False))

    def test_shared_password_requires_real_user(self):
        src = open(os.path.join(ROOT, "servers/udp_relay.py")).read()
        self.assertIn("shared password needs your", src)
        self.assertIn("err = check_account(username)", src)
        self.assertNotIn('username in ("zi", "shared") and verify_shared',
                         src)

    def test_hcr_tls_off_copy(self):
        src = open(os.path.join(ROOT, "app/phase4.py")).read()
        self.assertIn("plain SSH tunnel", src)
        self.assertIn("protocols.hcr_tls()", src)

    def test_worker_cf_ip_only(self):
        src = open(os.path.join(ROOT, "license-server/worker.js")).read()
        self.assertIn('const ip=String(cfIp||body.ip||"")', src)
        self.assertNotIn('body.ip||req.headers.get("CF-Connecting-IP")', src)


class TestOfficialBinaries(unittest.TestCase):
    def test_specs_pinned_https_sha256(self):
        self.assertEqual(set(official.SPECS),
                         {"udp-custom", "zivpn", "hcr"})
        for name, spec in official.SPECS.items():
            self.assertTrue(spec["url"].startswith("https://"), name)
            self.assertEqual(len(spec["sha256"]), 64, name)
            int(spec["sha256"], 16)
            warn = official.warning_text(name)
            self.assertIn("CLOSED THIRD-PARTY", warn)
            self.assertIn("no published license", warn)
            self.assertIn(spec["sha256"], warn)
        self.assertIn("contact@zivpn.com",
                      official.warning_text("zivpn"))
        self.assertIn("Provenance", official.warning_text("hcr"))
        self.assertIn("blanket", official.warning_text("udp-custom"))

    def test_arch_gate_amd64_only(self):
        self.assertEqual(official.check_arch("x86_64"), "amd64")
        self.assertEqual(official.check_arch("amd64"), "amd64")
        for machine in ("aarch64", "armv7l", ""):
            with self.assertRaises(RuntimeError):
                official.check_arch(machine)

    def test_official_requires_opt_in_confirm(self):
        for fn in (protocols.install_udp_custom, protocols.install_zivpn,
                   protocols.install_hcr):
            with self.assertRaises(RuntimeError) as ctx:
                fn(engine="official")
            self.assertIn("opt-in", str(ctx.exception))
        with self.assertRaises(ValueError):
            protocols.install_zivpn(engine="bogus")

    def test_download_sha256_fail_closed(self):
        payload = b"not the real binary"
        class Resp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "bin", "udp-custom")
            with self.assertRaises(RuntimeError) as ctx:
                official.download_verified(
                    "udp-custom", dest,
                    opener=lambda req, timeout=0: Resp(payload))
            self.assertIn("SHA256 mismatch", str(ctx.exception))
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".download"))

    def test_download_verified_and_hcr_tar_extract(self):
        payload = b"fake-binary-bytes"
        digest = hashlib.sha256(payload).hexdigest()
        class Resp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "udp-custom")
            with mock.patch.dict(official.SPECS["udp-custom"],
                                 {"sha256": digest}):
                got = official.download_verified(
                    "udp-custom", dest,
                    opener=lambda req, timeout=0: Resp(payload))
            self.assertEqual(got, digest)
            self.assertEqual(open(dest, "rb").read(), payload)
            # HCR: tarball hash + extracted binary hash both pinned
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                info = tarfile.TarInfo(
                    "httptweak-server-linux-amd64/assets/linux-amd64/"
                    "hcr-server")
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
            tar_bytes = buf.getvalue()
            dest2 = os.path.join(d, "hcr-server")
            with mock.patch.dict(official.SPECS["hcr"], {
                    "sha256": hashlib.sha256(tar_bytes).hexdigest(),
                    "binary_sha256": digest}):
                got = official.download_verified(
                    "hcr", dest2,
                    opener=lambda req, timeout=0: Resp(tar_bytes))
            self.assertEqual(got, digest)
            self.assertEqual(open(dest2, "rb").read(), payload)

    def test_configs(self):
        self.assertEqual(official.udp_custom_config()["listen"], ":36712")
        self.assertEqual(official.udp_custom_config()["auth"],
                         {"mode": "passwords"})
        zi = official.zivpn_config(["pw1"], "/c.pem", "/k.pem")
        self.assertEqual(zi["listen"], ":5667")
        self.assertEqual(zi["obfs"], "zivpn")
        self.assertEqual(zi["auth"]["config"], ["pw1"])
        args = official.hcr_args("/bin/hcr", 8080, "/c", "/k")
        for flag in ("--listen", "--target", "--transport",
                     "--max-connections", "--max-sessions",
                     "--max-sessions-per-ip"):
            self.assertIn(flag, args)
        self.assertIn("auto", args)

    def test_zivpn_password_sync_eligibility(self):
        now = 1_700_000_000
        users = [
            {"username": "ok", "locked": 0, "expires_at": now + 100,
             "quota_gb": 10, "used_bytes": 0},
            {"username": "locked", "locked": 1,
             "expires_at": now + 100, "quota_gb": 0, "used_bytes": 0},
            {"username": "expired", "locked": 0,
             "expires_at": now - 1, "quota_gb": 0, "used_bytes": 0},
            {"username": "quota", "locked": 0,
             "expires_at": now + 100, "quota_gb": 1,
             "used_bytes": 2 * 1024 ** 3},
        ]
        meta, passwords, changed = official.sync_zivpn_meta(users, {}, now)
        self.assertEqual(list(meta), ["ok"])
        self.assertTrue(changed)
        self.assertEqual(passwords, [meta["ok"]["password"]])
        self.assertEqual(meta["ok"]["quota_gb"], 10)
        # stable password + no change on re-sync
        meta2, _pw, changed2 = official.sync_zivpn_meta(users, meta, now)
        self.assertEqual(meta2["ok"]["password"], meta["ok"]["password"])
        self.assertFalse(changed2)
        # locking the last user drops to placeholder, counts as change
        users[0]["locked"] = 1
        meta3, _pw, changed3 = official.sync_zivpn_meta(users, meta, now)
        self.assertEqual(list(meta3), ["_placeholder"])
        self.assertTrue(changed3)

    def test_dnat_excludes(self):
        excludes = official.udp_dnat_excludes([8444, 53, 9999], 1194)
        for port in (53, 7300, 5667, 1194, 443, 36712, 8444, 9999):
            self.assertIn(port, excludes)
        ranges = protocols._dnat_ranges(excludes)
        for a, b in ranges:
            for port in excludes:
                self.assertFalse(a <= port <= b)
        self.assertEqual(official.zivpn_dnat_excludes([5667, 7000, 53]),
                         [7000])
        script = protocols.dnat_script("zivpn", 5667,
                                       [(6000, 6999), (7001, 19999)],
                                       iface="eth0")
        self.assertIn("illumoria-dnat:zivpn", script)
        self.assertIn("-C PREROUTING", script)
        self.assertIn("while iptables -t nat -D", script)

    def test_engine_marker_and_menu_choice(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(protocols.engine("zivpn", d), "equivalent")
            os.makedirs(os.path.join(d, "zivpn"))
            open(os.path.join(d, "zivpn", "engine"), "w").write("official\n")
            self.assertEqual(protocols.engine("zivpn", d), "official")
        # menu: official needs warning confirm; declining cancels
        def opts(name, answers):
            it = iter(answers)
            def fake_ask(label, default=""):
                v = next(it, "")
                return v if v else default
            with mock.patch.object(menu, "ask", side_effect=fake_ask):
                return menu._install_opts(name)
        self.assertIsNone(opts("zivpn", ["2", "n"]))
        self.assertIsNone(opts("hcr", ["2", ""]))
        got = opts("zivpn", ["2", "y", ""])
        self.assertEqual(got, {"engine": "official",
                               "official_confirm": True, "dnat": True})
        got = opts("hcr", ["2", "y", "18080"])
        self.assertEqual(got, {"engine": "official",
                               "official_confirm": True, "port": 18080})

    def test_dtunnel_note_and_defensive_warnings(self):
        self.assertIn("own DTunnel token", official.DTUNNEL_NOTE)
        self.assertIn("404", official.DTUNNEL_NOTE)
        warnings = official.dtunnel_defensive_warnings(
            hosts_text="1.2.3.4 dtunnel.example\n127.0.0.1 localhost\n",
            cert_paths=["/etc/falconfire.crt"],
            exists=lambda p: True)
        self.assertEqual(len(warnings), 2)
        self.assertIn("/etc/hosts pin", warnings[0])
        self.assertIn("falconfire.crt", warnings[1])
        self.assertEqual(official.dtunnel_defensive_warnings(
            hosts_text="", cert_paths=[], exists=lambda p: False), [])

    def test_backup_excludes_official_binaries(self):
        for name in ("etc/illumoria-manager/zivpn/bin/udp-zivpn",
                     "etc/illumoria-manager/udp-custom/bin/udp-custom",
                     "etc/illumoria-manager/hcr/bin/hcr-server"):
            info = tarfile.TarInfo(name)
            self.assertIsNone(backup._backup_filter(info), name)
        info = tarfile.TarInfo("etc/illumoria-manager/zivpn/config.json")
        self.assertIsNotNone(backup._backup_filter(info))

    def test_client_config_official_modes(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("udp-custom", "zivpn", "hcr"):
                os.makedirs(os.path.join(d, name))
                open(os.path.join(d, name, "engine"), "w").write(
                    "official\n")
            open(os.path.join(d, "hcr", "port"), "w").write("18080\n")
            with open(os.path.join(d, "zivpn", "users-meta.json"),
                      "w") as f:
                json.dump({"t1": {"password": "zipw123"}}, f)
            rows = [{"name": n, "active": True}
                    for n in ("udp-custom", "zivpn", "hcr")]
            user = {"username": "t1", "quota_gb": 0, "used_bytes": 0,
                    "conn_limit": 1, "expires_at": 4102444800}
            with mock.patch.object(phase4.db, "get_user",
                                   return_value=user), \
                 mock.patch.object(phase4.tools, "load_config",
                                   return_value={"domain": "h.example"}):
                text, _ = phase4.client_config(
                    "t1", "sshpw", save=False, status_rows=rows,
                    listening_ports={(36712, "udp"), (5667, "udp"),
                                     (18080, "tcp")},
                    base=d, ssh_ports=[22])
            self.assertIn("h.example:1-65535@t1:sshpw", text)
            self.assertIn("zipw123", text)
            self.assertIn("obfs: zivpn", text)
            self.assertIn("6000-50000", text)
            self.assertIn("OFFICIAL binary", text)
            self.assertIn("self-signed cert", text)
