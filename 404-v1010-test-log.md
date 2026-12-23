# Channel404 v1.0.10 Protocol Test Log (Phase A)

- Server: SG small 83.147.234.121, AlmaLinux 8.10, disk 3.9G, RAM 710MB
- Date: 2026-12-23 (Yangon afternoon)
- License: Verified, expiry 2027-01-22 (key redacted)
- Start disk free: 191M (95%) | End disk free: 504M (87%) — see dnf cache note below
- Method: menu pipe input, install -> ss/systemctl/handshake -> uninstall -> verify, one by one

## Main Menu (v1.0.10)

```
Developed by: 404\2.0 <🇲🇲/> (@nkka404)
Version: v1.0.10
System License Expiry : 2027-01-22 (Verified)

═══[ 👤 USER MANAGEMENT ]═══
  [ 1] Create New User              [ 6] Edit User Details
  [ 2] Delete User                  [ 7] List Managed Users
  [ 3] Renew User Account           [ 8] Generate Client Config
  [ 4] Lock User Account            [ 9] Create Trial Account
  [ 5] Unlock User Account          [10] View User Bandwidth
  [11] Bulk Create Users

═══[ 🌐 VPN & PROTOCOLS ]═══
  [12] Protocol Manager             [14] Traffic Monitor (Lite)
  [13] DT Proxy Manager             [15] Block Torrent (Anti-P2P)

═══[ ⚙️ SYSTEM SETTINGS ]═══
  [16] CloudFlare Free Domain       [19] Backup User Data
  [17] SSH Banner Config            [20] Restore User Data
  [18] Auto-Reboot Task             [21] Cleanup Expired Users
  [22] Update Script
  [23] Auto Execution               (Disabled)

═══[ 🔥 DANGER ZONE ]═══
  [99] Uninstall Script             [ 0] Exit
```

## Protocol Menu (main [12], exact order as displayed)

```
═══[ 🔌 PROTOCOL & PANEL MANAGEMENT ]═══
  --- TUNNELLING PROTOCOLS---
  [ 1] 🚀 Install badvpn (UDP 7300)                   (Inactive)
  [ 2] 🗑️ Uninstall badvpn
  [ 3] 🚀 Install udp-custom                          (Inactive)
  [ 4] 🗑️ Uninstall udp-custom
  [ 5] 🔒 Install SSL Tunnel (Port 444)               (Inactive)
  [ 6] 🗑️ Uninstall SSL Tunnel
  [ 7] 📡 Install/View DNSTT (Port 53)                (Inactive)
  [ 8] 🗑️ Uninstall DNSTT
  [ 9] 🦅 Install Websockets Proxy (Select Version)   (Inactive)
  [10] 🗑️ Uninstall Websockets Proxy
  [11] 🌐 Install/Manage Nginx Proxy (80/443)         (Active)
  [16] 🛡️ Install ZiVPN (UDP 5667)                   (Inactive)
  [17] 🗑️ Uninstall ZiVPN
  [22] 🚀 Install HCR Server (Port 8080)              (Inactive)
  [23] 🗑️ Uninstall HCR Server
  [18] 🛡️ Install Psiphon Server                     (Inactive)
  [19] 🗑️ Uninstall Psiphon Server
  [20] 🛡️ Install OpenVPN Server (UDP 1194)          (Inactive)
  [21] 🗑️ Uninstall OpenVPN Server
  --- 💻 MANAGEMENT PANELS ---
  [12] 💻 Install X-UI Panel                          (Not Installed)
  [13] 🗑️ Uninstall X-UI Panel
  [14] 💻 Install 3X-UI Panel                         (Not Installed)
  [15] 🗑️ Uninstall 3X-UI Panel
  [ 0] ↩️ Return to Main Menu
```

Note numbering/display order is NOT numeric: 11 Nginx, then 16/17 ZiVPN,
22/23 HCR, 18-21 Psiphon/OpenVPN, then panels 12-15 last.

## DT Proxy Menu (main [13])

```
═══[ 🚀 DT Proxy Management (Not Installed) ]═══
  [ 1] 🚀 Install DT Tunnel (Mod + Proxy)
  [ 2] ▶️ Launch DT Tunnel Management Menu
  [ 3] 🗑️ Uninstall DT Tunnel (Mod + Proxy)
  [ 0] ↩️ Return to Main Menu
```

