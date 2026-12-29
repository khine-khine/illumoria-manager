# Illumoria Manager — v1.0.0

ကိုယ်ပိုင် SSH tunneling server manager — terminal menu (`menu`) နဲ့ SSH account တွေနဲ့ protocol တွေ စီမံတယ်။ License key စနစ် ပါတယ်။ Third-party autoscript installer မသုံးဘူး — apt package, official source build (badvpn, dnstt, psiphon), official 3x-ui release, ကိုယ်ပိုင် Python server (WS proxy, UDP relay) သုံးတယ်။ UDP Custom / ZiVPN / HCR အတွက် **official closed binary ကို install ချိန်မှ download ဆွဲတဲ့ opt-in ရွေးချယ်ခွင့်** လည်း ရှိတယ် (အောက်က Official Binary အပိုင်း ကြည့်ပါ — repo ထဲ binary မပါ၊ mirror မလုပ်)။

## တပ်ဆင်နည်း

VPS အသစ် ဘယ်မှာမဆို (Ubuntu/Debian/AlmaLinux/Rocky/RHEL) တစ်ကြောင်းထဲ install:

```bash
bash <(curl -Ls https://raw.githubusercontent.com/khine-khine/illumoria-manager/main/install.sh)
```

Install ချိန် **license key** တောင်းမယ် (`ILLU-XXXX-XXXX-XXXX-XXXX`)။ Key က server IP နဲ့ lock ဖြစ်ပြီး (key ထုတ်ချိန် IP ကြို lock လုပ်ထားလို့ရတယ်၊ မလုပ်ထားရင် ပထမ activate လုပ်တဲ့ IP နဲ့ lock ဖြစ်မယ်၊ တခြား IP က activate လုပ်ရင် ငြင်းမယ်) — menu header မှာ `License Expiry : YYYY-MM-DD (Verified)` ပြမယ်။ Env နဲ့ ကြိုပေးချင်ရင် `ILLUMORIA_LICENSE_KEY=... bash <(curl ...)`။ License ကုန်/revoke ဖြစ်ရင် menu ပဲ ပိတ်မယ် — SSH account/protocol တွေ ဆက် run နေမယ်၊ customer မပျက်ပါ။ Daily auto-verify + offline ၇ ရက် grace ပါတယ်။

License key ထုတ်ရန် admin bot: **@illumoriaLicenseBot** (Generate/List/Check/Revoke, IP lock ရွေးချယ်ခွင့်ပါ)။

⚠️ ရိုးရိုးသားသား: code public မို့ license စစ်တဲ့အပိုင်း ဖြုတ်ပြီး crack လုပ်လို့ရတယ် (အခြား manager လည်း ဒီအားနည်းချက်ရှိတယ်)။ License က သာမန် user အတွက် အတားအဆီးပဲ ဖြစ်ပြီး လုံးဝကာကွယ်မှု မဟုတ်ပါ။

```bash
# ကိုယ့်စက်မှာ (repo folder ထဲက):
tar --exclude=private --exclude='*.ovpn' --exclude=.git -czf illumoria-manager.tar.gz .
scp illumoria-manager.tar.gz root@YOUR_VPS_IP:/root/
# VPS ပေါ်မှာ:
sudo -i; tar -xzf illumoria-manager.tar.gz -C /root/illumoria-manager --one-top-level 2>/dev/null || (mkdir -p /root/illumoria-manager && tar -xzf illumoria-manager.tar.gz -C /root/illumoria-manager)
cd /root/illumoria-manager && bash install.sh && menu
```

Domain ရှိရင် `bash install.sh --domain your.domain.com`၊ မရှိလည်း ရတယ် (server IP ကို သုံးပြီး၊ နောက်မှ menu [16] CloudFlare setup နဲ့ domain+cert ထည့်လို့ရ)။ အရင် စမ်းကြည့်ချင်ရင် `bash install.sh --dry-run` (OS/package plan ပဲ ပြပြီး ဘာမှ မပြောင်းဘူး)။

OS support: Ubuntu/Debian (apt) + AlmaLinux/Rocky/RHEL (dnf + EPEL) — installer က `/etc/os-release` ကနေ OS ကိုယ်တိုင် ခွဲတယ်၊ disk 500MB အောက်ဆို abort လုပ်တယ်၊ SELinux/firewalld ရှိရင် SSH port တွေ best-effort ဖွင့်ပေးတယ်၊ ပြီးရင် `menu --version` + sshd port listen စစ်ပြီးမှ ✅ SUCCESS ပြတယ် (မတက်ရင် ❌ FAILED)။ Alma8 Python 3.6 အတွက် code က 3.7+ feature (capture_output/text=) မသုံးထားဘူး။ Fresh VPS အသစ်မှာတော့ တကယ် မစမ်းရသေးဘူး — dry-run + OS detection unit test (`tests/`) ပဲ ရှိသေးတယ်။

Installer က `/opt/illumoria-manager` ထဲ တင်ပြီး `/usr/local/bin/menu` symlink လုပ်တယ်။ ထပ်ခါထပ်ခါ run လည်း အဆင်ပြေတယ် (idempotent)။ sshd config ကို backup အရင်ယူပြီး managed group အတွက် drop-in config ထည့်တယ်။ SSH port တွေ: 22 အမြဲ၊ 2222/443 က free ဖြစ်မှ (တခြား service သုံးနေရင် skip လုပ်ပြီး ဘယ် service လဲ ပြတယ်)။

Domain က install ချိန် `--domain` / env `ILLUMORIA_DOMAIN` နဲ့ ပေးနိုင်၊ မပေးရင် server IP သုံးတယ် (hardcode domain မရှိတော့ဘူး), SlowDNS NS က `dns.<domain>` (install ချိန် custom NS ပြောင်းရ)။

## လုပ်ဆောင်ချက်များ (Phase 1)

