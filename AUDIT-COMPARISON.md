# Illumoria Manager vs Channel404 Manager — အပြည့်အစုံ Audit နှိုင်းယှဉ်ချက်

နေ့စွဲ: 2026-12-22 | Audit လုပ်ပုံ: နှစ်ခုလုံး live server ပေါ် read-only menu စစ် (protocol install/uninstall, user ဆောက်/ဖျက် မလုပ်ထားပါ)

| | Illumoria Manager (ကိုယ်ပိုင်) | Channel404 Manager |
|---|---|---|
| Server | BG 185.232.171.127 (Bulgaria) | SG small 83.147.234.121 (Singapore) |
| OS | Ubuntu 24.04.5 LTS | AlmaLinux 8.10 |
| Version | v0.3.0-phase3 | v1.0.5 (screenshot ထဲက v1.0.10-dev5 ထက် အဟောင်း) |
| License | မရှိ (ကိုယ်ပိုင် code) | Verified, expiry 2030-01-01, serial/IP ချိတ် |
| အခြေအနေ | Protocol ၁၁ မျိုးလုံး Active, user ၁ ယောက် | အသစ်တင်ထား၊ protocol တစ်ခုမှ မတင်ရသေး၊ user ၀ |
| Disk | 8.8G ထဲ 2.4G လွတ် (73%) | 3.9G ထဲ 210MB လွတ် (95%) ⚠️ |
| RAM | 961MB, used 387MB (protocol အကုန် run နေ) | 710MB, used 81MB (ဘာမှ မတင်ရသေး) |

---

## ၁။ Menu Structure

### Illumoria Manager
- Header: banner, version, OS/Uptime, Memory/Online Sessions, Users/Sys Load
- Main Menu ၄ ခု: User Management (၇ ခု), Protocol & Panel (၁၁ ခု), Backup & Restore (၄ ခု), System Tools (၁၃ ခု)
- စုစုပေါင်း menu item ~၃၉ ခု

### Channel404
- Header: banner, developer, License Expiry, OS/Uptime, Memory/Online, Users/Load (ပုံစံတူ)
- Main screen တစ်ခုထဲမှာ အကုန်ပြ: User Management ၁၁ ခု, VPN & Protocols ၄ ခု, System Settings ၈ ခု, Danger Zone (Uninstall)
- Protocol submenu: install/uninstall သီးသန့် ခွဲထား (၁၃ ခု), DT Proxy submenu (၃ ခု), Banner submenu (၆ ခု)
- စုစုပေါင်း menu item ~၄၅ ခု

**အကဲဖြတ်:** 404 က main screen တစ်ခုထဲ အကုန်မြင်ရလို့ ပိုမြန်တယ်။ ကိုယ့်ဟာက submenu ခွဲထားလို့ သပ်ရပ်ပေမယ့် click ပိုများတယ်။ Feature အရေအတွက်က 404 နည်းနည်း ပိုများတယ် (Edit User, Bulk Create, Client Config, DT Proxy, CloudFlare Domain ကြောင့်)။

## ၂။ User Management

| Feature | Illumoria | Channel404 |
|---|---|---|
| Create user | ✅ days/quota/conn limit | ✅ |
| Delete / Lock / Unlock / Renew | ✅ batch `1 3 5`, `1-4` | ✅ (batch ပုံစံ မသိရ) |
| List users | ✅ expiry/quota/used/conn/status table | ✅ |
| Trial account | ✅ 1/2/6/12/24 နာရီ auto-delete | ✅ 1/2/3/6/12 နာရီ, 1/3 ရက်, custom hours — **ပိုစုံတယ်** |
| Bulk create | ❌ (batch delete/lock ပဲ ရှိ) | ✅ prefix နဲ့ အများကြီး ဆောက် |
| Edit user details | ❌ (renew/lock ပဲ) | ✅ |
| Generate client config | ❌ (.ovpn file ပဲ ထုတ်ပေး) | ✅ |
| View bandwidth per user | ✅ list ထဲ Used ပြတယ် | ✅ သီးသန့် menu |
| Quota GB + auto-lock | ✅ စမ်းပြီး | ✅ (limiter service run နေ) |
| Connection limit | ✅ 5-min cron | ✅ limiter service (ပိုမြန်နိုင်တယ်) |
| Expiry cleanup | ✅ auto cron | ✅ manual menu + limiter |
| Login banner | ✅ expiry/quota/conn ပြတယ် | ✅ dynamic + manual paste banner, preview — **ပိုစုံတယ်** |

