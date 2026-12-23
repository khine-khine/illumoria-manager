# Channel404 v1.0.10 — SG Small Resource စစ်ဆေးမှု + Wipe/Reinstall/Retest Log (မြန်မာ)

- Server: SG small 83.147.234.121, AlmaLinux 8.10, kernel 4.18.0-553.34.1.el8_10
- ရက်စွဲ: 2026-12-23 (Yangon နေ့လယ်/ညနေ)
- License: Verified, expiry 2027-01-22 (key ကို log ထဲ မထည့်ပါ)
- နည်းလမ်း: menu pipe input ဖြင့် protocol တစ်ခုချင်း install → listening/handshake စစ် → uninstall → စစ်။ Disk/RAM ကို အဆင့်တိုင်းမှာ တိုင်းထားသည်။
- မှတ်ချက်: dnf metadata cache က ~323 MB ရှိသည်။ ပထမ dnf/apt-get run မှာ disk free 1,860 MB → 1,541 MB ကျသွားတာ protocol ကြောင့် မဟုတ်ဘဲ cache ကြောင့်ပါ။ နောက်ပိုင်း item တွေရဲ့ disk delta က cache ရှိနေပြီးသား အခြေအနေကနေ တိုင်းထားလို့ protocol အစစ်အမှန် အရွယ်ကို ပြပါတယ်။

---

## ၁။ Resource Verdict — SG Small က Channel404 တစ်ခုတည်းအတွက် လောက်သလား

### Live တိုင်းတာချက် (wipe မလုပ်ခင်)

| အချက် | တန်ဖိုး |
|---|---|
| CPU | 1 core, Intel Xeon E5-2660 v3 @ 2.60GHz, load ~0.00–0.16 |
| RAM | စုစုပေါင်း 710 MB, used 77 MB, available 512 MB |
| Swap | /swapfile 768 MB (used 55 MB) — disk ထဲက 768 MB ကို swap က ယူထားသည် |
| Disk | စုစုပေါင်း 3,953 MB, used 3,229 MB, free 504 MB (87% ပြည့်) |
| Package အရေအတွက် | 426 ခု |
| 404 menu binary | 13 MB, limiter service RAM ~7.3 MB |
| nginx | master+worker RAM ~12.5 MB |

### Disk စားနေတဲ့ အကြီးဆုံး အရာများ (wipe မလုပ်ခင်)

| အရာ | အရွယ် | VPS မှာ လိုသလား |
|---|---|---|
| linux-firmware | ~1,020 MB (/usr/lib/firmware 1,221 MB) | မလို — physical hardware firmware တွေ |
| glibc-all-langpacks | ~416 MB (/usr/lib/locale 215 MB + locale-archive) | မလို — English တစ်ခုပဲ လိုသည် |
| iwl7260-firmware | ~184 MB | မလို — WiFi firmware |
| microcode_ctl | ~15 MB | မလို |
| dnf metadata cache | ~323 MB | ရှင်းလို့ရသည်၊ ဒါပေမယ့် dnf run တိုင်း ပြန်ပြည့်သည် |
| rescue initramfs+vmlinuz | ~62 MB | ရှင်းလို့ရသည် (rescue boot ပျောက်မည်) |
| journal log | ~31 MB | vacuum လုပ်လို့ရသည် |
| /usr စုစုပေါင်း | 2,082 MB | firmware+locale ဖယ်ရင် ~575 MB ပဲ ကျန်သည် |

### Protocol တစ်ခုချင်း resource လိုအပ်ချက် (ဒီ retest + အရင် test)

| Protocol | Disk | RAM (idle တိုး) | မှတ်ချက် |
|---|---|---|---|
| 404 menu + limiter | 13 MB | ~7 MB | |
| udp-custom | ~5 MB | ~+27 MB | |
| ZiVPN | ~11 MB | ~+4 MB | |
| HCR | ~7 MB | ~+2 MB | |
| Nginx (64 package) | ~58 MB | ~+6 MB | perl အပါအဝင် |
| SSL (HAProxy) | ~5 MB | — | fail ဖြစ်လို့ RAM မတိုင်း |
| WS falconproxy | 0.9–1.8 MB | — | crash-loop |
| Psiphon | 25 MB | — | glibc fail |
| OpenVPN | ~2 MB | — | config fail |
| 3X-UI panel | ~162 MB + dnf cache ~323 MB | — | အရင် test မှာ free 23 MB အထိ ကျခဲ့သည် |
| X-UI panel | ~76 MB (partial) + system update download 955 MB | — | အရင် test မှာ disk 0 MB အထိ ပြည့်ခဲ့သည် |
| dnf metadata cache | ~323 MB | | apt-get/dnf သုံးတဲ့ install တိုင်းမှာ ပြန်ပြည့်နိုင်သည် |

