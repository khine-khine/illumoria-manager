# Channel404 v1.0.10 vs Illumoria Manager — Feature Gap Audit (မြန်မာ)

နေ့စွဲ: 2026-12-23 | Illumoria v0.7.0-404v1010 (audit စချိန်) → v0.8.0-gap-audit (ဖြည့်ပြီး)
အခြေခံ: `404-v1010-test-log.md` (SG small မှာ 404 v1.0.10 menu/protocol တစ်ခုချင်း စမ်းထားတဲ့ မှတ်တမ်း) + `AUDIT-COMPARISON.md` (v1.0.5 audit) + Illumoria code တိုက်ရိုက်စစ်။
Clean-room: 404 code/binary/license လုံးဝ မသုံး၊ ကိုယ်ပိုင် implementation ပဲ။

အမှတ်အသား: ✅ ရှိ/တူ သို့မဟုတ် သာ | ⚠️ တစ်ဝက်ရှိ/ကွာခြားချက် | ❌ မရှိ
"အရင်" = v0.7.0 အခြေအနေ၊ "အပြီး" = ဒီ audit မှာ ဖြည့်ပြီးနောက် အခြေအနေ။

## ၁။ Main Menu 1–24 + 99 (User Management 1–11)

| # | 404 Feature | အရင် | အပြီး | ကွာခြားချက် / မှတ်ချက် |
|---|---|---|---|---|
| 1 | [1] Create New User | ✅ | ✅ | days/quota/conn limit ပါ၊ batch မဟုတ် တစ်ယောက်ချင်း |
| 2 | [2] Delete User | ✅ | ✅ | batch `1 3 5`, `1-4` ရလို့ သာ |
| 3 | [3] Renew User Account | ✅ | ✅ | batch renew ရ |
| 4 | [4] Lock User Account | ✅ | ✅ | batch ရ၊ session kill ပါ |
| 5 | [5] Unlock User Account | ✅ | ✅ | batch ရ |
| 6 | [6] Edit User Details | ✅ | ✅ | password/ကျန်ရက်/quota/conn |
| 7 | [7] List Managed Users | ✅ | ✅ | expiry/quota/used/conn/status table |
| 8 | [8] Generate Client Config | ⚠️ | ✅ | အရင် Nginx/HCR/UDP/ZiVPN line မပါ → ဖြည့်ပြီး၊ file သိမ်း (600) |
| 9 | [9] Create Trial Account | ✅ | ✅ | 1h/3h/6h/12h/1d/3d/custom (404 ထက် စုံ) |
| 10 | [10] View User Bandwidth | ✅ | ✅ | used/quota/%/expiry |
| 11 | [11] Bulk Create Users | ✅ | ✅ | prefix+count၊ password auto၊ စာရင်း file သိမ်း |

## ၂။ Main Menu 12–15 (VPN & Protocols)

| # | 404 Feature | အရင် | အပြီး | ကွာခြားချက် / မှတ်ချက် |
|---|---|---|---|---|
| 12 | [12] Protocol Manager | ✅ | ✅ | နံပါတ်/အစဉ် 404 v1.0.10 အတိုင်း |
| 13 | [13] DT Proxy Manager | ⚠️ | ✅ | အရင် [2] Info ပဲ → Management submenu (Info/Start/Stop/Restart) ဖြည့်ပြီး |
| 14 | [14] Traffic Monitor (Lite) | ⚠️ | ✅ | အရင် today/month/total+top users → since-boot + vnstat day/month log ဖြည့်ပြီး |
| 15 | [15] Block Torrent (Anti-P2P) | ✅ | ✅ | port+string match၊ reboot persistence၊ 404 ထက် စုံ |

## ၃။ Main Menu 16–24 + 99 (System Settings / Danger Zone)