## Nginx Manage Submenu (protocol [11], Active state)

```
--- 🌐 Nginx Main Proxy Management ---
Current Status: Active
  [ 1] 🛑 Stop Nginx Service
  [ 2] 🔄 Restart Nginx Service
  [ 3] ⚙️ Re-install/Re-configure (Change Ports)
  [ 4] 🔒 Request/Renew SSL (Certbot)
  [ 5] 🔥 Uninstall/Purge Nginx
  [ 0] ↩️ Return to previous menu
```
Inactive state shows only [1] Start, [3] Install/Configure, [5] Uninstall/Purge.

---

## Per-Protocol Results

### 1. badvpn [1]/[2] — FAIL (Alma/apt)
- Disk before 191M, after install attempt 191M, after uninstall 191M.
- No prompts. Output:
  - `ℹ️ No active firewall (UFW or firewalld) detected. Assuming ports are open.`
  - `🔄 Updating package lists...` / `📦 Installing all required packages...`
  - `No match for argument: g++` / `build-essential` / `libssl-dev` / `libnspr4-dev` / `libnss3-dev`
  - `Error: Unable to find a match: g++ build-essential libssl-dev libnspr4-dev libnss3-dev`
  - `📥 Cloning badvpn from github...` / `❌ Failed to change directory to build folder.`
- Root cause: Debian package names via apt-get shim -> dnf; git/gcc/cmake not present.
  It builds badvpn from source (udpgw), no prebuilt binary.
- Port 7300 never listened. Uninstall: `ℹ️ badvpn is not installed, skipping.`
- Ours: BadVPN 7300 prebuilt/working on BG.

### 2. udp-custom [3]/[4] — SUCCESS
- Disk 191M -> 187M installed -> 191M after uninstall.
- No prompts. Downloads binary (~4.6M), `Detected x86_64 (amd64)`.
- Service: `udp-custom.service` "UDP Custom by Channel404", active.
  ExecStart `/root/udp/udp-custom server -exclude 53,5300`, WorkingDirectory `/root/udp/`.
  Config `/root/udp/config.json` keys: listen, stream_buffer, receive_buffer, auth.mode.
- Listening: UDP *:36712. Journal: `UDP-Custom v1.4`, `Password authentication enabled`,
  `[addr::36712] Server up and running`. UDP send test ok.
- iptables: DNAT eth0 udp 1:52, 54:5299, 5301:65535 -> :36712 (all UDP except 53/5300).
  ⚠️ Uninstall did NOT remove these DNAT rules (cleaned manually at end).
- Uninstall clean: service/file/dir removed, port closed.
- Ours: own UDP relay 36712 — same port, same DNAT idea.

### 3. SSL Tunnel [5]/[6] — FAIL (HAProxy runtime dir)
- Disk 191M -> 191M -> 191M.
- Prompt: `Enter the port for the SSL tunnel [444]:` (blank = 444).
- Mechanism: HAProxy (rpm haproxy-1.8.27 el8, pre-existing) + self-signed cert
  `/etc/channel404/ssl/channel404.pem`, config `/etc/haproxy/haproxy.cfg`:
  `frontend ssh_ssl_in / bind *:444 ssl crt ... / backend ssh_backend / server ssh_server 127.0.0.1:22`, mode tcp.
- Error: `Job for haproxy.service failed...`
  `[ALERT] Starting frontend GLOBAL: cannot bind UNIX socket [/run/haproxy/admin.sock]`
  (/run/haproxy does not exist on Alma; stats socket path from default config.)
- Port 444 never listened, no TLS handshake possible.
- Uninstall: stops HAProxy, restores default/empty config, prompts
  `Delete the SSL certificate at /etc/channel404/ssl/channel404.pem? (y/n):` (blank kept cert).
- Ours: SSL 444 with LE cert, working.

### 4. DNSTT [7]/[8] — FAIL (auto DNS token invalid; custom needs domain)
- Disk 191M throughout. Port 53 never listened.
- Prompts:
  - `⚙️ Forcing release of Port 53 (stopping systemd-resolved)...`
  - `Please choose where DNSTT should forward traffic: [1] SSH (port 22) [2] V2Ray backend (VLESS/VMess/Trojan)`
  - `Enter your choice [2]:` (default V2Ray), `Enter the V2Ray backend port [default 8787]:`
  - `Auto-generate DNS records or use custom ones? (auto/custom) [auto]:`