### Verdict (အဖြေ)

**RAM နဲ့ CPU က လောက်ပါတယ်။ Disk က အဓိက အကန့်အသတ်ပါ။**

- **RAM 710 MB**: idle used 65–77 MB ပဲ ရှိပြီး available ~510–535 MB ကျန်သည်။ Protocol တွေ idle RAM စားတာ တစ်ခုကို 2–27 MB ပဲ ရှိလို့ 404 + protocol အကုန် တစ်ပြိုင်နက် run ရင်တောင် RAM လောက်သည်။ Swap 768 MB လည်း ရှိသည်။ User အများကြီး တစ်ပြိုင်နက် သုံးရင်တော့ မစမ်းထားပါ။
- **CPU 1 core**: idle load ~0 ပါ။ Menu/protocol idle အတွက် လောက်သည်။ User များများ traffic များရင် 1 core က bottleneck ဖြစ်နိုင်သည် (မစမ်းထား)။
- **Disk 3.9 GB**: ဒါက ပြဿနာအစစ်ပါ။
  - Wipe မလုပ်ခင် free 504 MB ပဲ ရှိလို့ **မလောက်ပါ** — X-UI install က system update 955 MB download လုပ်လို့ disk 0 MB အထိ ပြည့်ပြီး fail ခဲ့သည်။ 3X-UI က free 23 MB အထိ ကျခဲ့သည်။
  - Firmware/langpack အပိုတွေ ရှင်းပြီးရင် free **1,876 MB (50%)** ရသည်။ ဒီအခြေအနေမှာ 404 တစ်ခုတည်း + protocol တွေအတွက် **လောက်သည်**။
  - ဒါပေမယ့် သတိထားရမှာက — dnf cache 323 MB က ပြန်ပြည့်နိုင်သည်၊ X-UI/3X-UI panel တစ်ခုက 162 MB + cache စားသည်၊ system update က ရာဂဏန်း MB download လုပ်နိုင်သည်။ Panel နှစ်ခု တစ်ပြိုင်နက် မတင်သင့်ပါ၊ cache ကို ပုံမှန် ရှင်းရပါမည်။
  - Swapfile 768 MB က disk ရဲ့ 19% ကို ယူထားသည်။ RAM 710 MB ပဲ ရှိလို့ swap ဖျက်ဖို့ မသင့်ပါ။
- **အရေးကြီးဆုံး အချက်**: Disk လောက်အောင် ရှင်းပြီးတာတောင် protocol 13 ခုထဲက 7 ခုက AlmaLinux နဲ့ မကိုက်လို့ fail ဖြစ်သည် (Debian package name, glibc version, config version ပြဿနာများ)။ ဆိုလိုတာက SG small ရဲ့ ပြဿနာက resource တစ်ခုတည်း မဟုတ်ဘဲ **OS compatibility** က အဓိကပါ။ Debian/Ubuntu မှာဆိုရင် ဒီ resource နဲ့ပဲ အများစု အလုပ်လုပ်နိုင်ခြေ ရှိသည် (မစမ်းထား)။

---

## ၂။ Backup + Wipe

### Backup (wipe မလုပ်ခင်)
- 404 config + nginx config + menu binary + apt-get shim + limiter service + SSL cert + sshd_config ကို tar.gz လုပ်ပြီး SG main (83.147.234.122) ရဲ့ `/root/backups/channel404-prewipe-20261223-0353.tar.gz` ဆီ ပို့ထားသည်။
- အရွယ် 5.4 MB, sha256 `7535a75cd0b1412313ef7a870f7ea5eccbba7331581e6a93d8ece012a84ab32a` — SG small, local, SG main သုံးနေရာလုံး တူညီကြောင်း စစ်ပြီးပါပြီ။