**အကဲဖြတ်:** 404 က user feature ပိုစုံတယ် (bulk, edit, config, banner options, trial options)။ ကိုယ့်ဟာက batch operation နဲ့ quota table က အားသာတယ်။

## ၃။ Protocols

| Protocol | Illumoria (BG, Active အကုန်) | Channel404 v1.0.5 (SG, မတင်ရသေး) |
|---|---|---|
| BadVPN UDP 7300 | ✅ Active | Inactive |
| UDP Custom | ✅ 36712 (ကိုယ်ပိုင် protocol ⚠️ official app မကိုက်ဘူး) | Inactive (official ePro ကိုက်တယ်) |
| SSL Tunnel 444 | ✅ Active, LE cert အစစ် | Inactive |
| DNSTT SlowDNS 53 | ✅ Active | Inactive |
| Websockets Proxy | ✅ 80 + WSS 8443 | Inactive (version ရွေးလို့ရ) |
| Nginx Proxy | ✅ 8880 (80/443 က WS/SSH သုံးထား) | 80/443 Inactive |
| ZiVPN 5667 | ✅ equivalent (official app မကိုက်ဘူး ⚠️) | Inactive (official ကိုက်တယ်) |
| HCR TLS | ✅ equivalent 8445 (official client မကိုက်ဘူး ⚠️) | ❌ v1.0.5 မှာ မပါ (v1.0.10-dev5 မှာပါ) |
| Psiphon OSSH 8444 | ✅ Psiphon အစစ် Active | ❌ v1.0.5 မှာ မပါ (dev version မှာပါ) |
| OpenVPN 1194/7505 | ✅ Active, quota ချိတ်ပြီး | ❌ v1.0.5 မှာ မပါ (dev version မှာပါ) |
| X-UI Panel | ✅ 3x-ui Active | Not Installed |
| DT Proxy | ❌ | ✅ DT Tunnel (Mod+Proxy) — **ကိုယ့်မှာ မရှိဘူး** |

**အကဲဖြတ်:** အခု အခြေအနေမှာ ကိုယ့်ဟာက protocol ၁၁ မျိုး အကုန် run နေပြီး 404 က တစ်ခုမှ မတင်ရသေးဘူး။ ဒါပေမယ့် 404 တင်လိုက်ရင် UDP Custom/ZiVPN က official app တွေနဲ့ ကိုက်မယ် — အဲ့ဒါ ကိုယ့်ဟာရဲ့ အဓိက အားနည်းချက်ပဲ။ v1.0.5 မှာ HCR/Psiphon/OpenVPN မပါတာလည်း သတိပြုစရာ — dev version မှာမှ ပါတယ်၊ update ရမရ မသေချာဘူး။

## ၄။ System Tools

| Feature | Illumoria | Channel404 |
|---|---|---|
| Traffic monitor | ✅ vnstat today/month/total + live + top users | ✅ Lite: live, since boot, vnstat logs |
| Anti-torrent | ✅ port block + string match, reboot persistence | ✅ string match (အခု Disabled) |
| Backup/restore | ✅ tar.gz + auto daily 03:00 keep 7 + restore list | ✅ backup/restore user data (auto မပါ) |
| Auto reboot | ✅ schedule ရွေး | ✅ midnight fixed |
| Themes | ✅ ၅ မျိုး | ❌ |
| Speedtest | ✅ | ❌ |
| Online users/kick | ✅ | ❌ (header count ပဲ) |
| Logs viewer | ✅ | ❌ |
| Service status/restart | ✅ ၁၆ ခု | ❌ |
| Domain | ✅ setting + LE cert | ✅ CloudFlare free domain generate — **အားသာချက်** |
| Update script | ❌ (ကိုယ်တိုင် deploy) | ✅ menu ထဲ update |
| Uninstall script | ❌ | ✅ Danger Zone |
| Auto execution | ❌ | ✅ (Disabled) |

**အကဲဖြတ်:** System tools မှာ ကိုယ့်ဟာ ပိုစုံတယ်။ 404 အားသာတာက CloudFlare free domain, update, uninstall။

## ၅။ Resource / Footprint