- Auto path: `⚙️ Configuring DNS records for DNSTT...`
  `❌ Failed to create DNSTT records. API returned HTTP 401.`
  `Response: {"detail":"Invalid token.","code":"authentication_failed"}`
- Custom path (choice 1 SSH): `Enter SlowDNS NS Domain (e.g. ns.yourdomain.com):`
  empty -> `❌ Nameserver domain cannot be empty. Aborting.` (no DNS created, per instructions)
- Binary/service never installed, so mechanism beyond prompts untestable here.
- Uninstall: `ℹ️ DNSTT does not appear to be installed, skipping.`
- Ours: DNSTT 53 working (SlowDNS, DoH resolver note).

### 5. Websockets Proxy [9]/[10] — FALSE SUCCESS, crash-loop (glibc)
- Disk 191M -> 190M -> 191M.
- Version select (fetched from GitHub):
  `[1] v1.2-RustFast  [2] v1-vodafoneIE  [3] v0-WebSockets  [0] Cancel`,
  `Enter version number [1]:`, then `Enter port(s) ... (e.g., 8080 or 8080 8888) [8080]:`
- Tested ONE version only: v1.2-RustFast (falconproxy), binary `/usr/local/bin/falconproxy` 905K,
  service `falconproxy.service` ExecStart `falconproxy -p 8080`, Restart=always RestartSec=2s,
  config `/etc/channel404/falconproxy_config.conf` (PORTS, INSTALLED_VERSION).
- Menu claimed `✅ SUCCESS: Websockets Proxy v1.2-RustFast is installed and active. Listening on port(s): 8080`
  but service was `activating auto-restart`, nothing on 8080, curl failed.
- Journal exact: `/usr/local/bin/falconproxy: /lib64/libm.so.6: version 'GLIBC_2.29' not found`
  and `version 'GLIBC_2.30' not found` (Alma 8 glibc 2.28).
- Uninstall clean: service/binary/config removed.
- Ours: WS 80 / WSS 8443 own Python, working; no glibc dependency.

### 6. Nginx Proxy [11] — Active at start; purge + reinstall needs Alma fixes
- Start: Active 80/443. Config `/etc/nginx/conf.d/channel404.conf` (prior fix copy),
  ports file `/etc/channel404/nginx_ports.conf` (TLS_PORTS="443", HTTP_PORTS="80"),
  self-signed `/etc/ssl/certs/nginx-selfsigned.pem`.
- Mechanism: one server block listen 80 + 443 ssl http2;
  `location ~ ^/(?<fwdport>\d+)/(?<fwdpath>.*)$` -> `proxy_pass http://127.0.0.1:$fwdport...`
  (ANY port, no allowlist), `location /` -> `proxy_pass http://127.0.0.1:8080` (falconproxy).
  WS upgrade headers, proxy timeouts 1d/3600s.
- Handshake: `GET /22/` returned `SSH-2.0-OpenSSH_8.0`; `/` and https `/` = 502 (8080 backend dead).
- Purge [11]->[5], confirm y: `No match for argument: nginx-common` (Debian name),
  removed nginx + 63 deps (perl/fonts etc, Freed space: 51 M), /etc/nginx gone.
  Disk 504M -> 562M.
- Reinstall [11]->[3]: prompts `Enter TLS/SSL Port(s) [Default: 443]:`,
  `Enter HTTP/Non-TLS Port(s) [Default: 80]:`; installs nginx 1.14.1 el8 (64 pkgs, 51M),
  self-signed cert, claims `✅ SUCCESS: Nginx Reverse Proxy is active. TLS 443 HTTP 80`
  BUT only port 80 listened: config written to `/etc/nginx/sites-available/default`
  (Debian layout) which Alma nginx.conf does not include (conf.d only), and default
  server block still present. Disk after reinstall 185M (dnf cache refilled).