### Wipe လုပ်ခဲ့တာများ
1. Service တွေ ရပ်: nginx, channel404-limiter, haproxy, protocol service အကုန်။
2. 404 ဖျက်: `/usr/local/bin/menu`, trial-cleanup script, limiter service, `/etc/channel404`, `/etc/nginx`, `/etc/openvpn`, `/etc/zivpn`, `/etc/hcr-server`, `/opt/404-psiphon`, `/root/udp`, x-ui အကြွင်းများ, acme.sh, အဟောင်း script/log များ။
3. Package ဖျက်: linux-firmware (1.0 GB လွတ်), iwl7260-firmware (184 MB), microcode_ctl (15 MB), nginx+haproxy+openvpn နဲ့ dependency 67 ခု (56 MB)။
4. glibc-all-langpacks ကို glibc-langpack-en နဲ့ လဲ (416 MB → 837 KB; glibc က .5 ကနေ .55.1 ကို upgrade ဖြစ်သွားသည်၊ ဒါပေမယ့် glibc 2.28 ပဲ ဖြစ်လို့ glibc ပြဿနာတွေ မပျောက်ပါ)။
5. dnf cache ရှင်း, journal vacuum 10 MB, log အဟောင်းဖျက်, rescue kernel/initramfs ဖျက် (~62 MB), /tmp ရှင်း, iptables NAT flush။

### ထားခဲ့တာများ
- **SSH** (port 22) + **root password login** (`PermitRootLogin yes`, `PasswordAuthentication yes`) — မထိပါ။
- **apt-get shim** (`/usr/local/bin/apt-get`, dnf ကို ပြောင်းပေးတဲ့ script) — 404 က Debian ပုံစံ apt-get ခေါ်လို့ ဒီ shim ရှိမှ package install တွေ အလုပ်လုပ်သည်။ ဒါကြောင့် ထားခဲ့သည်။
- curl, wget, tar, socat, python3, jq, bc, cronie, iptables, stunnel, vnstat, epel-release — 404 installer/protocol တွေ လိုနိုင်လို့ ထားခဲ့သည်။
- Swapfile 768 MB — RAM နည်းလို့ ထားခဲ့သည်။

### Wipe ပြီးနောက် အခြေအနေ
- **Disk free 1,876 MB (50%)** — အရင် 504 MB ကနေ 3.7 ဆ တိုးလာသည်။ Used 1,857 MB ထဲမှာ swapfile 768 MB ပါပြီး OS+app အစစ်က ~1,089 MB ပဲ ရှိသည်။
- RAM used 66 MB, available 525 MB။
- Package 426 → 356 ခု။
- Listening port: sshd 22 ပဲ ကျန်သည်။
- SSH အသစ် ဝင်လို့ရကြောင်း စစ်ပြီးပါပြီ။

---

## ၃။ Channel404 Fresh Reinstall

- Command: `bash <(curl -Ls https://raw.githubusercontent.com/nyeinkokoaung404/channel404-manager/main/install.sh)`
- Installer က latest release **v1.0.10** ကို ရှာပြီး checksum စစ်ပြီး `/usr/local/bin/menu` မှာ တင်သည်။
- Activation prompt: `🔑 Enter Serial Key:` → key ထည့်တော့ `✅ License Verified! Valid until: 2027-01-22`
- Setup: user limiter service, bandwidth monitoring, trial cleanup script, SSH banner — အကုန် ✅ Setup finished။
- Install ပြီးနောက် disk free 1,863 MB, RAM used 71 MB, menu မှာ Version v1.0.10, License Expiry 2027-01-22 (Verified), Users 0, protocol အကုန် Inactive/Not Installed ပြသည်။

---

## ၄။ Protocol တစ်ခုချင်း Retest

> Disk/RAM ဂဏန်းတွေက "install မလုပ်ခင် → install ပြီးနောက် → uninstall ပြီးနောက်" ပုံစံပါ။ dnf cache 323 MB ရှိနေပြီး အခြေအနေက တိုင်းထားလို့ delta က protocol အစစ်ပါ (badvpn ပဲ cache အသစ် ပြည့်တာ ပါဝင်သည်)။

