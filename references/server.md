# 老电脑：`xyh@192.168.2.251` 的全部事实与执行规范

一台长期插电、合盖运行的家庭服务器：华硕老本，Debian 13，**4G 内存是硬约束**，nouveau 黑屏是历史伤，**tmux 可视会话是唯一被允许的执行通道**。

> 索引：§1 只读体检 · §2 事实基线 · §3 硬禁忌 · §4 资源红线 · §5 tmux 通道 · §6 systemd-run 限额 · §7 八个坑 · §8 故障速查 · §9 回滚 · §10 待办

## 1. 只读体检（复制即用，不改任何东西）

```bash
ssh xyh@192.168.2.251 'echo "主机 $(hostname) 负载 $(cut -d" " -f1-3 /proc/loadavg)"; free -h|sed -n 2p; df -h /data|tail -1; echo "会话 $(tmux ls 2>&1|head -1) 管道 $(tmux display-message -p -t ai "#{pane_pipe}" 2>&1)"; echo "休眠 $(systemctl is-enabled sleep.target suspend.target 2>&1|tr "\n" " ")"; echo "nouveau参数 $(grep -c nouveau.modeset=0 /etc/default/grub) 处 / 监听22 $(ss -tln|grep -c ":22 ")"'
```

期望：负载 < 1、可用内存 ≥ 2G、`/data` 916G、`ai` 会话在位、管道 `1`、`sleep/suspend` 都是 `masked`、nouveau 参数 1 处、22 端口 ≥ 1。任一项不对先按 §6 处置，**不要继续跑批**。

## 2. 事实基线（2026-12-21 实测，改动后必须更新本节）

| 项 | 值 |
|---|---|
| 主机名 | `debian-laptop` |
| 硬件 | 华硕老本 · i5-7200U（2 核 4 线程）· 有线口 `enp2s0`（千兆，**当前 DOWN，插线即可用**）· 电池即 UPS |
| 系统 | Debian 13 trixie · 内核运行 6.12.117（**6.12.122 已装、等重启才生效**）· GNOME 48.7（实测不卡，**不要换 XFCE**） |
| 内存 | 3.7G 可用；无浏览器时约 2.6G；用户开 `firefox-esr` 时降到 2.2G（Firefox 约占 460MB） |
| 系统盘 | `/dev/sdb` 120G SSD：sdb1 `/boot/efi` 976M、sdb2 `/` 107G、sdb3 swap 3.9G |
| 数据盘 | `/dev/sda` 1T 机械盘（HGST HTS541010B7）：sda1 ext4 → `/data` 916G，UUID `18ed391e-8259-4c95-a2f9-5f8723f99e41` |
| fstab | `/data` 用 **UUID + `defaults,nofail,noatime`**（`nofail` 是防开机卡死的保险，**别删**） |
| 磁盘健康 | sda PASSED / 1080 小时 / 重映射 0；sdb PASSED / 314 小时 / 磨损 100 |
| 网络 | `wlp3s0` Realtek **RTL8723BE（只支持 2.4 GHz、1×1）**，MAC `98:22:ef:3c:8b:3e`，WiFi 省电已关；信道 4（2427 MHz，40 MHz）。`iw` 报的 **rx bitrate 1.0 MBit/s 是驱动上报失真**，同机 curl 实测 6.26 MB/s，别拿这个数字当瓶颈 |
| IP | `192.168.2.251/24`，`ipv4.method=manual`（**静态写死，不是 DHCP 保留**），网关 `192.168.2.1` |
| DNS | `AdGuardHome` 已部署：53/tcp+udp + 面板 3000；上游 `223.5.5.5` + `119.29.29.29`（load_balance）、缓存 4 MB，平均处理耗时 0.043 秒 |
| SSH | openssh-server 已装，`ssh xyh@192.168.2.251` **密钥免密已验证生效** |
| sudo | `xyh` 在 sudo 组，**需要密码**（无 NOPASSWD）。密码不得写入任何文件、日志、文档 |
| 时区 | `Asia/Shanghai`，NTP 已同步 |
| CPU 调频 | `intel_pstate` / `powersave`；无 power-profiles-daemon，无 platform_profile |
| 对外端口 | 22(SSH) · 53(DNS) · 3000(AdGuard 面板) · 8099(体检页 adg-guide) · 22000+21027+5353(Syncthing/mDNS) · 8384(Syncthing 面板，仅 127.0.0.1) · 41641/udp(Tailscale) |
| 防火墙 | `nftables` 已上线（`table inet filter`，input/forward 均 drop）。**另一路 AI 的 `~/deploy/94-firewall.sh` 会 `flush ruleset` 全量覆盖**，改动前先备份到 `/data/backup/manual-<时间戳>-nftables.conf.bak` |
| swap | `vm.swappiness=10`；journal 限容 200M |