- **User Management** — account ဆောက် (default 30 ရက် / quota unlimited / connection 1), trial account (1/2/6/12/24 နာရီ, အချိန်ပြည့်ရင် auto-delete), list, delete/lock/unlock/renew — batch ရွေးချယ်မှု `1 3 5` နဲ့ `1-4` range ရတယ်
- **Quota** — user တစ်ယောက်ချင်း traffic (server က ထွက်တဲ့ egress) ကို iptables owner-match counter နဲ့ တိုင်းပြီး GB ပြည့်ရင် auto-lock
- **Connection limit + expiry** — cron checker (Auto Execution) က စစ်ပြီး ပိုနေတဲ့ session ပိတ်၊ သက်တမ်းကုန်ရင် lock (trial ဆို delete)။ ⚠️ **Auto Execution က install အသစ်မှာ default Disabled** မို့ menu [23] ကနေ ON မလုပ်မချင်း ဒီစစ်ဆေးမှု မလည်ပါ
- **SSH banner** — login ဝင်ရင် expiry / quota ကျန် / active session ပြတယ်၊ interactive shell မရဘဲ tunneling ပဲ ရတယ်
- **Backup/Restore** — DB + config ကို `/root/illumoria-backups/*.tar.gz`

## Protocol များ (Phase 2)

Menu → Protocol & Panel Management မှာ တစ်ခုချင်း Install / Uninstall / Info ရတယ်။ အကုန် systemd service, uninstall လုပ်ရင် service+config ဖြုတ်တယ် (key/PKI က reinstall အတွက် သိမ်းထားတယ်)။

| Protocol | Port | မှတ်ချက် |
|---|---|---|
| BadVPN UDP Gateway | 7300/tcp | source build (ambrop72/badvpn), SSH ထဲက UDP gateway အနေနဲ့ 127.0.0.1:7300 |
| UDP Custom | 36712/udp | engine ၂ မျိုး ရွေးရ: **Illumoria equivalent** (ကိုယ်ပိုင် ILLU-UDP1, ePro app မကိုက်ဘူး) သို့မဟုတ် **Official ePro binary** (opt-in warning + pinned SHA256, PAM SSH auth, DNAT 1-65535 busy port ချန်) |
| SSL Tunnel | 444/tcp | stunnel TLS → SSH 22, Let's Encrypt cert (auto-renew) |
| DNSTT SlowDNS | 53/udp | source build (bamsoftware/dnstt), NS `dns.bgtest.illumoria.my.id`, pubkey menu Info မှာ ပြတယ် |
| Websockets Proxy | custom port(s) + 8443/tcp (WSS) | illumoria-proxy-v1: `x-illumoria-port` header နဲ့ local target ရွေးရ (default SSH 22, OpenVPN TCP အတွက် header ထည့်), allowlist target ပဲ, TCP_NODELAY/64KiB/5s dial, listen port အများကြီး ရွေးရ။ legacy version လည်း ရွေးရ |
| Nginx Proxy | 80/tcp + 443/tcp (default; custom port ရွေးရ) | WebSocket upgrade reverse proxy + dynamic `/<port>/` forward — **any-port forward**: localhost port အားလုံးကို forward ပေးတယ် (အခြား manager ပုံစံအတိုင်း) + gRPC support။ ⚠️ **လုံခြုံမှု သတိပေးချက်**: any-port forward ဆိုတာ server ပေါ်က local service အားလုံး (panel/database စသည်) ကို အပြင်ကနေ `/<port>/` path နဲ့ လှမ်းထိနိုင်တယ် — မလိုရင် Nginx Proxy မတင်ပါနဲ့၊ တင်ထားရင် local service တွေကို password/firewall နဲ့ ကာထားပါ |
| OpenVPN | 1194/udp (default) + 7505/tcp (ရွေးချယ်ခွင့်) | PAM username/password auth (managed account ပဲ), client file `/etc/illumoria-manager/openvpn/client.ovpn` (UDP အရင်၊ TCP ပါရင် fallback), NAT အပါ။ Install ချိန် **UDP only (default)** / TCP only / Both ရွေးရ — default က UDP ပဲ ဖြစ်ပြီး TCP က payload proxy တွေအတွက် လိုမှ ထည့်ရတယ် |
| OpenVPN Payload Proxy | 2053/tcp (default; custom port ရွေးရ) | HTTP payload proxy → OpenVPN TCP ဆီ forward တယ်။ Payload ဥပမာ: `GET / HTTP/1.1[crlf]Host: <host>[crlf]Upgrade: websocket[crlf]x-illumoria-port: 7505[crlf][crlf]` (target က OpenVPN TCP port အမှန်)။ TCP-only ဖြစ်လို့ OpenVPN TCP ဖွင့်ထားမှ ရတယ် — ပုံမှန် OpenVPN default ကတော့ UDP ပဲ |
| X-UI Panel | random port | official alireza0/x-ui release tarball (install script မသုံး), credential `/etc/illumoria-manager/x-ui-panel.env` (root only) |
| 3X-UI Panel | random port | official MHSanaei/3x-ui release tarball (install script မသုံး), credential `/etc/illumoria-manager/x-ui.env` (root only)။ X-UI နဲ့ 3X-UI က `/usr/local/x-ui` + `x-ui.service` မျှသုံးလို့ တစ်ခုပဲ တင်လို့ရတယ် — တစ်ခုရှိရင် နောက်တစ်ခု install ကို အရင် uninstall လုပ်ခိုင်းပြီး ငြင်းတယ် |
| ZiVPN | 5667/udp | engine ၂ မျိုး: **Illumoria equivalent** (ILLU-ZI1, official app မကိုက်ဘူး) သို့မဟုတ် **Official ZiVPN binary** (opt-in, per-user random password sync, obfs `zivpn`, DNAT 6000-19999) |
| HCR | 8080/tcp (default; custom port ရွေးရ) | engine ၂ မျိုး: **Illumoria equivalent** (plain SSH tunnel, **TLS off default**, TLS on ရွေးမှ SSH+SSL; official client မကိုက်ဘူး) သို့မဟုတ် **Official HCR binary** (opt-in, transport auto TLS+plain, self-signed cert, connection cap ပါ)။ 8080 ကို တခြား service သုံးနေရင် custom port ရွေးပါ |
| DT Proxy-equivalent | 8080/tcp | HTTP payload (101) / CONNECT / plain SSH → SSH — official DTunnel app DTunnel-protocol mode မကိုက်ဘူး၊ SSH+payload mode ရတယ်။ **DTunnel official binary မထည့်ထားဘူး** (ကိုယ့် DTunnel token လို + official download source အတည်မပြုနိုင်)။ Main menu [13] |
| Psiphon | OSSH 8443/tcp, SSH 2222/tcp, QUIC-OSSH 8444/udp, TLS-OSSH 8445/tcp (default; 0=disable) | official open-source psiphond source build, location ရွေးရ, server entry `/etc/illumoria-manager/psiphon/server-entry.dat` |