### 4.1 badvpn (UDP 7300) — ❌ FAIL
- Menu: main [12] → protocol [1] install, [2] uninstall။ Prompt မရှိပါ။
- Disk 1,860 → 1,541 MB (dnf metadata cache 323 MB ပြည့်သွားလို့) → uninstall+cache clean 1,860 MB ပြန်ရ။ RAM used 67 → 68 MB။
- Output: `Updating package lists...` → `No match for argument: g++ / build-essential / libssl-dev / libnspr4-dev / libnss3-dev` → `Error: Unable to find a match` → `Cloning badvpn from github...` → `❌ Failed to change directory to build folder.`
- Port 7300 မပွင့်ပါ။ Uninstall: `badvpn is not installed, skipping.`
- **အကြောင်းရင်း**: Debian package name တွေကို apt-get (shim ကနေ dnf) နဲ့ တင်ဖို့ ကြိုးစားလို့ Alma မှာ မတွေ့ပါ။ Source ကနေ build လုပ်တဲ့ ပုံစံဖြစ်ပြီး prebuilt binary မပါပါ။ Disk များလာလည်း မပျောက်တဲ့ ပြဿနာပါ။

### 4.2 udp-custom (UDP 36712) — ✅ SUCCESS
- Menu [3] install, [4] uninstall။ Prompt မရှိပါ။
- Disk 1,860 → 1,855 MB (−5 MB) → uninstall 1,860 MB။ RAM used 67 → 94 MB (+27 MB) → 67 MB။
- Binary download, service `udp-custom` active, UDP *:36712 listening, journal `UDP-Custom v1.4`, `Password authentication enabled`, `Server up and running`။
- iptables DNAT: UDP 1:52, 54:5299, 5301:65535 → :36712 (53/5300 ကလွဲလို့ အကုန်)။
- ⚠️ **Uninstall က DNAT rule တွေ မဖျက်ပါ** — ကိုယ်တိုင် flush လုပ်ရသည်။

### 4.3 SSL Tunnel (Port 444) — ❌ FAIL
- Menu [5] install, [6] uninstall။ Prompt: `Enter the port for the SSL tunnel [444]:` (blank = 444)။
- Disk 1,541 → 1,536 MB (−5 MB, HAProxy package တင်လို့) → uninstall 1,536 MB (package ကျန်ခဲ့သည်)။ RAM used 68 → 72 MB။
- HAProxy မရှိလို့ installer ကိုယ်တိုင် တင်ပေးသည် (haproxy 1.8.27 el8), self-signed cert `/etc/channel404/ssl/channel404.pem` ထုတ်သည်၊ ဒါပေမယ့် service fail: `cannot bind UNIX socket [/run/haproxy/admin.sock]` — Alma မှာ `/run/haproxy` directory မရှိလို့ပါ။
- Port 444 မပွင့်ပါ၊ TLS handshake မရပါ။ Uninstall မှာ cert ဖျက်မလား မေးသည် (y ဖြေပြီး ဖျက်ခဲ့သည်)။

### 4.4 DNSTT (Port 53) — ❌ FAIL
- Menu [7] install, [8] uninstall။
- Disk 1,536 → 1,535 MB → uninstall 1,535 MB။ RAM used 72 MB မပြောင်း။
- Prompt များ: forward ရွေးရန် [1] SSH (22) / [2] V2Ray backend (default 2), V2Ray port [8787], `Auto-generate DNS records or use custom ones? (auto/custom) [auto]:`
- **Auto လမ်းကြောင်း**: `Configuring DNS records...` → `❌ Failed to create DNSTT records. API returned HTTP 401.` / `{"detail":"Invalid token.","code":"authentication_failed"}` — 404 ရဲ့ DNS API token အလုပ်မလုပ်ပါ။
- **Custom လမ်းကြောင်း** (SSH forward ရွေး): `Enter SlowDNS NS Domain (e.g. ns.yourdomain.com):` — domain မရှိလို့ blank ထားတော့ `❌ Nameserver domain cannot be empty. Aborting.`
- Port 53 မပွင့်ပါ။ Binary/service တင်တဲ့အဆင့်ထိ မရောက်ပါ။