| | Illumoria | Channel404 |
|---|---|---|
| Code size | Python source 336K, 2,592 lines, module ခွဲထား | Binary 6.5MB, stripped, static |
| Config/data | 264K | 28K |
| Dependencies | Python stdlib + apt packages (protocol အလိုက်) | bc/jq/vnstat စသည် ကြိုတင်ရတယ် (Alma မှာ dnf/EPEL) |
| Services | illumoria-* ၁၁ ခု + nginx + vnstat + x-ui | channel404-limiter ၁ ခု |
| Listening ports | 22/2222/443/444/80/7300/7505/8443/8445/8444/8880/53/1194/36712/5667/23271 | 22 ပဲ |
| RAM used | 387MB (protocol အကုန်) | 81MB (ဘာမှ မတင်ရသေး) |

**အကဲဖြတ်:** 404 က binary တစ်ခုထဲမို့ ပေါ့တယ်၊ ဒါပေမယ့် protocol တင်လိုက်ရင် resource တက်လာမှာပဲ၊ SG small disk 210MB ပဲ လွတ်တာက အကြီးဆုံး ပြဿနာ။ ကိုယ့်ဟာက protocol အကုန်နဲ့မှ 387MB RAM, disk 2.4G လွတ်သေးတယ်။

## ၆။ Security

| | Illumoria | Channel404 |
|---|---|---|
| Source | ✅ ကိုယ်ပိုင် code, အကုန်ဖတ်လို့ရ | ❌ closed binary, အထဲ ဘာပါလဲ မသိရ |
| License/IP binding | ✅ မရှိ, server ဘယ်နှလုံးမဆို တင်လို့ရ | ⚠️ serial + IP ချိတ်, server ပြောင်းရင် key အသစ် လိုနိုင် |
| Credential storage | DB 600 root-only, banner summary secret မပါ | /etc/channel404/.key 600, ကျန်တာ မသိရ |
| sshd changes | drop-in သီးသန့်, backup ရှိ, group ကန့်သတ် | PasswordAuthentication yes, PermitRootLogin yes (မူရင်း) |
| Firewall | iptables quota counter + OpenVPN NAT, policy ACCEPT | policy ACCEPT, rule မရှိ (anti-torrent ပိတ်ထား) |
| Update mechanism | ကိုယ်တိုင် deploy (ထိန်းချုပ်မှု အပြည့်) | menu update — developer server ကနေ binary ဆွဲ |
| Support risk | ✅ ကိုယ်တိုင် ပြင်လို့ရ | ⚠️ support Dec 2026 ကုန်မယ် (user ပြောထား), license 2030 ထိ ရှိပေမယ့် update/bug fix မရတော့နိုင် |

**အကဲဖြတ်:** Security/ထိန်းချုပ်မှုမှာ ကိုယ့်ဟာ အပြတ်သာတယ်။ 404 က root binary အမှောင် — ယုံကြည်မှုအပေါ် မူတည်နေတယ်။

## ၇။ OS Support / Portability

- **Illumoria:** Ubuntu 24.04 မှာ ဆောက်/စမ်းပြီး။ Python stdlib မို့ Debian/Ubuntu အလွယ်တင်လို့ရ။ Alma/RHEL မှာ install.sh apt သုံးထားလို့ ပြင်ရမယ်။
- **Channel404:** Ubuntu အတွက် ဆောက်ထား — AlmaLinux မှာ apt-get မရှိလို့ setup fail ခဲ့တယ်၊ dependency တွေ dnf/EPEL နဲ့ ကြိုတင်ပေးမှ ရသွားတယ်။ Protocol installer တွေလည်း apt ခေါ်နိုင်လို့ SG small မှာ protocol တင်ရင် ထပ်ပြဿနာ တက်နိုင်တယ်။
- **Portability:** ကိုယ့်ဟာက code ကူးတင်ရုံပဲ၊ license မလို။ 404 က server အသစ်တိုင်း serial လိုတယ်၊ IP ပေးရတယ်။

## ၈။ Phone-Verified

- **Illumoria (BG):** SSH direct ✓, SSL Tunnel ✓, WS Proxy ✓, SlowDNS (DoH resolver နဲ့) ✓, Psiphon (HTTP Custom, decoded server entry) ✓
- **Channel404 (SG small):** ဘာမှ မစမ်းရသေး — protocol မတင်ရသေးလို့။ SG location ကြောင့် ping တော့ BG ထက် အများကြီး ကောင်းမယ်။

## ၉။ အားနည်းချက်တွေ (ရိုးရိုးသားသား)