### Phone app နဲ့ ချိတ်နည်း (ဥပမာ HTTP Injector)

- **SSH Direct**: host `bgtest.illumoria.my.id`, port 443 (သို့ 22/2222), username/password
- **SSH + SSL**: SSL tunnel mode, host အတူ, port 444, SNI `bgtest.illumoria.my.id`
- **SSH + WebSocket**: WS mode, host အတူ, port 80 (WSS ဆို 8443), payload `GET / HTTP/1.1[crlf]Host: bgtest.illumoria.my.id[crlf]Upgrade: websocket[crlf][crlf]`
- **SlowDNS**: DNSTT mode, NS `dns.bgtest.illumoria.my.id`, pubkey menu Info မှာယူ, SSH host/port 22
- **BadVPN**: SSH ချိတ်ပြီး UDP gateway `127.0.0.1:7300`
- **OpenVPN**: `client.ovpn` import, username/password ထည့် — default transport က **UDP 1194** (TCP 7505 က ရွေးချယ်ခွင့်/fallback)
- **OpenVPN Payload Proxy**: host `bgtest.illumoria.my.id`, port **2053** (default; custom ပြောင်းထားရင် အဲ့ port), payload `GET / HTTP/1.1[crlf]Host: bgtest.illumoria.my.id[crlf]Upgrade: websocket[crlf]x-illumoria-port: 7505[crlf][crlf]` — target က OpenVPN TCP 7505 (TCP-only; UDP default နဲ့ မရောပါနဲ့)
- **HCR-equivalent**: plain SSH tunnel mode, port **8080** (default), **TLS off (default)** မို့ SNI မထည့်ပါနဲ့၊ app မှာ SSL/SNI မဖွင့်ပါနဲ့။ TLS on ရွေးထားတဲ့ install ဆိုမှ SSH+SSL mode + SNI `bgtest.illumoria.my.id`
- **HCR official**: host + port (8080 default), SNI domain, self-signed cert မို့ app မှာ accept/allow insecure လုပ်ရမယ်၊ SSH username/password
- **UDP Custom official**: HTTP Custom UDP Custom mode — host, port range **1-65535**, username/password = SSH account (`host:1-65535@user:pass` ပုံစံ client config မှာ ပြတယ်)
- **ZiVPN official**: ZiVPN app — host, port **5667** (သို့ DNAT range 6000-19999), password = client config ထဲက per-user random password (username မလို), obfs `zivpn`
- **Nginx dynamic forward**: port **80** (plain) / **443** (TLS) default, path `/22/` ဆိုရင် sshd, `/444/` ဆိုရင် SSL tunnel, `/80/` ဆိုရင် WS proxy ဆီ forward — payload ဥပမာ `GET /22/ HTTP/1.1[crlf]Host: bgtest.illumoria.my.id[crlf]Upgrade: websocket[crlf][crlf]`။ **Any-port forward** ဖြစ်လို့ `/<port>/` နဲ့ localhost port အားလုံးကို forward ပေးတယ် (allowlist မရှိတော့ဘူး)။ ⚠️ **လုံခြုံမှု သတိပေးချက်**: ဒါက server ပေါ်က local service အားလုံး (panel/database စသည်) ကို အပြင်က လှမ်းထိနိုင်အောင် ဖွင့်ပေးတာမို့ မလိုရင် Nginx Proxy မတင်ပါနဲ့၊ တင်ထားရင် local service တွေကို password/firewall နဲ့ ကာထားပါ။ gRPC transport (content-type `application/grpc`) ဆိုရင် `grpc_pass` နဲ့ forward တယ် (nginx build မှာ http_v2 module ပါမှသာ၊ မပါရင် အလိုအလျောက် ချန်ထားတယ်)
- **UDP relay / ZiVPN-equivalent**: ကိုယ်ပိုင် client လိုတယ် — handshake `ILLU-UDP1 user pass` (36712) / `ILLU-ZI1 user pass` (5667) ပို့ပြီး SSH stream ဆက်ပို့


## System Tools (Phase 3)

Menu → System Tools မှာ:

- **Traffic Monitor** — vnstat (eth0) today/month/total RX/TX + user usage top list; **Live Bandwidth** က /proc/net/dev ကနေ စက္ကန့်အလိုက် RX/TX KB/s ပြတယ်
- **Online Users / Kick** — ချိတ်နေတဲ့ managed user တွေ (SSH session + OpenVPN) စာရင်းနဲ့ kick လုပ်လို့ရတယ်။ Header Online Sessions ကလည်း tunnel session တွေပါ မှန်မှန်ကန်ကန် ရေတွက်တယ်
- **Anti-Torrent** — on/off toggle။ Torrent port တွေ (6881-6889, 6969, 1337, 2710, 51413, 8999) နဲ့ payload string (BitTorrent protocol စသည်) ကို iptables DROP လုပ်တယ်၊ reboot နောက်လည်း config အရ ပြန်တက်တယ်။ SSH/VPN port တွေ မထိဘူး
- **Speedtest** — Cloudflare speed endpoint နဲ့ ping/download/upload တိုင်းတယ် (package အပို မလိုဘူး)
- **System Info** — OS/hostname/uptime/load/RAM/swap/disk/CPU/domain/theme
- **Service Status / Restart a Service** — illumoria service အကုန် + ssh/cron/nginx/x-ui/vnstat အခြေအနေ၊ confirm ရိုက်မှ restart လုပ်တယ်
- **Logs** — manager log / ssh journal tail
- **Auto Reboot** — နေ့တိုင်း အချိန်သတ်မှတ် reboot (cron)၊ on/off
- **Menu Theme** — purple / ocean / sunset / forest / mono (5 မျိုး)၊ config မှာ သိမ်းထားတယ်
- **Domain** — config မှာ domain ပြောင်းတယ် (DNS ညွှန်ပြီးမှ၊ cert အသစ် `menu proto-install letsencrypt` နဲ့ ပြန်ထုတ်ရမယ်)