### 4.5 Websockets Proxy — version ၃ မျိုးလုံး ❌ FALSE SUCCESS (glibc)
- Menu [9] install, [10] uninstall။ Prompt: version ရွေး [1] v1.2-RustFast / [2] v1-vodafoneIE / [3] v0-WebSockets, port [8080]။
- Version ၃ မျိုးလုံး menu က `✅ SUCCESS: ... is installed and active. Listening on port(s): 8080` လို့ ပြောပေမယ့် **အမှန်တကယ် port 8080 မပွင့်ပါ**, service က activating (crash-loop), curl fail ဖြစ်သည်။
  - v1.2-RustFast (binary 905 KB): `GLIBC_2.29 not found`, `GLIBC_2.30 not found`။ Disk −1 MB။
  - v1-vodafoneIE (binary 1.8 MB): `GLIBC_2.32 / 2.33 / 2.34 not found`။ Disk −2 MB။
  - v0-WebSockets (binary 918 KB): `GLIBC_2.29 / 2.30 not found`။ Disk −1 MB။
- **အကြောင်းရင်း**: AlmaLinux 8 ရဲ့ glibc က 2.28 ပဲ ရှိပြီး binary တွေက ပိုသစ်တဲ့ glibc နဲ့ build လုပ်ထားလို့ပါ။ Menu က service တကယ် run မ� run မစစ်ဘဲ SUCCESS ပြောတာ အန္တရာယ်ရှိသည်။
- Uninstall ၃ ခုလုံး သန့်ရှင်းစွာ ပျောက်သည်၊ disk ပြန်ရသည်။

### 4.6 Nginx Proxy (80/443) — ⚠️ Fix လုပ်မှ အလုပ်လုပ်
- Menu [11] → Inactive အခြေအနေမှာ [3] Install/Configure, prompt `Enter TLS/SSL Port(s) [443]:`, `Enter HTTP/Non-TLS Port(s) [80]:`။
- Disk 1,535 → 1,477 MB (−58 MB, nginx + dependency 64 package) → purge ပြီးနောက် 1,535 MB ပြန်ရ။ RAM used 69 → 75 MB။
- Raw install: `✅ SUCCESS: Nginx Reverse Proxy is active` လို့ ပြောပေမယ့် **port 80 ပဲ ပွင့်ပြီး 443 မပွင့်ပါ**, menu မှာလည်း Inactive ပြနေသည်။
- **အကြောင်းရင်း**: Config ကို Debian ပုံစံ `/etc/nginx/sites-available/default` မှာ ရေးထားပြီး Alma nginx က `conf.d/` ပဲ ဖတ်လို့ပါ။
- **Fix များ** (အရင် Dec 22 က fix တွေအတိုင်း ပြန်ထည့်): sites-available/default ကို `conf.d/channel404.conf` ကို copy, `grpc_read_timeout`/`grpc_socket_keepalive` directive တွေ comment, nginx.conf ထဲက default server block ကို comment (backup `nginx.conf.bak404`)။
- Fix ပြီးနောက်: nginx active, 80+443 နှစ်ခုလုံး ပွင့်, `GET /22/` က `SSH-2.0-OpenSSH_8.0` ပြန်သည် (SSH forward အလုပ်လုပ်), root `/` က 502 (8080 backend မရှိလို့ မျှော်လင့်ထားတဲ့အတိုင်း)။
- Purge [11]→[5], confirm y: `No match for argument: nginx-common` (Debian name) ပြပေမယ့် nginx+dependency တွေ ပျောက်ပြီး `Freed space: 51 M`, `/etc/nginx` လုံးဝ ပျောက်သည်။

### 4.7 ZiVPN (UDP 5667) — ✅ SUCCESS
- Menu [16] install, [17] uninstall။ Prompt: `Enter passwords separated by commas [Default: ...]:` (default သုံးခဲ့သည်)။
- Disk 1,535 → 1,524 MB (−11 MB, binary 11 MB) → uninstall 1,535 MB။ RAM used 68 → 72 MB။
- Service active, UDP *:5667 listening, journal `server up and running {"listen": ":5667"}`, self-signed cert ထုတ်သည်။
- iptables DNAT: UDP 6000:19999 → :5667။
- ⚠️ Uninstall က DNAT rule မဖျက်ပါ — ကိုယ်တိုင် flush လုပ်ရသည်။ Uninstall confirm y လိုသည်။