| # | 404 Feature | အရင် | အပြီး | ကွာခြားချက် / မှတ်ချက် |
|---|---|---|---|---|
| 16 | [16] CloudFlare Free Domain | ⚠️ | ⚠️ | ကိုယ့် CF token+domain နဲ့ A+NS+LE cert ရတယ် (token သိမ်းထားရင် ပြန်သုံးရ)၊ ဒါပေမယ့် 404 လို သူများ domain အောက် free subdomain ထုတ်ပေးတာက သူတို့ API/token လိုလို့ လုပ်မရ (အောက်က impossible ကြည့်) |
| 17 | [17] SSH Banner Config | ⚠️ | ✅ | အရင် style+တစ်ကြောင်း → multiline paste + preview ဖြည့်ပြီး |
| 18 | [18] Auto-Reboot Task | ✅ | ✅ | 404 midnight fixed၊ ကိုယ်တွေက အချိန် ရွေးရ |
| 19 | [19] Backup User Data | ✅ | ✅ | tar.gz + auto daily/keep-N (404 မှာ auto မပါ) |
| 20 | [20] Restore User Data | ✅ | ✅ | စာရင်းက ရွေး၊ RESTORE confirm |
| 21 | [21] Cleanup Expired Users | ✅ | ✅ | စာရင်းပြ၊ DELETE confirm |
| 22 | [22] Update Script | ⚠️ | ✅ | အရင် git pull တိုက်ရိုက် → update ရှိမရှိ အရင်စစ်ပြီး confirm မှ pull |
| 23 | [23] Auto Execution | ✅ | ✅ | 404 default Disabled၊ ကိုယ်တွေက checker cron default ON (expiry/quota/conn အတွက် လိုအပ်)၊ 1-min interval ဖြည့်ပြီး |
| 24 | [24] More Tools (ကိုယ်တွေအပို) | ✅ | ✅ | themes/speedtest/online-kick/logs/services/domain/auto-backup — 404 မှာ မရှိ |
| 25 | [99] Uninstall Script | ⚠️ | ✅ | အရင် users/DB အမြဲ ချန် → purge (DB/config ပါ ဖျက်) ရွေးချယ်ခွင့် ဖြည့်ပြီး |
| 26 | [0] Exit / header (OS/RAM/users/load) | ✅ | ✅ | license expiry line မပါ (license မရှိလို့ တမင်) |

## ၄။ Protocol Menu 1–23 (install/uninstall pairs)

| # | 404 Feature | အရင် | အပြီး | ကွာခြားချက် / မှတ်ချက် |
|---|---|---|---|---|
| 27 | [1/2] badvpn UDP 7300 | ✅ | ✅ | source build၊ 404 Alma မှာ fail၊ ကိုယ်တွေ အလုပ်လုပ် |
| 28 | [3/4] udp-custom 36712 | ⚠️ | ⚠️ | ကိုယ်ပိုင် relay + shared password + optional DNAT ဖြည့်ပြီး၊ ဒါပေမယ့် official ePro app exact compat မရ (closed protocol) |
| 29 | [5/6] SSL Tunnel 444 + port ရွေး | ⚠️ | ✅ | အရင် 444 fixed → port ရွေးရ (default 444)၊ LE cert (404 self-signed) |
| 30 | [7/8] DNSTT 53 Install/View | ⚠️ | ✅ | backend ရွေးရ (SSH 22 / V2Ray စတဲ့ localhost port) + custom NS domain ဖြည့်ပြီး၊ pubkey/DoH မှတ်ချက် ပြ |
| 31 | DNSTT auto DNS record ထုတ် | ❌ | ⚠️ | 404 auto path က 401 fail ခဲ့တယ်၊ ကိုယ်တွေက ကိုယ့် CF token ရှိရင် [16] ကနေ NS record ထုတ်ရ၊ token မရှိရင် manual DNS လိုတယ် |
| 32 | [9/10] Websockets Proxy version+port ရွေး | ⚠️ | ⚠️ | WS/WSS/both + port ရွေးရ ဖြည့်ပြီး၊ falconproxy version အတိအကျ (v1.2-RustFast စသည်) က closed binary မို့ မရ |
| 33 | [11] Nginx Manage submenu (Stop/Restart/Reinstall+port/SSL/Uninstall) | ⚠️ | ✅ | 404 submenu 1–5 အတိုင်း ဖြည့်ပြီး၊ port ရွေးရ (default 8880) |
| 34 | Nginx 80/443 any-port forward | ⚠️ | ⚠️ | တမင် ကွာတယ်: 8880 + allowlist forward ပဲ (လုံခြုံရေး)၊ any-port forward မပေးဘူး |
| 35 | [16/17] ZiVPN 5667 + password ရွေး + DNAT | ⚠️ | ⚠️ | shared password + optional DNAT 6000–19999 ဖြည့်ပြီး၊ official ZiVPN app exact compat မရ (closed) |
| 36 | [22/23] HCR port+TLS ရွေး | ⚠️ | ✅ | port ရွေးရ (default 8445) + TLS on/off၊ official HCR client compat ကတော့ မရ (row 37) |
| 37 | HCR official client compat | ❌ | ❌ | proprietary framed protocol၊ spec မရှိ — impossible |
| 38 | [18/19] Psiphon ports (OSSH/SSH/QUIC/TLS) + location | ⚠️ | ⚠️ | port ရွေးရ ဖြည့်ပြီး (generate အသစ်မှာပဲ သက်ရောက်)၊ location က marker သိမ်း/ပြရုံပဲ psiphond generate က location မခံလို့ partial |
| 39 | [20/21] OpenVPN protocol+port ရွေး | ⚠️ | ✅ | UDP/TCP/both + UDP/TCP port ရွေးရ ဖြည့်ပြီး |
| 40 | [12/13] X-UI Panel latest/specific version | ⚠️ | ✅ | version tag ရွေးရ ဖြည့်ပြီး၊ tarball ပဲ (upstream script မrun) |
| 41 | [14/15] 3X-UI Panel latest/specific version | ⚠️ | ✅ | version tag ရွေးရ ဖြည့်ပြီး၊ X-UI နဲ့ conflict guard ပါ |
| 42 | DT Proxy official DTunnel compat | ❌ | ❌ | proprietary protocol+subscription validation — impossible၊ SSH+payload mode ပဲ ရ |
| 43 | Install disk pre-check + honest SUCCESS (port verify) | ✅ | ✅ | 404 false SUCCESS ရှိခဲ့တယ်၊ ကိုယ်တွေ verify ပြီးမှ SUCCESS |
| 44 | Uninstall iptables leftover သန့်ရှင်း | ✅ | ✅ | ကိုယ်ဖန်တီး DNAT/NAT rule ဖျက်၊ leftover report |