Menu → Backup & Restore မှာ **Auto Backup** ပါတယ် — နေ့တိုင်း အချိန်သတ်မှတ် backup + နောက်ဆုံး N ခုပဲ သိမ်းပြီး အဟောင်း auto ဖျက်တယ် (retention)။

Setting တွေ `/etc/illumoria-manager/config.json` (root only) မှာ သိမ်းတယ်။

## CLI (စမ်းသပ်ရန်)

```bash
menu add-user USER PASS [DAYS] [QUOTA_GB] [CONN]
menu add-trial USER PASS HOURS
menu list-users
menu del-user USER
menu lock-user USER
menu unlock-user USER
menu renew-user USER DAYS
menu proto-status
menu proto-install NAME [MODE]  # badvpn udp-custom ssl-tunnel dnstt ws-proxy nginx zivpn hcr psiphon openvpn ovpn-payload x-ui 3x-ui dt-proxy letsencrypt
                                # MODE: ws-proxy ws|wss|both, openvpn udp|tcp|both, hcr tls|plain
menu proto-uninstall NAME
menu proto-info NAME
menu --cron-check
menu traffic | traffic-live | speedtest | online | sysinfo | services
menu kick USER
menu anti-torrent on|off|status
menu auto-backup on|off|status [HH:MM] [KEEP] | auto-backup-run
menu auto-reboot on|off|status [HH:MM]
menu theme list | theme set NAME
menu logs [manager|ssh]
menu domain [set DOMAIN]
menu restart-service NAME
```

## မှတ်ချက် / ကန့်သတ်ချက်

- Quota က egress (download) traffic ပဲ တိုင်းတယ် — iptables owner match က OUTPUT chain မှာပဲ အလုပ်လုပ်လို့
- DB က `/etc/illumoria-manager/manager.db` (root only, 600)
- **UDP Custom / ZiVPN / HCR**: closed-source binary တွေ၊ protocol spec မထုတ်ထားလို့ exact client compatibility က သူတို့ binary မသုံးဘဲ လုပ်မရဘူး။ ဒါကြောင့် engine ၂ မျိုး ပေးထားတယ် — ကိုယ်ပိုင် equivalent (ILLU-UDP1 / ILLU-ZI1 / plain-TLS tunnel, official app မကိုက်ဘူး) နဲ့ official binary download-at-install (အောက်ကြည့်)
- **Psiphon**: official open-source psiphond အစစ်၊ protocol ၄ မျိုး (OSSH/SSH/QUIC-OSSH/TLS-OSSH) + server location (နိုင်ငံ ၁၆ ခု / custom code / none) ရွေးရ။ Install ချိန် port ပြည့်နေရင် ဘယ် service သုံးနေလဲ ပြပြီး ပြန်တောင်းတယ် (service မသတ်ဘူး)။ Reinstall ဆို config/entry အဟောင်း backup အရင်ယူပြီး verify မအောင်ရင် rollback ပြန်လုပ်တယ်။ Binary က glibc မကိုက်ရင် (AlmaLinux မှာ prebuilt binary ပြဿနာ) static source build ပြန်ဆောက်တယ်၊ မရရင် FAILED အမှန်ပြတယ်။ Client က server-entry.dat ကို TargetServerEntry ထဲ ထည့်ရတယ် — သာမန် Psiphon app က ကိုယ်ပိုင် server entry လက်မခံဘူး

### ⚠️ Official Binary (UDP Custom / ZiVPN / HCR) — အရေးကြီး disclosure

Install လုပ်ချိန် engine ရွေးရတယ်: **[1] Illumoria equivalent** (default, ကိုယ်ပိုင် implementation) သို့မဟုတ် **[2] Official binary**။ Official ရွေးရင် warning အပြည့်ပြပြီး **explicit opt-in confirm** တောင်းတယ် — confirm မလုပ်ရင် ဘာမှ download မဆွဲဘူး။

- **Closed third-party binary, license မရှိ**: ePro UDP Custom, ZiVPN (attribution: contact@zivpn.com), HCR binary တွေက closed-source ဖြစ်ပြီး license ထုတ်ပြထားတာ မရှိဘူး။ သုံးပိုင်ခွင့် တာဝန်က operator ကိုယ်တိုင်ပဲ ဖြစ်တယ်။
- **Repo ထဲ မပါ၊ mirror မလုပ်**: binary ကို ဒီ repo/backup ထဲ မထည့်ဘူး။ Install ချိန်မှာပဲ pinned upstream URL ကနေ တိုက်ရိုက် download ဆွဲပြီး **pinned SHA256** နဲ့ စစ်တယ် — hash မကိုက်ရင် download ဖျက်ပြီး FAILED ပြတယ် (fail-closed)။ **linux/amd64 only** (arm မှာ official မရ၊ equivalent သုံးပါ)။
- **UDP Custom official**: root နဲ့ run ရင် binary က UDP 1:65535 blanket DNAT ထည့်ပြီး ပြန်မဖျက်ဘူး။ ဒါကြောင့် manager က **unprivileged dedicated user + shadow group** (PAM SSH auth အတွက်) နဲ့ run ပြီး DNAT ကို manager ကပဲ busy/fixed UDP port (53/443/1194/5667/7300/36712 + listen လုပ်နေတဲ့ port) တွေ ချန်ပြီး ထည့်/ဖျက်ပေးတယ် (systemd hook နဲ့ persist, uninstall မှာ သန့်ရှင်း)။
- **ZiVPN official**: auth က username မပါတဲ့ password list ပဲ ဖြစ်လို့ manager user တစ်ယောက်ချင်းစီကို random password သီးသန့် ထုတ်ပြီး sync လုပ်တယ် (root-only meta မှာ expiry/quota snapshot ပါ)။ Locked/expired/quota ပြည့် user ကို checker က list ကနေ ဖြုတ်ပြီး service restart လုပ်တယ်။ DNAT 6000-19999 (busy port ချန်, persist + cleanup)။ Upstream checksum မထုတ်လို့ pinned hash က first-download TOFU ဖြစ်တယ်။
- **HCR official**: ⚠️ provenance သတိ — user ပေးတဲ့ third-party installer repo (Wyr-Hub/HTTP-Tweak-Server-Installer v0.2.15) က လာတာဖြစ်ပြီး မူရင်း HCR developer official release လို့ အတည်ပြုထားတာ မရှိဘူး။ Binary ထဲ auth မပါ (နောက်က SSH auth ပဲ), transport auto (TLS+plain), self-signed cert, finite cap (connections 512 / sessions 64 / per-IP 8)။
- **DTunnel official မထည့်ထားဘူး**: commercial service ဖြစ်လို့ ကိုယ့် DTunnel token လိုတယ်၊ official download source လည်း အတည်မပြုနိုင်ဘူး (newer official repo 404)။ DT Proxy-equivalent ပဲ ရှိတယ်။ အရင် installer က ချန်ခဲ့တဲ့ `/etc/hosts` pin / `falconfire.crt` တွေ့ရင် manager က သတိပေးတယ် (ကိုယ်တိုင် မဖျက်ဘူး)။
- **Uninstall / engine switch**: binary + config + DNAT rule + dedicated user အကုန် ဖြုတ်တယ်။ Equivalent ကို ပြန်ပြောင်းရင်လည်း official artifact တွေ သန့်ရှင်းပေးတယ်။
- CLI: `menu proto-install udp-custom engine=official official_confirm=1 dnat=1` (zivpn/hcr လည်း အတူတူ; hcr က `port=` ပါ ထည့်ရ) — `official_confirm=1` မပါရင် warning ပြပြီး ရပ်တယ်။