### 4.8 HCR Server (Port 8080) — ✅ SUCCESS
- Menu [22] install, [23] uninstall။ Prompt: `Enter HCR server port [default 8080]:`, `Enable TLS? (y/n) [default n]:` (နှစ်ခုလုံး default)။
- Disk 1,535 → 1,528 MB (−7 MB, binary 6.1 MB) → uninstall 1,534 MB။ RAM used 70 → 72 MB။
- Service active, TCP *:8080 listening, `curl http://127.0.0.1:8080/` → `HTTP/1.1 404 Not Found {"error":"not found"}` (အသက်ရှင်ကြောင်း သက်သေ), journal `listening on [::]:8080 (tls=false users=0)`။
- `Synced users: 0` — SSH user မရှိသေးလို့ သတိပေးသည်။ Uninstall confirm y, သန့်ရှင်းသည်။

### 4.9 Psiphon — ❌ FAIL (glibc)
- Menu [18] install, [19] uninstall။ Prompt များ: OSSH port [8443], SSH port [2222], QUIC-OSSH port [8444], TLS-OSSH port [8445] (0 = ပိတ်), location ရွေး [default SG] — အကုန် default သုံးခဲ့သည်။
- Disk 1,534 → 1,509 MB (−25 MB, psiphond binary 25 MB) → uninstall (config ပါ ဖျက် y) 1,534 MB ပြန်ရ။ RAM မပြောင်း။
- Download ပြီးတာနဲ့: `GLIBC_2.32 not found`, `GLIBC_2.34 not found` → `❌ Failed to generate the Psiphon config.`
- Port 8443/2222/8444/8445 တစ်ခုမှ မပွင့်ပါ။ Uninstall မှာ config/entry ဖျက်မလား မေးပြီး default က မဖျက်ပါ — y ဖြေမှ 25 MB binary ပျောက်သည်။

### 4.10 OpenVPN (UDP 1194) — ❌ FAIL (config version)
- Menu [20] install, [21] uninstall။ Prompt: protocol [1] UDP only (default) / [2] TCP / [3] နှစ်ခုလုံး, UDP port [1194]။
- Disk 1,534 → 1,532 MB (−2 MB) → uninstall 1,532 MB (openvpn package ကျန်ခဲ့သည်)။ RAM မပြောင်း။
- Installer က openvpn 2.4.12 (epel) တင်ပေးပြီး CA/server cert ထုတ်သည်၊ ဒါပေမယ့်:
  - `Options error: Unrecognized option ... genkey (2.4.12)` (setup အဆင့်)
  - Service crash: `Unrecognized option in server-udp.conf:16: data-ciphers (2.4.12)` — data-ciphers က OpenVPN 2.5+ မှ ရှိတဲ့ option ပါ။
- Menu က ရိုးသားစွာ `❌ OpenVPN Server (UDP) failed to start` ပြောသည်။ Port 1194 မပွင့်ပါ။
- Uninstall: CA/cert ဖျက်မလား မေး (y ဖျက်ခဲ့), NAT rule သန့်ရှင်း, ဒါပေမယ့် `The openvpn package was kept; remove it with: apt-get remove -y openvpn` လို့ Debian hint ပေးသည်။