- Fixes re-applied (same as Dec 22): copy sites-available/default -> conf.d/channel404.conf;
  comment `grpc_socket_keepalive`, `proxy_socket_keepalive`, `grpc_read_timeout`,
  and the `if ($content_type ~* "GRPC") { grpc_pass ... }` line
  (first nginx -t error: `invalid port in upstream "127.0.0.1:$fwdport$is_args$args"`);
  comment default server block in nginx.conf (backup nginx.conf.bak404).
  Resulting channel404.conf identical to pre-test except commented GRPC if-line wording.
- Restored: nginx active 80/443, /22/ SSH banner ok, https 502 (no 8080 backend, expected).
- Ours: Nginx 8880 dynamic forward WITH allowlist (22/80/443/444/2222/8080/8443/8445 else 403).
  404 forwards any localhost port — wider exposure.

### 7. ZiVPN [16]/[17] — SUCCESS
- Disk 191M -> 180M -> 191M.
- No port prompt (fixed 5667). Binary `/usr/local/bin/zivpn` 11M, config `/etc/zivpn/config.json`
  keys listen/cert/key/obfs/auth, self-signed `/etc/zivpn/zivpn.crt/.key`,
  sysctl net.core.rmem_max/wmem_max=16777216.
- Prompt: `Enter passwords separated by commas (e.g., user1,user2) [Default: 'zi']:` (value redacted in report).
- Service `zivpn.service` active, UDP *:5667, journal `server up and running {"listen": ":5667"}`.
  Claims UDP 6000-19999 forwarded: iptables DNAT eth0 udp 6000:19999 -> :5667.
  Note: leftover udp-custom DNAT (5301:65535 -> 36712) was ahead in chain, shadowing this range.
- Uninstall needs y (`Are you sure you want to uninstall ZiVPN? (y/n):`, blank = Cancelled).
  Clean binary/service/config, ⚠️ DNAT rule left behind (cleaned manually at end).
- Ours: ZiVPN-equiv 5667, same port.

### 8. HCR Server [22]/[23] — SUCCESS
- Disk 191M -> 185M -> 191M.
- Prompts: `Enter HCR server port [default 8080]:`, `Enable TLS? (y/n) [default n]:`
- Binary `/usr/local/bin/hcr-server` 6.1M, service `hcr-server.service`,
  EnvironmentFile `/etc/hcr-server/hcr.env` (keys HCR_LISTEN/HCR_USERS_FILE/HCR_STATS_FILE),
  ExecStart `hcr-server -users /etc/hcr-server/users.txt`.
- Listening TCP *:8080. Journal: `hcr-server: listening on [::]:8080 (tls=false users=0 anonymous=false)`.
  Handshake: `curl http://127.0.0.1:8080/` -> `HTTP/1.1 404 Not Found {"error":"not found"}` (alive).
- Menu note: `Synced users: 0 (managed SSH users)`, `SlowDNS PRO: SSH type -> HCR mode...`,
  warns no active SSH users yet, users synced automatically.
- Uninstall y, clean.
- Ours: HCR-equiv 8445 (404 default 8080, TLS optional default off).

### 9. Psiphon [18]/[19] — FAIL (glibc), 25M binary left until config-delete
- Disk 191M -> 167M installed attempt -> 167M after plain uninstall -> 191M after delete-config uninstall.
- Prompts: `OSSH port (tcp) [default 8443]:`, `SSH port (tcp) [default 2222]:`,
  `QUIC-OSSH port (udp) [default 8444]:`, `TLS-OSSH port (tcp) [default 8445]:` (0 = disable),
  location list 1-16 (SG/JP/TH/MY/ID/VN/IN/HK/TW/KR/AU/US/CA/GB/DE/NL) or 2-letter code or 'none',
  default SG. Invalid choice 0 aborts.
- Downloads `psiphond-linux-amd64` to `/opt/404-psiphon/psiphond` (25M), then:
  `/opt/404-psiphon/psiphond: /lib64/libc.so.6: version 'GLIBC_2.32' not found`
  `version 'GLIBC_2.34' not found`. No config/service/ports.
- Uninstall y: `Failed to stop 404-psiphon.service: Unit not loaded`, prompts
  `Also delete the config and server entry? (y/n) [default n]:` — default keeps
  /opt/404-psiphon (binary) for entry reuse; answering y deletes, disk restored.