### Psiphon Region label နဲ့ Exit IP (အရေးကြီး)

Psiphon open-source code စစ်ဆေးချက်အရ **Region ဆိုတာ app မှာ ပြတဲ့ label/filter ပဲ ဖြစ်ပါတယ်**။ Client က region ကိုက်တဲ့ server entry ကို ရွေးတာပဲ ရှိပြီး၊ traffic က အဲ့ server ရဲ့ IP ကနေပဲ ထွက်ပါတယ်။

- Amsterdam (Netherlands) server မှာ location **US** ရွေးထားရင် app မှာ US လို့ ပြပေမယ့် IP စစ်ရင် **Netherlands** ပဲ ထွက်ပါမယ်။ တခြားနိုင်ငံ ရွေးလိုက်ရုံနဲ့ exit နိုင်ငံ မပြောင်းပါဘူး။
- Install ချိန် manager က server ရဲ့ တကယ့်နိုင်ငံကို IP geolocation နဲ့ auto-detect လုပ်ပြီး default ထားပေးပါတယ်။ မကိုက်တဲ့ label ရွေးရင် warning + confirm တောင်းပါတယ်။
- Client config နဲ့ protocol info မှာ **Region label / Exit IP / Exit country** သုံးခုလုံး ပြထားလို့ မကိုက်ရင် မြင်ရပါတယ်။
- **Multi-region လိုချင်ရင် နိုင်ငံအလိုက် VPS လိုပါတယ်** — US IP လိုချင် US VPS မှာ Psiphon တင်၊ SG IP လိုချင် SG VPS မှာ တင်ပါ။ Server တစ်ခုတည်းက နိုင်ငံအစုံ IP ထုတ်ပေးလို့ မရပါဘူး။
- SSL/WSS/HCR cert က Let's Encrypt အစစ် (`menu proto-install letsencrypt`, HTTP-01, Cloudflare token server ပေါ် မတင်ဘူး), auto-renew + deploy hook ပါတယ် (renew ချိန် WS proxy :80 ခဏ ရပ်တယ်)
- OpenVPN usage ကို manager DB quota ထဲ ပေါင်းတယ် (status log delta), quota ပြည့်ရင် lock + management interface ကနေ disconnect, connection limit လည်း management ကနေ ပိုတာ ပိတ်တယ် (5 မိနစ် cron)

## Phase 4 — User management အဆင့်မြှင့်မှု