**Illumoria:**
1. UDP Custom / ZiVPN / HCR official app တွေနဲ့ မကိုက်ဘူး (closed protocol) — အကြီးဆုံး gap
2. Bulk create, edit user, client config generate, DT Proxy, CloudFlare free domain မရှိဘူး
3. Nginx 8880 / HCR 8445 (404 က 80/443, 8443)
4. Quota က download ပဲ တိုင်းတယ်၊ conn limit 5-min cron (ချက်ချင်းမဟုတ်)
5. Alma/RHEL install မစမ်းရသေး
6. UI က main screen တစ်ခုထဲ မမြင်ရဘူး၊ click ပိုများတယ်

**Channel404:**
1. Closed binary — အထဲ ဘာလုပ်လဲ စစ်မရဘူး၊ root အခွင့် အပြည့်
2. License/IP ချိတ် — server ပြောင်းတိုင်း key/IP ပေးရမယ်
3. Support Dec 2026 ကုန်မယ် — bug/update ရပ်သွားနိုင်
4. v1.0.5 မှာ HCR/Psiphon/OpenVPN မပါ — dev version ရမရ မသေချာ
5. AlmaLinux support အားနည်း — protocol installer တွေ fail နိုင်တယ်
6. SG small disk 210MB ပဲ လွတ် — protocol အကုန် တင်လို့ မရနိုင်ဘူး
7. Themes/speedtest/online-kick/logs/service tools မရှိ

## ၁၀။ Score (၁၀ မှတ်ပြည့်)

| Category | Illumoria | Channel404 |
|---|---|---|
| Menu/UI | 7 | 8 |
| User management | 7 | 9 |
| Protocol စုံလင်မှု (အခုအခြေအနေ) | 9 | 3 (မတင်ရသေး) |
| Protocol app compatibility | 6 | 9 (တင်ပြီးရင်) |
| System tools | 9 | 6 |
| Resource efficiency | 8 | 7 (disk ပြဿနာ) |
| Security/ထိန်းချုပ်မှု | 9 | 4 |
| OS support/portability | 7 | 5 |
| ရေရှည် တည်တံ့မှု | 9 | 4 (support ကုန်မယ်) |
| Phone-verified | 9 | 0 (မစမ်းရသေး) |
| **စုစုပေါင်း** | **80/100** | **55/100** (အခုအခြေအနေ) |

မှတ်ချက်: 404 protocol အကုန် တင်ပြီး phone စမ်းပြီးရင် သူ့ score 70 ဝန်းကျင် တက်လာမယ်၊ ဒါပေမယ့် security/license/support အမှတ်တွေက တက်လာမှာ မဟုတ်ဘူး။

## ၁၁။ အကြံပြုချက်

**ဘယ်မှာ ဘာသုံးမလဲ:**
- **Production / ရေရှည်:** Illumoria Manager — ကိုယ်ပိုင်၊ license မလို၊ support ရပ်မှာ မကြောက်ရ၊ protocol အကုန် အလုပ်လုပ်နေပြီ။ SG location လိုချင်ရင် SG server အသစ်/ကြီးတာမှာ Illumoria တင်တာ အကောင်းဆုံး။
- **SG small + 404:** SG ping ကောင်းတာ လိုချင်ပြီး UDP Custom/ZiVPN official app သုံးမယ့် user တွေအတွက်ပဲ ထားပါ။ Disk 210MB ကြောင့် protocol ရွေးတင်ရမယ် (ဥပမာ udp-custom + DNSTT + SSL ပဲ)။ Alma မှာ installer fail ရင် အချိန်ကုန်မယ်။
- နှစ်ခုလုံး ပြိုင်ထားတာ အဆင်ပြေတယ် — BG က main၊ SG small က SG-location backup/UDP-Custom သီးသန့်။

**Illumoria ကို 404 ထက် သာအောင် ဖြည့်သင့်တာ (priority စဉ်):**
1. Bulk create users + Edit user details + Generate client config (404 user feature မီအောင်)
2. Trial options စုံအောင် (3h/1d/3d/custom) + banner manual paste/preview
3. DT Proxy equivalent စစ်ဆေးဆောက်ရန်
4. Main screen တစ်ခုထဲ အကုန်ပြတဲ့ UI option
5. Alma/RHEL install support (dnf) — SG server တွေမှာ တင်လို့ရအောင်
6. CloudFlare domain auto-generate (ကိုယ့် CF API နဲ့)
7. Quota upload ပါ တိုင်းရန် + conn limit ပိုမြန်အောင်
8. Update/uninstall menu ထည့်ရန်