## 3. 硬禁忌（违反会黑屏 / 失联 / 丢数据）

| # | 禁忌 | 原因 |
|---|---|---|
| N1 | 不许删改 `/etc/default/grub` 里 `GRUB_CMDLINE_LINUX_DEFAULT` 的 `nouveau.modeset=0`（第 9 行） | 6.12 内核下 nouveau 有 MMIO 故障，去掉就黑屏 |
| N2 | 不许删 `/etc/modprobe.d/blacklist-nouveau.conf`（`blacklist nouveau`） | 同上，双保险第二道 |
| N3 | 升级内核后必须确认上述两处仍在，再 `sudo update-grub` + 重启验证 | 参数丢失 = 开机黑屏 |
| N4 | 不许 `systemctl unmask` sleep / suspend / hibernate / hybrid-sleep | 四者已 mask；合盖会挂起进而唤醒黑屏 |
| N5 | 不许改 `/etc/systemd/logind.conf` 第 36–38 行 `HandleLidSwitch*`（全 `ignore`） | 改回 suspend 就是合盖休眠 |
| N6 | 不许恢复自动锁屏 / 息屏 / 挂起 | 老核显唤醒易黑屏（`idle-delay=0`、`disable-lock-screen=true`） |
| N7 | 不许动 `/dev/sdb` 任何分区，不许 `wipefs`/`mkfs` 系统盘 | 系统盘，无备份 |
| N8 | 不许删 `/data` 下用户数据；不要在 `/data` 上跑 `rsync --delete` | 916G 是唯一数据盘 |
| N9 | 不许频繁换壁纸 / 开动画 / 装桌面特效 | 软件渲染（nouveau 关）下风扇狂转 |
| N10 | 不要把大文件、下载、服务数据写进 120G 系统盘 | 系统盘只剩约 95G |

**另需停下等确认**：`rm -rf`、`dd`、`mkfs`、`wipefs`、改 GRUB/内核/网络/sudoers/SSH、`apt upgrade`、重启、关机。

## 4. 资源红线（4G 内存）

动手前先看：`free -h`、`df -h /data`、`ps -eo rss,comm --sort=-rss | head`。

- 优先**原生 systemd 单服务**，其次单个容器。不要为装服务重装系统，不要用 CasaOS 取代 Debian。
- **可装**：AdGuard Home（53/3000）、Tailscale（无入站）、Samba（445）、Syncthing（8384/22000）、Vaultwarden（8080）、Cockpit（9090）、Jellyfin（8096，**只直连播放，别转码**）、systemd timer + 脚本。
- **不要装**：Immich（人脸 ≥4G）、重型多容器套件、CasaOS、Portainer（除非真上 Docker）、大型 IDE 服务、重度 HA 插件群、任何依赖 Elasticsearch 的（Photoprism/Mealie/Paperless）。
- 装前算账：各服务常驻 RSS 之和 + 1.1G 桌面 ≈ 已用；可用低于 500M 就先砍服务。

## 5. 执行通道：tmux `ai` 会话

| 目的 | 命令 |
|---|---|
| 执行命令（**唯一入口**） | `~/bin/ai-send.sh '命令'` |
| 读当前屏幕 | `~/bin/ai-peek.sh 120` |
| 用户本地实时看 | `tmux attach -t ai`（桌面登录后自动弹「AI 实时视图」窗口） |
| 看历史日志 | `~/bin/ai-log.sh [行数]` / `~/bin/ai-log.sh -f` |
| 审计 AI 发过的命令 | `~/ai-commands.log` |
| 日志归档 | 每日 04:30 → `~/ai-logs/*.gz`，保留 14 天 |

