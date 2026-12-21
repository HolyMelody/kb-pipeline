# 大库搬运：首次播种、Syncthing 调优、tar 直传

适用场景：书库第一次推给老电脑、书库体积突然膨胀、Syncthing 显示"在传"但速度只有几百 KB/s。

## 1. 先分诊：慢在哪一段

| 现象 | 判据 | 结论 |
|---|---|---|
| Syncthing 界面显示 syncing，但速率长期 < 1 MB/s | 同一网络下 `ssh 目标 'cat > /tmp/x' < 300MB样本` 能跑到 6–9 MB/s | 不是网络，是碎文件协商开销 |
| 待传队列里出现 `_build/`、`.workbuddy/`、`Code Cache`、`Extensions` | 路径含浏览器用户数据目录特征 | 同步范围错了，先加排除，再谈速度 |
| `iw dev wlan0 link` 报 rx 1.0 MBit/s 但 curl 能到 6 MB/s | Realtek RTL8723BE 一类老卡 | 驱动上报失真，不是真瓶颈 |

2026-12-21 实测口径（同一个 2.4 GHz 空口）：

| 通道 | 速率 | 说明 |
|---|---|---|
| Syncthing 推 3.9 GB 文本库 | **0.55 MB/s** | 31k+ 文件，72.7% 小于 100 KB |
| `ssh 'cat > file'` 单流 300 MB | **8.88 MB/s ≈ 71 Mbps** | 同一链路，纯大流 |
| 老电脑 curl 下载（清华源） | **6.26 MB/s** | 空口真实上限 |

结论：**碎文件把 Syncthing 拖死，不是带宽不够。** 先减文件数，再谈传输方式。

## 2. `.stignore` 的两条硬规则

1. **不加前缀只匹配根目录。** 写 `_build` 只能命中 `D:\Book\_build`，命中不了 `resolution\_build`；要任意层级必须写 `**/_build`。
2. **改完必须重扫**：`POST /rest/db/scan?folder=kb`，或暂停→恢复文件夹。只改文件不重扫，旧索引仍然按老规则传。

现行排除清单（`D:\Book\.stignore`，2026-12-21）：

```
_tmp
Temp
.work
.work_*
node_modules
.git
**/.workbuddy
**/_build
*.pdf
*.epub
*.azw3
*.mobi
*.zip
*.lnk
.obsidian/workspace.json
.obsidian/workspace-mobile.json
.obsidian/cache
.trash
.DS_Store
Thumbs.db
*.tmp
*.swp
*~
~$*
```

`**/.workbuddy` 与 `**/_build` 是 2026-12-21 补的：前者是抓取工具的 UUID 命名 HTML 缓存，后者是 Edge 的 `Default/Extensions`、`Code Cache`。这两类加起来 2.3 GB、2 万个文件，占当时待传量的 95%。

## 3. 诊断口径：need 队列只在接收端存在

**发送端（本机，sendreceive）的 `needBytes` 永远是 0**，它不缺东西；缺口在 receiveonly 端。查错方向会直接得出"已经同步完了"的假结论。

```bash
# 老电脑侧（127.0.0.1:8384，apikey 在 ~/.local/state/syncthing/config.xml）
KEY=$(grep -oP '<apikey>\K[^<]+' ~/.local/state/syncthing/config.xml)
curl -s -H "X-API-Key: $KEY" 'http://127.0.0.1:8384/rest/db/status?folder=kb'
# 关键字段：state / globalFiles / localFiles / needFiles / needBytes
```

按目录归类看"缺的是什么"，比看总量有用：

```bash
curl -s -H "X-API-Key: $KEY" \
 'http://127.0.0.1:8384/rest/db/need?folder=kb&page=1&perpage=2000' \
 | python3 -c "import json,sys,collections; d=json.load(sys.stdin); \
   n=[i['name'] for k in ('progress','queued','rest') for i in d.get(k,[])]; \
   print(len(n)); print(collections.Counter(x.split('/')[0] for x in n).most_common(5))"
```

## 4. 验收标准

同时满足才算同步完：

- 接收端 `state = idle`
- `globalFiles == localFiles`
- `needFiles = 0` 且 `needBytes = 0`
- 接收端 `du -sh /data/kb` 与发送端被同步部分体积量级相符（原件已被排除，不能拿 26.7 GB 直接对比）

## 5. tar 播种：只在"首次搬几十 GB"时用

Syncthing 适合增量，不适合首次搬运碎文件海。首次播种走直传：

```bash
# 1) 发送端打包（不压缩：PDF/EPUB 已压缩，gzip 只烧 CPU）
cd /d/Book && tar -cf /e/tmp/kb-seed.tar --exclude='_tmp' --exclude='Temp' --exclude='*.pdf' .

# 2) 单流推送（比 scp 少一次落盘）
ssh xyh@192.168.2.251 'cat > /data/kb-seed.tar' < /e/tmp/kb-seed.tar

# 3) 接收端解包到同步目录根
ssh xyh@192.168.2.251 'tar -xf /data/kb-seed.tar -C /data/kb'

# 4) 让 Syncthing 认领：本机触发重扫，它按 size+mtime 先判、hash 兜底，只补真差异
curl -s -H "X-API-Key: $KEY" -X POST 'http://127.0.0.1:8384/rest/db/scan?folder=kb'
```

要点：

- **用 tar 不用 zip。** zip 单卷 4 GB 上限（26 GB 要切 7 卷），Windows 打的 zip 文件名是 GBK，Linux 解压成乱码；tar 保留相对路径、mtime、UTF-8 中文名。
- 解包必须先做（再重扫）。顺序反了会按旧索引把缺的文件重传一遍。
- 播种期间把 Syncthing 文件夹 `paused: true`，完成后再恢复，避免边传边写同一文件。
- 千兆有线（`enp2s0`）下这套流程 26 GB 约 5 分钟；2.4 GHz 无线上限约 8.9 MB/s。

## 6. 限速：只在"和别的设备抢同一条空口"时用

- 限速字段是文件夹级 `maxSendKbps`（0 = 不限）。它只改变完成时间，不影响完整性、增量判断、断点续传。
- 家庭单 AP 场景下不限速会把 2.4 GHz 空口吃满，同一空口上的手机、DNS 查询跟着抖（实测 DNS 偶发 1251 ms、TCP 握手 1531 ms）。
- 建议值 2000（= 2 MB/s）：1.8 GB 缺口约 15 分钟，仍给其他设备留余量。

## 7. 回滚

| 改动 | 回滚 |
|---|---|
| `.stignore` 追加排除 | `D:\Book\.stignore.bak-20261221` 覆盖回去，再触发一次重扫 |
| 文件夹暂停 | `PATCH /rest/config/folders/kb {"paused": false}` |
| 限速 | `PATCH /rest/config/folders/kb {"maxSendKbps": 0}` |
| tar 播种 | 删 `/data/kb-seed.tar`；误覆盖的文件从 `D:\Book` 重新推 |