- **Bulk Create** — prefix + အရေအတွက်၊ password auto-generate၊ စာရင်း `/root/illumoria-bulk-*.txt` (600) သိမ်း။ CLI: `menu bulk-create PREFIX COUNT [DAYS] [QUOTA_GB] [CONN]`
- **Edit Account** — password / ကျန်ရက် / quota / connection limit ပြောင်း။ CLI: `menu edit-user USER [--password P] [--days N] [--quota GB] [--conn N]`
- **Client Config Generator** — user တစ်ယောက်အတွက် SSH/SSL/WS/WSS/DT/SlowDNS(DoH မှတ်ချက်အပါ)/OpenVPN (UDP default)/OpenVPN Payload Proxy (2053 default, payload ဥပမာအပါ)/Nginx (80/443)/HCR (8080, TLS off default)/Psiphon setting အစုံ စာသား (active ဖြစ်နေတဲ့ protocol ပဲ ပြတယ်)၊ `/root/illumoria-config-USER.txt` သိမ်း။ Password က server မှာ မသိမ်းထားလို့ config ထုတ်ချိန် ထည့်ပေးမှ ပါတယ်။ CLI: `menu client-config USER [PASSWORD]`
- **Trial options** — 1h/3h/6h/12h/1d/3d/custom (1-720 နာရီ)
- **Banner Options** — classic/minimal/boxed style + custom text line၊ config မှာ သိမ်း၊ login banner မှာ ပြတယ်။ CLI: `menu banner set STYLE [TEXT]`
- **DT Proxy-equivalent** — 8080/tcp payload proxy (အပေါ် table ကြည့်)
- **single-screen main screen (default UI)** — အခြား manager ပုံစံအတိုင်း main screen တစ်ခုထဲ အကုန်မြင်ရ၊ numbering တူ: User Management 1-11 (Create/Delete/Renew/Lock/Unlock/Edit/List/Config/Trial/Bandwidth/Bulk), VPN & Protocols 12-15 (Protocol Manager (Phase B မှာ အခြား manager နံပါတ်/အစဉ်အတိုင်း ပြင်ပြီး — အောက်က Phase B ကြည့်)၊ DT Proxy Manager၊ Traffic Monitor၊ Block Torrent), System Settings 16-23 (CloudFlare Domain၊ Banner၊ Auto-Reboot၊ Backup/Restore၊ Cleanup Expired၊ Update Script၊ Auto Execution checker cron ON/OFF), Danger Zone 99 Uninstall / 0 Exit။ **Main menu မှာ [24] ကို မပြတော့ဘူး (hidden)** — More Tools ကို သုံးချင်ရင် မြင်ရတဲ့ menu ထဲ မပါပေမယ့် `24` လို့ ရိုက်ထည့်ရင် ဝင်လို့ရတယ် (themes/speedtest/online-kick/logs/domain/auto-backup အကုန်ပါတယ်)။ **Auto Execution က install အသစ်မှာ default Disabled** ဖြစ်တယ် — checker cron (expiry/quota/connection-limit စစ်ဆေးမှု) က ကိုယ်တိုင် menu [23] ကနေ ON မလုပ်မချင်း မလည်ဘူး၊ ဒါကြောင့် သက်တမ်းကုန်/quota ပြည့် account တွေကို auto-lock လုပ်စေချင်ရင် install ပြီးပြီးချင်း ON လုပ်ထားပါ။ အရောင် purple/cyan/green၊ column နှစ်ခု (terminal ကျဉ်းရင် တစ်ခု)။ အရင် submenu ပုံစံ လိုချင်ရင် hidden [24] More Tools → UI Mode → submenu၊ CLI: `menu ui-mode submenu`
- **AlmaLinux/dnf support** — installer + protocol installer တွေ apt/dnf နှစ်မျိုးလုံး၊ package name mapping (stunnel4→stunnel, golang-go→golang စသည်)၊ nginx RHEL conf.d layout
- **Cloudflare Domain Auto-Setup** — System Tools → Cloudflare Domain: API token (root-only `/etc/illumoria-manager/cloudflare-token` 600 သိမ်း၊ log မထုတ်) + domain ထည့်ရင် A record (DNS-only) + SlowDNS NS record ဆောက်/ပြင် (idempotent)၊ domain set + Let's Encrypt cert ထုတ်။ CLI: `CF_API_TOKEN=... menu cf-setup DOMAIN [IP] [--dry-run]`

### Phase 4 CLI အသစ်

```bash
menu bulk-create PREFIX COUNT [DAYS] [QUOTA_GB] [CONN]
menu edit-user USER [--password P] [--days N] [--quota GB] [--conn N]
menu client-config USER [PASSWORD]
menu banner [set classic|minimal|boxed [TEXT...]]
menu ui-mode [submenu|single]
CF_API_TOKEN=... menu cf-setup DOMAIN [IP] [--dry-run]
menu proto-install dt-proxy
```

### Phase 4 ကန့်သတ်ချက်

- **DT Proxy**: DTunnel က proprietary protocol (subscription validation အပါ) မို့ official DTunnel app ရဲ့ DTunnel-protocol mode မကိုက်ဘူး။ SSH+payload mode ပဲ ရတယ်။ Official binary မထည့်ထားဘူး — ကိုယ့် DTunnel token လိုပြီး official download source အတည်မပြုနိုင်လို့ပါ
- **Cloudflare setup**: token အစစ်နဲ့ BG ပေါ် မစမ်းထားဘူး (token ကို server ပေါ် မတင်ချင်လို့) — mock API + dry-run + ရှိပြီးသား bgtest record read-only စစ်ထားတယ်
- **Alma/dnf**: code + syntax စစ်ထားတယ်၊ SG small မှာ မစမ်းထားဘူး (အခြား manager run နေ၊ disk ပြည့်နေ)

## Protocol menu နဲ့ install လုံခြုံမှု (v0.7.0)

အခြား manager ကို SG small (AlmaLinux 8) မှာ protocol တစ်ခုချင်း install → စစ် → uninstall စမ်းထားတဲ့ မှတ်တမ်း အပြည့်အစုံ: internal test log။ Clean-room ပဲ — အခြား manager code/binary လုံးဝ မသုံးဘူး၊ ကိုယ်ပိုင် implementation တွေပဲ။ Branding: Developed by: Illumoria 🇲🇲

### Protocol menu

```
--- TUNNELLING PROTOCOLS---
[ 1] 🚀 Install badvpn (UDP 7300)                   [ 2] 🗑️ Uninstall badvpn
[ 3] 🚀 Install udp-custom                          [ 4] 🗑️ Uninstall udp-custom
[ 5] 🔒 Install SSL Tunnel (Port 444)               [ 6] 🗑️ Uninstall SSL Tunnel
[ 7] 📡 Install/View DNSTT (Port 53)                [ 8] 🗑️ Uninstall DNSTT
[ 9] 🦅 Install Websockets Proxy (Select Version)   [10] 🗑️ Uninstall Websockets Proxy
[11] 🌐 Install/Manage Nginx Proxy (80/443)
[16] 🛡️ Install ZiVPN (UDP 5667)                   [17] 🗑️ Uninstall ZiVPN
[22] 🚀 Install HCR Server (Port 8080)              [23] 🗑️ Uninstall HCR Server
[18] 🛡️ Install Psiphon Server                     [19] 🗑️ Uninstall Psiphon Server
[20] 🛡️ Install OpenVPN Server (UDP 1194 default)   [21] 🗑️ Uninstall OpenVPN Server
--- 💻 MANAGEMENT PANELS ---
[12] 💻 Install X-UI Panel                          [13] 🗑️ Uninstall X-UI Panel
[14] 💻 Install 3X-UI Panel                         [15] 🗑️ Uninstall 3X-UI Panel
[ 0] ↩️ Return to Main Menu
```