- 日志链路：`tmux pipe-pane → ~/bin/ai-stamp.sh（perl 行缓冲打时间戳）→ ~/ai-session.log`（权限 600）。
- 业务命令必须经 `ai-send.sh` 注入，否则用户本地屏幕看不见，等于黑箱。
- **不许** `tmux kill-session` / `kill-server` / 清空 `~/ai-session.log`。
- 不要用 `tmux attach` 干脚本活（要 TTY、会改窗口尺寸）；确需交互用 `ssh -t xyh@192.168.2.251 'tmux attach -t ai'`。
- 用户按 `Ctrl+C` 是真 SIGINT，会打断当前命令——设计如此，不是故障。

## 6. 批量作业：一律 `systemd-run` 限额，不裸跑

```bash
# 1) 传脚本与任务清单（本机执行）
scp .\batch.py .\tasks.json xyh@192.168.2.251:~/kb/
# 2) 限额跑：CPU 60%、内存 1.5G，超出即被杀，不拖垮桌面
ssh xyh@192.168.2.251 "systemd-run --user --scope -p CPUQuota=60% -p MemoryMax=1.5G -p MemorySwapMax=0 \
  ~/kb/venv/bin/python ~/kb/batch.py ~/kb/tasks.json > ~/kb/run.log 2>&1"
# 3) 轮询（不要在前台阻塞）
ssh xyh@192.168.2.251 'tail -5 ~/kb/run.log; free -h|sed -n 2p'
```

- **一次只跑一个批**：两个批并发会把 2 核吃满，桌面开始掉帧。
- `MemorySwapMax=0` 是关键：不限 swap 时 4G 机器会 swap 抖动，比直接 OOM 更慢。
- 结果只留 `.md` 与 `_目录.md` 回传；`.pdf/.epub` 原件走 `/data/books` 通道，**不要塞进同步**。
- 批跑完必须核 `run.log` 的 `FAILED` 行数，与汇报里的失败清单对上。

## 7. 已踩过的 8 个坑

| # | 现象 | 真因 | 正确做法 |
|---|---|---|---|
| P1 | 日志时间戳分钟不推进，停在启动那一刻 | Debian 的 `ts` 是 Perl 实现，启动时就把 `%Y-%m-%d %H:%M` 算死 | 别用 `ts`，用 `~/bin/ai-stamp.sh` |
| P2 | 日志延迟几十秒，命令跑完日志还空 | mawk 块缓冲，`fflush()` 无效 | perl `$|=1` 行缓冲（已在内置） |
| P3 | `iw: command not found` | 非交互 SSH 的 PATH 不含 `/usr/sbin` | 用绝对路径 `/usr/sbin/iw`、`/usr/sbin/smartctl` |
| P4 | `gsettings` 报 D-Bus 错，`systemctl --user` 找不到会话 | 缺会话环境变量 | `XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` |
| P5 | apt 打 `Unit packagekit.service is masked` | packagekit 已 mask，通知失败 | 无害，忽略；apt 本身正常 |
| P6 | `tmux attach` 报 `terminal does not support clear` | 无 TERM 的环境 | 补 `TERM=xterm-256color` 或 `ssh -t` |
| P7 | 找不到 `tracker-miner-fs-3` | GNOME 48 已改名 `localsearch-3`（用户级） | `systemctl --user mask localsearch-3 localsearch-control-3 localsearch-writeback-3` |
| P8 | 内存突然多占 700M | 用户开了 `firefox-esr`（约 460MB） | 先确认是用户窗口，**不要直接 kill** |

## 8. 故障速查

| 症状 | 先查 | 处置 |
|---|---|---|
| SSH 连不上 | 同网段、路由器 DHCP、`ip -br addr` | 本地开盖看屏幕；WiFi 掉线先 `systemctl restart NetworkManager`（有断连风险，需用户同意） |
| 合盖后叫不醒 | `systemctl is-enabled suspend.target` | 应为 `masked`；被改回先 mask 再重启 |
| 屏幕黑/花 | `/proc/cmdline` 有无 `nouveau.modeset=0` | 没有则改 GRUB + `update-grub` + 重启 |
| 内存告急 | `ps -eo rss,comm --sort=-rss \| head` | 先关用户浏览器，再停可选服务；**不要**动 `journald`/`ssh` |
| 日志不写 | `tmux display-message -p -t ai '#{pane_pipe}'` | 为 0 时重开 `tmux pipe-pane -o -t ai "$HOME/bin/ai-stamp.sh >> $HOME/ai-session.log"` |