## ၅။ နောက်ကွယ် စနစ် / Installer / Portability

| # | Feature | အရင် | အပြီး | ကွာခြားချက် / မှတ်ချက် |
|---|---|---|---|---|
| 45 | Quota တိုင်းတာ (download+upload) | ⚠️ | ⚠️ | SSH egress + OpenVPN နှစ်ဖက် + UDP relay နှစ်ဖက် (checker merge ဖြည့်ပြီး)၊ SSH upload (ingress) က owner-match မရလို့ မပါ — partial |
| 46 | Connection limit စစ်နှုန်း | ⚠️ | ✅ | 5-min cron → 1-min cron |
| 47 | Expiry/quota auto enforcement | ✅ | ✅ | checker cron၊ trial auto-delete |
| 48 | Installer Ubuntu/Debian (apt) | ✅ | ✅ | |
| 49 | Installer Alma/Rocky/RHEL (dnf+EPEL) | ⚠️ | ✅ | OS detection (/etc/os-release)၊ package mapping၊ SELinux/firewalld best-effort ဖြည့်ပြီး (fresh VPS မှာ မစမ်းရသေး) |
| 50 | Installer domain optional | ❌ | ✅ | --domain / env / မပေးရင် server IP သုံး၊ bgtest hardcode ဖြုတ်ပြီး |
| 51 | Installer disk pre-check | ❌ | ✅ | 500MB အောက် abort (env နဲ့ ပြောင်းရ) |
| 52 | Installer dry-run | ❌ | ✅ | --dry-run: OS/package plan ပဲ ပြ၊ ဘာမှ မပြောင်း |
| 53 | Installer honest SUCCESS verify | ⚠️ | ✅ | menu --version + sshd port listen စစ်ပြီးမှ SUCCESS၊ မတက်ရင် FAILED+exit 1 |
| 54 | Protocol installer apt/dnf branch အစုံ | ⚠️ | ✅ | package name mapping + RHEL path (easy-rsa/stunnel/nginx conf.d) စစ်ဖြည့်ပြီး |
| 55 | Panel arm64 support | ❌ | ✅ | arch detection (amd64/arm64 asset ရွေး) |
| 56 | တစ်ကြောင်းထဲ install command + bundle အစားထိုး | ⚠️ | ✅ | README မှာ git clone (private auth မှတ်ချက်) + tarball bundle နည်း |
| 57 | License/IP binding မရှိ | ✅ | ✅ | 404 ထက် သာ (server ဘယ်နှလုံးမဆို) |
| 58 | Themes / speedtest / online-kick / logs / services | ✅ | ✅ | 404 မှာ မရှိ၊ ကိုယ်တွေအပို |