### 4.11 X-UI Panel — ✅ SUCCESS (wipe ပြီးနောက်; အရင်က disk ပြည့်လို့ fail)
- Menu [12] install → `[1] Install the latest version / [2] specific version / [0] Cancel` မှာ 1 ရွေးခဲ့သည်။ Official script (alireza0/x-ui v1.16.0) က prompt တွေမှာ default (blank) တွေပဲ ပေးခဲ့သည်။
- Disk 1,532 → install ပြီးနောက် 531 MB → uninstall 672 MB → dnf cache clean ပြီးနောက် 1,851 MB။ RAM used 70 → 93 MB (x-ui RSS ~52 MB + xray RSS ~30 MB) → uninstall 69 MB။
- Official script က အရင်ဆုံး **full system update** လုပ်သည်: `Upgrade 163 Packages, Total download size: 858 M`။ Download ပြီးပေမယ့် transaction test fail ဖြစ်သည်:
  - `installing package linux-firmware-... needs 1306MB on the / filesystem` (weak dependency အနေနဲ့ firmware ပြန်တင်ဖို့ ကြိုးစားလို့ပါ — wipe မှာ ဖျက်ထားတဲ့ firmware က update မှာ ပြန်ပါလာသည်)
  - kernel-core အပါအဝင် package အများစုက `needs 1434MB` စသဖြင့် ပြသည်။ ဆိုလိုတာက **system update ကိုယ်တိုင်က ဒီ disk မှာ မဆန့်ပါ**၊ update မဖြစ်ဘဲ ကျန်ခဲ့သည်။
- ဒါပေမယ့် script က ဆက်သွားပြီး panel တင်အောင်မြင်သည်: `x-ui v1.16.0 installation finished, it is up and running now...`, service active, panel port 9109 (random), xray 127.0.0.1:62789, panel root curl 404 (base path လိုလို့ ပုံမှန်), `/usr/local/x-ui` 141 MB, dnf cache 1,183 MB အထိ ပြည့်သွားသည်။
- ⚠️ သတိပြုရန်: Install တစ်ခုတည်းနဲ့ disk free 1,532 → 531 MB ကျသွားသည်။ Cache မရှင်းရင် နောက် install တွေ disk ပြည့်နိုင်သည်။
- Uninstall [13] confirm y: thorough uninstall သန့်ရှင်းသည်၊ ဒါပေမယ့် `/usr/bin/x-ui` script အကြွင်း ကျန်ခဲ့လို့ ကိုယ်တိုင် ဖျက်ရသည်။

### 4.12 3X-UI Panel — ✅ SUCCESS
- Menu [14] install → 1 (latest) ရွေးခဲ့သည်။ Menu က `Note: 3X-UI and X-UI share the same service, so installing 3X-UI replaces X-UI` လို့ သတိပေးသည်။
- Disk 1,851 → 1,369 MB (−482 MB: panel 162 MB + dnf cache ~320 MB) → uninstall 1,532 MB → cache clean 1,851 MB။ RAM used 69 → 129 MB (x-ui RSS ~109 MB + xray RSS ~33 MB) → uninstall 68 MB။
- Official script v3.13.0: tar 56.4 MB download, checksum verified, Database Selection မှာ SQLite (default), random port/username/password/base path ထုတ် (log ထဲ မထည့်ပါ), SSL setup menu မှာ default တွေပေးလို့ skip ဖြစ်ပြီး HTTP-only warning ပြသည်။
- Service active, panel port 50327 (random), subscription port 2096, xray 127.0.0.1:62789 + 11111, panel/sub root curl 404 (base path လိုလို့ ပုံမှန်)။
- Uninstall [15] confirm y: thorough, `/usr/bin/x-ui` အကြွင်း ကိုယ်တိုင် ဖျက်ရသည်။

### 4.13 DT Proxy (main menu [13]) — ❌ FAIL (installer bug)
- Menu: main [13] → [1] Install / [2] Launch / [3] Uninstall။
- Disk 1,851 MB မပြောင်း, RAM used 67 MB မပြောင်း, port/service ဘာမှ မပွင့်ပါ။
- Install: `--- Full DT Tunnel Installation ---` → `--- Step 1 of 2: Installing DT Tunnel Mod ---` → `bash: line 1: 404:: command not found` → `❌ ERROR: DT Tunnel Mod installation failed. Aborting.` Step 2 ကို မရောက်ပါ။
- Launch [2]: `❌ DT Proxy is not installed. Please use the install option first.`
- Uninstall [3]: `DT Proxy is not installed. Nothing to do.`
- **အကြောင်းရင်း**: Installer ကိုယ်တိုင်ရဲ့ bug ပါ (OS/disk နဲ့ မဆိုင်ပါ)။

---

## ၅။ အကျဉ်းချုပ် Table