- Ours: Psiphon 8444 real psiphond working on BG (404 defaults OSSH 8443/SSH 2222/QUIC 8444/TLS 8445).

### 10. OpenVPN [20]/[21] — FAIL (config too new for OpenVPN 2.4.12)
- Disk 191M -> 190M -> 190M (package kept).
- Prompts: protocol `[1] UDP only (recommended) [2] TCP only [3] UDP + TCP [default 1]:`,
  `UDP port [default 1194]:`
- Installs openvpn-2.4.12-2.el8 (epel) + pkcs11-helper via dnf. Generates CA/server certs
  in `/etc/openvpn/server/` (ca.crt/ca.key/server.crt/server.key/ta.key/server-udp.conf),
  config port 1194 proto udp dev tun server 10.8.0.0/24 tls-crypt, NAT service
  `channel404-openvpn-nat.service`, MASQUERADE 10.8.0.0/24, ip_forward=1.
- Errors: `Options error: Unrecognized option ... [CMD-LINE]:1: genkey (2.4.12)` during setup, then
  service crash-loop: `Options error: Unrecognized option ... in server-udp.conf:16: data-ciphers (2.4.12)`
  (data-ciphers is OpenVPN 2.5+). Menu honestly reports
  `❌ OpenVPN Server (UDP) failed to start.` Port 1194 never listened.
- Uninstall y + delete CA y: services/NAT/config removed, POSTROUTING cleaned,
  note `The openvpn package was kept; remove it with: apt-get remove -y openvpn` (Debian hint).
- Ours: OpenVPN UDP 1194 + TCP 7505 working.

### 11. X-UI Panel [12]/[13] — FAIL (disk full from system update)
- Disk 190M -> 0M (100%) during install -> 432M after emergency dnf clean -> 508M after uninstall.
- Menu: `This will download and run the official installation script for X-UI.`
  `[1] Install the latest version [2] Install a specific version [0] Cancel` (blank = Invalid).
- Official script (alireza0/x-ui v1.16.0) first ran a full system update:
  `Install 4 Packages, Upgrade 174 Packages, Total download size: 955 M`
  (incl linux-firmware 684M, kernel-core, glibc-all-langpacks...).
  Download failed: `Curl error (23): Failed writing received data to disk/application ... linux-firmware... [Failed writing body]`
- Then downloaded x-ui tar.gz 46M to /usr/local, extract failed:
  `tar: x-ui/bin/xray-linux-amd64: Wrote only 6656 of 10240 bytes`,
  `tar: x-ui/bin/geoip.dat: Cannot write: No space left on device` (etc).
- Script still generated random port/username/password/base path (all redacted),
  claimed `x-ui v1.16.0 installation finished, it is up and running now...` but
  `Failed to enable unit: Unit file /etc/systemd/system/x-ui.service is masked.`
  `Failed to start x-ui.service: Unit x-ui.service is masked.` Panel port not listening.
  /usr/local/x-ui 76M partial, /etc/x-ui 60K.
- Emergency: `dnf clean all` removed 212 files, /var/cache/dnf 595M -> 3.9M, disk 0 -> 432M free.
  (Cache predated this test in part; end-state disk is therefore higher than start.)
- Uninstall [13] y: `thoroughly uninstall`, runs default uninstaller + full cleanup,
  removes files/dirs, daemon-reload. Leftover `/usr/bin/x-ui` script (37K) remained, removed manually.
- Ours: X-UI panel option exists in Illumoria Manager protocol list.

### 12. 3X-UI Panel [14]/[15] — SUCCESS (but disk-hungry)
- Disk 508M -> 23M (100% displayed) installed -> 185M after uninstall -> 504M after dnf clean.
- Menu adds: `Note: 3X-UI and X-UI share the same service, so installing 3X-UI replaces X-UI.`
  Same [1] latest / [2] specific / [0] cancel.
- Official script v3.13.0: small upgrades only (ca-certificates/openssl/tzdata),
  tar 56.4M checksum verified, Database Selection SQLite default / PostgreSQL,
  random port + credentials + base path + API token generated (redacted),
  SSL setup menu (1 LE domain / 2 LE IP / 3 custom / 4 skip; fed defaults -> skipped, HTTP-only warning),
  install-result.env mode 600 in /etc/x-ui.