## အရေအတွက် အကျဉ်း

- စုစုပေါင်း စစ်ဆေးချက်: **58 ခု**
- အရင် (v0.7.0): ✅ 26 | ⚠️ 25 | ❌ 7 → **gap (⚠️+❌) 32 ခု**
- အပြီး (v0.8.0): ✅ 48 | ⚠️ 8 | ❌ 2 → **gap 10 ခု** (impossible/တမင်ကွာ/partial ပဲ ကျန်၊ အောက်က list ကြည့်)
- ဒီ audit မှာ အပြည့်ဖြည့်လိုက်တဲ့ feasible gap: **22 ခု** (row 8,13,14,17,22,23,25,29,30,33,36,39,40,41,46 + installer row 49–56)၊ partial တိုးတက်တာ row 28,31,32,35,38,45

## လုပ်မရတဲ့ အရာတွေ (ရိုးရိုးသားသား impossible list)

1. **UDP Custom (ePro) official app exact compat** — closed-source Hysteria-1-derived binary၊ protocol spec မထုတ်ထား။ သူတို့ binary မသုံးဘဲ exact compat လုပ်မရ (clean-room စည်းကမ်း)။
2. **ZiVPN official app exact compat** — အတူတူပဲ၊ closed protocol။
3. **HCR official client compat** — proprietary framed protocol၊ spec မရှိ။
4. **DTunnel official app DTunnel-protocol mode** — proprietary protocol + subscription validation။
5. **falconproxy Websockets version အတိအကျ** (v1.2-RustFast / v1-vodafoneIE / v0-WebSockets) — closed binary တွေ၊ glibc အသစ်လိုပြီး Alma8 မှာ crash ဖြစ်ခဲ့တယ်။ ကိုယ်ပိုင် Python WS proxy ပဲ ပေးနိုင်တယ်။
6. **CloudFlare free domain (သူများ domain အောက် subdomain ထုတ်ပေး)** — 404 ရဲ့ ကိုယ်ပိုင် API token/domain လိုတယ် (သူတို့ auto path ကိုယ်တိုင် 401 fail ခဲ့တယ်)။ ကိုယ့် domain+token ရှိရင်တော့ A+NS+cert အကုန် auto ရတယ်။
7. **SSH upload (ingress) per-user quota အတိအကျ** — iptables owner match က OUTPUT chain မှာပဲ ရတယ်။ OpenVPN/UDP relay ကတော့ နှစ်ဖက်လုံး တိုင်းပြီးသား။
8. **Psiphon location အတိအကျ** — psiphond generate က location parameter မခံဘူး၊ marker သိမ်း/ပြရုံပဲ partial။
9. **Nginx any-port forward** — လုပ်လို့ရပေမယ့် လုံခြုံရေးအရ တမင် မလုပ်ဘူး (allowlist ပဲ)။

## ကန့်သတ်ချက်

- Fresh VPS (Ubuntu/Debian/Alma/Rocky အသစ်) မှာ installer ကို တကယ် မစမ်းရသေးဘူး — dry-run + OS detection unit test + BG (Ubuntu 24.04) deploy verify ပဲ ရှိတယ်။
- Port ရွေးလို့ရတဲ့ protocol တွေမှာ port အသစ်က uninstall → install ပြန်လုပ်မှသာ သက်ရောက်တယ် (Active ဖြစ်နေရင် menu က Already Active ပြပြီး မပြောင်းဘူး)။ Nginx ကတော့ Manage → Reinstall နဲ့ port ပြောင်းရ။
- DNAT (udp-custom/ZiVPN) က opt-in (default No) — ဖွင့်ရင် တခြား UDP service တွေကို shadow လုပ်နိုင်လို့ သတိပေးစာနဲ့ မှ ဖွင့်ရတယ်။