## 9. 回滚索引

| 范围 | 方式 |
|---|---|
| 阶段0 全部优化 | `sudo bash ~/deploy/99-rollback-base.sh /root/fix-backup-20261221-070132` |
| 时区 | `sudo timedatectl set-timezone Etc/UTC` |
| xrdp | `sudo systemctl enable --now xrdp xrdp-sesman`（包仍在） |
| WiFi 省电 | 删 `/etc/NetworkManager/conf.d/99-wifi-powersave.conf` + `systemctl reload NetworkManager` |
| 索引器 | `systemctl --user unmask localsearch-3` |
| tmux 环境 | `tmux kill-session -t ai` + 删 `~/bin/ai-*.sh` + `crontab -l \| grep -v ai-log-rotate \| crontab -` |

备份目录：`/root/fix-backup-20261221-070132/`（含 `meta.env` 记改动前原值、`fstab.bak`）。

## 10. 待办与现状

- **已上线**：AdGuard Home（53/3000）、Tailscale（1.106.6）、Syncthing（22000/21027，文件夹 `kb` = `/data/kb`，receiveonly）、nftables 防火墙、unattended-upgrades（只放安全源）、`adg-guide.py`（8099 体检页）。
- **待重启**：内核 6.12.122 已装未生效；运行仍是 6.12.117。
- **待审批/待接线**：Tailscale subnet router 已宣告 `192.168.2.0/24` 并在控制台批准（`PrimaryRoutes` 已出现）；有线口 `enp2s0` 仍 DOWN。
- **纪律**：`~/bin` 之外不新增全局安装；所有新服务必须写回本文件第 2 节与第 9 节。
- 同步端：Syncthing 文件夹类型必须是 **receiveonly**，只收 `D:\Book` 的文本，不接二进制。

## 11. 远程接入与体检页（2026-12-21 上线）

| 项 | 值 |
|---|---|
| Tailscale 节点 | `debian-laptop` · `100.82.170.93` · 账号 `xyh0817code@gmail.com`；笔记本节点 `windows-xyh` · `100.81.132.95` |
| 子网路由 | 已 `--advertise-routes=192.168.2.0/24` 并在控制台批准；`PrimaryRoutes = ['192.168.2.0/24']` |
| 转发前置 | `net.ipv4.ip_forward=1`、`net.ipv6.conf.all.forwarding=1`（写在 `/etc/sysctl.d/99-tailscale.conf`）；nft `forward` 链放行 `tailscale0 ↔ {wlp3s0, enp2s0}` 双向 |
| 体检页 | `http://192.168.2.251:8099`（外网 `http://100.82.170.93:8099`），顶栏「体检」标签读 `/api/bootcheck`，数据源 `/data/backup/bootcheck-*.txt` |
| 开机自证 | `asus-bootcheck.service`（enabled），每次开机生成一份 19 项报告 |

三条血泪：

1. **重启只能由人执行。** 执行通道里的 Agent 被系统禁止发 `reboot`/`shutdown`，写脚本、改配置都可以，重启这一步必须交回用户（按电源键或在终端敲 `sudo reboot`）。
2. **防火墙漏 IPv6 会把 DNS 拖死。** 曾只放行 Tailscale 的 `fd7a:115c:a1e0::/48`，家里 `240e:` 前缀的设备查 53 端口要等 12 秒超时；放开源限制后降到 4–15 ms。家里 IPv6 前缀是动态的，**53 不要按源地址白名单**（机器在路由器 NAT 后，对外不可达）。
3. **同一条 2.4 GHz 空口会被大文件挤爆。** 传 2 GB 级同步时，同空口设备的 DNS 偶发 1251 ms、TCP 握手 1531 ms。要么错峰，要么给服务器插网线，要么按 [transfer.md](transfer.md) §6 限速。