| Protocol | ရလဒ် | Disk (install) | RAM တိုး | Fail အကြောင်းရင်း |
|---|---|---|---|---|
| badvpn 7300 | ❌ | cache 323 MB သာ | — | Debian package name |
| udp-custom 36712 | ✅ | −5 MB | +27 MB | (DNAT အကြွင်း ကျန်) |
| SSL 444 | ❌ | −5 MB | — | /run/haproxy မရှိ |
| DNSTT 53 | ❌ | −1 MB | — | DNS API 401 / domain လို |
| WS (3 version လုံး) | ❌ false SUCCESS | −1~2 MB | — | glibc 2.29–2.34 လို |
| Nginx 80/443 | ⚠️ fix လုပ်မှ ✅ | −58 MB | +6 MB | sites-available vs conf.d |
| ZiVPN 5667 | ✅ | −11 MB | +4 MB | (DNAT အကြွင်း ကျန်) |
| HCR 8080 | ✅ | −7 MB | +2 MB | |
| Psiphon | ❌ | −25 MB | — | glibc 2.32/2.34 လို |
| OpenVPN 1194 | ❌ | −2 MB | — | data-ciphers (2.5+ option) |
| X-UI panel | ✅ | −1,001 MB (cache အပါ) | +23 MB | system update မဆန့်၊ panel တော့ ရ |
| 3X-UI panel | ✅ | −482 MB (cache အပါ) | +60 MB | |
| DT Proxy | ❌ | 0 | — | installer bug `404::` |

- ✅ အောင်မြင် 5 ခု (udp-custom, ZiVPN, HCR, X-UI, 3X-UI), ⚠️ fix လုပ်မှ ရတာ 1 ခု (Nginx), ❌ fail 7 ခု (badvpn, SSL, DNSTT, WS, Psiphon, OpenVPN, DT)။
- အရင် test နဲ့ ကွာခြားချက်: X-UI က အရင်က disk ပြည့်လို့ fail ခဲ့ပြီး အခု wipe ပြီးနောက် အောင်မြင်သည်။ ကျန်တာအားလုံး အရင်အတိုင်းပဲ ဖြစ်သည် — disk များလာလို့ ပျောက်သွားတဲ့ ပြဿနာ X-UI တစ်ခုပဲ ရှိသည်။

## ၆။ နောက်ဆုံး အခြေအနေ (Final State)

- Nginx ကို ပြန်တင်ပြီး Alma fix တွေ (conf.d copy, grpc directive comment, GRPC if-line comment, default server block comment) ပြန်ထည့်ထားသည်။ **Nginx Active, port 80+443 ပွင့်, `GET /22/` → SSH banner, root 502 (backend မရှိလို့ ပုံမှန်)**, menu မှာ Nginx (Active), ကျန် protocol အကုန် Inactive, panel တွေ Not Installed။
- **Disk free 1,793 MB (52% used)**, RAM used 73 MB / 710 MB, available ~523 MB, swap used 44 MB။
- Listening: sshd 22, nginx 80, nginx 443 ပဲ ရှိသည်။ UDP protocol port မရှိပါ။ iptables NAT သန့်ရှင်းသည် (DNAT အကြွင်းတွေ flush လုပ်ပြီး)။
- SSH + root password login အတိုင်းရှိသည်၊ apt-get shim ရှိသည်၊ 404 v1.0.10 license Verified expiry 2027-01-22။
- dnf cache ရှင်းထားသည် — နောက် dnf/apt-get run မှာ ~323 MB ပြန်ပြည့်နိုင်တာ သတိထားပါ။
- Backup: SG main `/root/backups/channel404-prewipe-20261223-0353.tar.gz` (5.4 MB, sha256 စစ်ပြီး)။
- ကျန်ခဲ့တဲ့ package များ: haproxy, openvpn (uninstall က မဖျက်ပါ), nginx (Active အနေနဲ့ ထားခဲ့သည်)။
- သတိထားရန်: rescue kernel ဖျက်ထားလို့ rescue boot မရှိတော့ပါ။ glibc က langpack-en ပဲ ရှိပြီး English locale ပဲ ရပါမည်။ System update (163 package, firmware အပါ) က disk မဆန့်လို့ မလုပ်ထားပါ — update လုပ်ချင်ရင် firmware ကို exclude လုပ်ပြီး လုပ်ရပါမည်။