Port/default တွေကို အခြား manager ပုံစံအတိုင်း ညှိထားတယ်: Nginx **80/443** (any-port forward — အပေါ်က လုံခြုံမှု သတိပေးချက် ကြည့်ပါ), HCR **8080 + TLS off default**, OpenVPN **UDP 1194 default** (TCP 7505 က ရွေးချယ်ခွင့်) + OpenVPN Payload Proxy **2053 default**။ Port ပြည့်နေရင် install ချိန် custom port ရွေးလို့ရတယ်။ DT Proxy က protocol menu ထဲ မပါဘူး — main menu [13] DT Proxy Manager သီးသန့် (အခြား manager ပုံစံအတိုင်း [1] Install / [2] Info / [3] Uninstall / [0] Return)။ Main menu မှာ **[24] More Tools က hidden** (မပြဘူး၊ `24` ရိုက်မှ ဝင်ရ)၊ **Auto Execution က install အသစ်မှာ default Disabled** (menu [23] ကနေ ကိုယ်တိုင် ON ရမယ်)။

### Install လုံခြုံမှု ပြင်ဆင်ချက်များ

- **False SUCCESS မရှိတော့ဘူး** — အခြား manager က Websockets (glibc crash-loop), X-UI (disk ပြည့်), Nginx (port တစ်ဝက်ပဲ listen) တွေမှာ service မတက်ဘဲ ✅ SUCCESS ပြခဲ့တယ်။ Illumoria မှာ install ပြီးတိုင်း service active + port listening ကို စစ်ပြီးမှသာ SUCCESS ပြတယ်၊ မတက်ရင် ❌ FAILED + အကြောင်းရင်း + journal log tail ပြတယ်။
- **Disk-space pre-check** — အခြား manager X-UI installer က official script run လို့ system update 955M ဆွဲပြီး disk 191M free ကို 0 ဖြစ်သွားခဲ့တယ်။ Illumoria မှာ install မစခင် disk free ပြပြီး panel ဆို 300MB အောက်, protocol ဆို 100MB အောက် ဆိုရင် ဘာမှ မပြောင်းဘဲ abort လုပ်တယ်။ Panel တွေကို official release tarball ပဲ ဆွဲတယ် — upstream install script / system update လုံးဝ မrun ဘူး။
- **Uninstall သန့်ရှင်းမှု** — အခြား manager udp-custom/ZiVPN uninstaller တွေက iptables DNAT rule တွေ ချန်ခဲ့တယ်။ Illumoria uninstall က ကိုယ်ဖန်တီးထားတဲ့ iptables rule (OpenVPN NAT/FORWARD) ကို ဖျက်ပြီး၊ port ပိတ်သွားတာ စစ်ပြီး၊ NAT leftover ရှိမရှိ report ပြတယ် (ကိုယ်မဖန်တီးတဲ့ rule ကိုတော့ မထိဘဲ သတိပေးရုံပဲ)။
- **X-UI vs 3X-UI သီးသန့်** — menu [12]/[14] ခွဲထားပြီး status သီးသန့် ပြတယ် (Active / Inactive / Not Installed)။ နှစ်ခုလုံး `/usr/local/x-ui` + `x-ui.service` မျှသုံးလို့ တစ်ခုရှိနေရင် နောက်တစ်ခုကို ဘာမှ မပြောင်းဘဲ ငြင်းတယ်။ ရှိပြီးသား panel က 3X-UI အဖြစ် မှတ်တယ် (`/etc/illumoria-manager/panel.json`)။
- **Mode ရွေးချယ်မှုတွေ** — Websockets install မှာ WS 80 / WSS 8443 / Both ရွေးရ (အခြား manager version select ပုံစံ၊ ကိုယ်ပိုင် implementation), OpenVPN မှာ UDP / TCP / Both (**default UDP only**), HCR မှာ TLS on/off (**default off**, port 8080), DNSTT Install/View က NS domain + pubkey + DoH resolver မှတ်ချက် ပြတယ်။
- **Nginx any-port forward** — အခြား manager ပုံစံအတိုင်း `/<port>/` နဲ့ localhost port အားလုံးကို forward ပေးတယ် (allowlist မရှိတော့ဘူး), default listen က 80/443။ ⚠️ **လုံခြုံမှု သတိပေးချက်**: local service အားလုံး အပြင်က လှမ်းထိနိုင်လို့ မလိုရင် မတင်ပါနဲ့၊ တင်ထားရင် local service တွေကို password/firewall နဲ့ ကာထားပါ။

### Phase B ကန့်သတ်ချက်

- **X-UI panel ကို BG ပေါ် live install မစမ်းထားဘူး** — BG မှာ 3X-UI Active ရှိနေလို့ conflict guard က ငြင်းတာကိုပဲ စမ်းထားတယ် (code path + status detection ကို local mock test နဲ့ စစ်ထားတယ်)။ X-UI တကယ် တင်ချင်ရင် 3X-UI ကို အရင် uninstall လုပ်ရမယ်။
- Mode marker တွေ: `/etc/illumoria-manager/ws-proxy/mode`, `openvpn/mode`, `hcr/mode` — install အသစ် default က WS both, OpenVPN UDP only, HCR TLS off (port 8080) ဖြစ်တယ်။

## Feature ဖြည့်စွက်မှု (v0.8.0)

အသေးစိတ် table (menu တစ်ခုချင်း ရှိ/မရှိ/ကွာခြားချက်): internal audit — စစ်ဆေးချက် 58 ခု၊ gap အရင် 32 ခု → အပြီး 10 ခု (ကျန်တာက impossible/တမင်ကွာ/partial ပဲ)။