- Running: x-ui.service active, panel TCP *:33928 (random), sub *:2096,
  xray localhost 127.0.0.1:62789 + 11111. curl panel root 404, sub root 404 (base path required).
  /usr/local/x-ui 162M, /etc/x-ui 608K, /var/cache/dnf refilled to 323M.
  Note: `systemd 239 ignores part of the hardening in x-ui.service` (ProtectHostname etc).
- Uninstall [15] y thorough, clean; /usr/bin/x-ui leftover again removed manually; dnf clean -> 504M.

### 13. DT Proxy (main [13]) — FAIL (installer bug)
- Disk 504M throughout, no ports/service.
- Install: `--- 🚀 Full DT Tunnel Installation ---`,
  `--- Step 1 of 2: Installing DT Tunnel Mod ---`,
  `This will download and run the prerequisite mod installer.`,
  `bash: line 1: 404:: command not found`,
  `❌ ERROR: DT Tunnel Mod installation failed. Aborting.` Step 2 never reached.
- Launch [2]: `❌ DT Proxy is not installed. Please use the install option first.`
- Uninstall [3]: `ℹ️ DT Proxy is not installed. Nothing to do.`
- Ours: DT Proxy-equiv 8080 working.

---

## End State (verified)
- Protocol menu: Nginx (Active), all others (Inactive), panels (Not Installed).
- Listening only: sshd 22, nginx 80, nginx 443. No UDP protocol ports.
- nginx active, /22/ -> SSH banner, https / -> 502 (expected, no 8080 backend).
- SSH intact, menu runs, license verified.
- Disk free 504M (87%) vs 191M at start — dnf cache cleaned twice (595M + 323M caches);
  openvpn package kept (~1M), haproxy failed-state reset, SSL cert file kept in /etc/channel404/ssl.
- iptables NAT PREROUTING/POSTROUTING empty after manual DNAT cleanup
  (udp-custom + ZiVPN uninstallers leave DNAT rules behind).
- Backup of pre-test nginx config: /root/backups/phaseA-nginx-pre/

## Mechanism Comparison vs Illumoria Manager (brief)
| Protocol | Channel404 v1.0.10 | Illumoria Manager |
|---|---|---|
| BadVPN | build from source, Debian pkgs, fails Alma | 7300 working |
| UDP | udp-custom binary 36712, DNAT all-but-53/5300, password auth | own relay 36712 |
| SSL | HAProxy 444 self-signed -> SSH, fails /run/haproxy | 444 LE cert working |
| DNSTT | SSH or V2Ray 8787 forward, auto-DNS API (401), custom NS domain | 53 working |
| WS | falconproxy versions, default 8080, glibc crash, false SUCCESS | own Python WS 80/WSS 8443 |
| Nginx | 80/443, /<anyport>/ forward + / -> 8080, Debian sites-available | 8880 allowlist forward |
| ZiVPN | real zivpn 5667 + DNAT 6000-19999, password prompt | equiv 5667 |
| HCR | hcr-server 8080, TLS optional, SSH-user sync | equiv 8445 |
| Psiphon | psiphond OSSH 8443/SSH 2222/QUIC 8444/TLS 8445 + location, glibc crash | real psiphond 8444 |
| OpenVPN | UDP/TCP/both choice, 1194, data-ciphers breaks 2.4.12 | UDP 1194 + TCP 7505 |
| DT | Mod+Proxy 2-step, step1 404 bug | equiv 8080 |
| Panels | X-UI + 3X-UI official scripts, random port/creds | X-UI panel |

## Menu numbering differences
- 404 main: users 1-11, Protocol Manager 12, DT Proxy 13, Traffic 14, Anti-P2P 15,
  system 16-23, Uninstall Script 99, Exit 0.
- 404 protocol submenu numbering is install/uninstall pairs but display order is
  1-11, 16/17, 22/23, 18-21, panels 12-15 — HCR (22/23) inserted before Psiphon (18/19),
  panels numbered in the middle but displayed last. DT Proxy is outside protocol menu (main 13).
- Ours (v0.6.x 404ui) mirrors 404 numbering 1-24+99 in main menu with extras under [24] More Tools;
  protocol pairs follow the same install/uninstall pattern.