ဖြည့်လိုက်တာတွေ:
- **Port ရွေးချယ်ခွင့်** — SSL Tunnel, WS/WSS, Nginx, HCR, OpenVPN UDP/TCP, Psiphon OSSH/SSH/QUIC/TLS (blank=default 8443/2222/8444/8445, 0=disable, q=cancel; Active ဖြစ်နေရင် Install ပြန်နှိပ်ပြီး reconfigure လုပ်ရ၊ config/entry backup + rollback ပါ၊ Nginx က Manage→Reinstall နဲ့ ပြောင်းရ)
- **DNSTT** — backend ရွေးရ (SSH 22 / V2Ray စတဲ့ localhost port) + custom NS domain
- **Nginx Manage submenu** — Stop/Start, Restart, Reinstall+port, Request/Renew SSL (LE), Uninstall (အခြား manager submenu အတိုင်း)
- **DT Proxy Management submenu** — Info/Start/Stop/Restart
- **UDP Custom / ZiVPN** — shared password (hash ပဲ သိမ်း၊ handshake user `zi`) + optional DNAT (opt-in, default No, uninstall မှာ rule သန့်ရှင်း)
- **Panel version ရွေးရ** — X-UI/3X-UI latest/specific tag + arm64 asset support
- **Banner** — multiline paste + preview; **Traffic** — since-boot + vnstat daily/monthly log; **Client config** — Nginx/HCR/UDP/ZiVPN line အစုံ
- **Update Script [22]** — git မလိုဘူး: GitHub main tarball download → extract → install.sh update mode (DB/users/protocols/license/domain မပျက်); download fail ရင် version အဟောင်း မထိဘူး; CLI: `menu update [--yes]`; **Uninstall** — DB/config purge ရွေးခွင့်; **Checker cron** — 5-min → 1-min; **UDP usage** — quota ထဲ နှစ်ဖက်လုံး merge
- **Portable installer** — OS detection (Ubuntu/Debian/Alma/Rocky/RHEL), domain optional, disk pre-check, `--dry-run`, honest SUCCESS verify, SELinux/firewalld best-effort
- **Tests** — `python3 -m unittest discover -s tests` (14 tests: OS detection, dry-run, menu cancel-safety, markers, DNAT ranges, nginx config, shared password hash, banner)

လုပ်မရတာတွေ (impossible): DTunnel official app exact compat (closed protocol + token လို + source အတည်မပြု), UDP Custom/ZiVPN/HCR က equivalent နဲ့ မရ — official binary opt-in နဲ့မှ ရတယ်, falconproxy version အတိအကျ, သူများ domain အောက် CloudFlare free subdomain, SSH upload per-user quota အတိအကျ — အသေးစိတ် internal audit မှာ။

## Phase A (OpenVPN hardening + license grace + system-user backup)

- **OpenVPN**: tls-crypt static key (control channel encrypted), `data-ciphers AES-256-GCM:AES-128-GCM`, `auth SHA256`, `dh none` + `ecdh-curve prime256v1`. Client file တစ်ခုတည်း `/etc/illumoria-manager/openvpn/client.ovpn` — UDP + TCP `<connection>` block နှစ်ခု (UDP အရင်၊ TCP fallback)၊ CA + tls-crypt key embedded မို့ file က secret ဖြစ်တယ် (600၊ သူများကို မမျှပါနဲ့)။ Legacy `client-udp.ovpn` / `client-tcp.ovpn` လည်း ထုတ်ပေးတယ်။ ⚠️ tls-crypt ပြောင်းပြီးရင် client file အဟောင်းတွေ အလုပ်မလုပ်တော့ဘူး — `client.ovpn` အသစ် ပြန်ပေးရမယ်။
- **License header**: `License Expiry : YYYY-MM-DD (Verified, N days left)` — ကျန်ရက် ပြတယ်။
- **Expiry + 7 ရက် read-only grace**: license ကုန်ပြီး ၇ ရက်အတွင်း menu ဖွင့်လို့ရတယ်၊ view/list/config/status ပဲ ရတယ်၊ create/delete/renew/install/restore စတဲ့ mutation အကုန် ပိတ်တယ် (CLI လည်း အတူတူ)။ Client တွေ ဆက် run နေတယ်။ Main menu မှာ `L` နှိပ်ပြီး key အသစ် activate လုပ်လို့ရတယ်။ ၇ ရက် ကျော်ရင် activation only (view လည်း ပိတ်)၊ `--cron-check` / auto-backup ကတော့ အမြဲ run တယ်။
- **Backup/Restore system users**: backup archive (600) ထဲမှာ DB/config အပြင် `illumoria-users` group နဲ့ member တွေရဲ့ passwd/shadow/group/gshadow entry တွေ (`system-users/`) ပါတယ်။ Restore က merge ပုံစံ — system account (uid < 1000) ကို ဘယ်တော့မှ မထိဘူး၊ user အသစ်ဆို uid/gid clash ရှိရင် free id ပြန်ပေးတယ်၊ ရှိပြီးသား user ဆို password hash/expiry ပဲ refresh လုပ်တယ်။ Server အသစ်မှာ restore လုပ်ရင် account တွေ password အဟောင်းနဲ့ ပြန်ရတယ်။


## WebSockets Proxy v1 (illumoria-proxy-v1)

Protocol Manager → [9] Install Websockets Proxy မှာ version ရွေးပါ:
**illumoria-proxy-v1** (အသစ်) သို့မဟုတ် legacy။ v1 မှာ listen port ကို
ကိုယ်ကြိုက် ရွေးနိုင်တယ် (ဥပမာ `80` သို့မဟုတ် `80,8080` — port ပြည့်နေရင်
ဘယ် service သုံးနေလဲ ပြပြီး ရပ်တယ်)။

- Header `x-illumoria-port: <port>` က connection တစ်ခုချင်းအတွက် local
  target port ကို ရွေးပေးတယ်။ Header မပါရင် SSH (22)။
  `x-channel404-port` header ကိုလည်း payload compatibility အတွက် လက်ခံတယ်။
- Target က allowlist ပဲ ရတယ် (default 22/2222/444/1194/7505/8080 +
  configured SSL/OpenVPN-TCP port) — localhost port အကုန် ဖွင့်ပေးတဲ့
  open relay မဟုတ်ဘူး။ Allowlist ပြောင်းချင် `config.json` မှာ
  `ws_target_ports` ထည့်ပြီး reinstall လုပ်ပါ။
- TCP_NODELAY, 64 KiB buffer, 5s dial timeout။

Payload (SSH):
```
GET / HTTP/1.1[crlf]Host: <host>[crlf]Upgrade: websocket[crlf][crlf]
```
Payload (OpenVPN TCP — ကိုယ့် OpenVPN TCP port အမှန် ထည့်ပါ၊ default 7505):
```
GET / HTTP/1.1[crlf]Host: <host>[crlf]Upgrade: websocket[crlf]x-illumoria-port: 7505[crlf][crlf]
```
