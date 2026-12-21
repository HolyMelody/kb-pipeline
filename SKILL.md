---
name: kb-pipeline
description: 知识库流水线：想把任何书、任何主题的资料变成能检索、能引用的 Markdown 库时读这个。取源（官网／书库／网页／公众号／论文／手头已有的 PDF）→ 判档（epub／PDF 文本层／扫描件）→ 解析或 OCR → 查重入库 → 同步到服务器 → 归入 Obsidian。不限学科也不限体裁：经济学、哲学、医学、技术手册、小说、政策文本都走同一条线。含两台机器的分工（Windows 本机做急件、老笔记本挂长任务跑 OCR）、面板上传通道、服务器成品回流、G0–G5 五关与每关的退回动作、已知死路清单、汇报模板。命令可直接复制，脚本都在 scripts/ 内自带。
---

# kb-pipeline：知识库流水线

**一句话**：不管你想读的是什么——一本绝版书、一份行业报告、一批论文、一个作者的博客、一堆扫描 PDF——都从这条线走：**取源 → 判档 → 解析/OCR → 查重入库 → 同步 → 归入 Obsidian**，最后落在同一个库里，用同一套方式检索。

学科不是约束。库里已经有经济、哲学、Linux 手册、中医、鲁迅、算法笔记、诊疗手册；再加什么都可以，规矩只有一套。

## 0. 先定入口：你这批东西从哪来

入口不同，前面几关不一样，**从 G2（判档）开始就完全一样**。

| 入口 | 典型情形 | 从哪一关起手 |
|---|---|---|
| **A 有明确书目** | "我要《竞争战略》""这几本一起下" | G0 立项 → G1 取源 |
| **B 手头已有文件** | 别人发来的 PDF、买来的 epub、旧的扫描件 | 直接 G2 判档（跳过取源） |
| **C 只有一个主题** | "我想把中医这块补齐""找几本讲复杂系统的" | 先列书目清单给用户过目，再走 A |
| **D 零散资料** | 网页、公众号、论文、视频转写 | G1 的 S3/S4 层，落盘后当 B 处理 |

B 和 D 是最常见的两种——用户丢一个 PDF 过来，或说"这篇你收一下"。**不要因为"不是正规书"就拒收**，只要它能变成可读文本、能归到一个专题，就该进库。

## 0.1 硬前提：外部程序一律"候选列表 + 探测"

外部可执行文件随时可能因为更新而从 PATH 消失。**不许把任何单一路径写死。**统一顺序：候选列表 → 探测取第一个存在的 → 全缺就降级继续、打印缺什么、写进汇报，绝不报错退出。

| 程序 | 候选路径（按序探测） |
|---|---|
| `zlib.exe` | `C:\Users\xyh\AppData\Local\Microsoft\WinGet\Packages\heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe\zlib.exe` → `Get-Command zlib.exe` → `%LOCALAPPDATA%\Microsoft\WinGet\Packages\*zlib*\zlib.exe`（通配） → `%USERPROFILE%\bin\zlib.exe` |
| `kensaku-cli.exe` | `E:\My_New\Sampan-Pro\kensaku-build\release-dist\kensaku\kensaku-cli.exe` → `…\target-msvc\release\kensaku-cli.exe` → `…\target-msvc\debug\kensaku-cli.exe` → `Get-Command kensaku-cli.exe` |
| `Sampan.exe` | `E:\My_New\Sampan-Pro\Sampan\build\release-0.79.0\light\Sampan.exe` → `…\build\stable-20261217\Sampan.exe` → `…\build\main-post-20261217\Sampan.exe` → `Get-Command Sampan.exe` |
| `ebook-convert.exe`（Calibre，azw3/mobi 必需） | `C:\Program Files\Calibre2\ebook-convert.exe` → `C:\Program Files (x86)\Calibre2\ebook-convert.exe` → `Get-Command ebook-convert` |
| `java.exe`（版面引擎必需） | `%JAVA_HOME%\bin\java.exe` → `E:\app\jdk21\bin\java.exe` → `C:\Program Files\Eclipse Adoptium\*\bin\java.exe` → `Get-Command java`；**全缺就降级 pymupdf，不装 Java 也能跑完流水线** |
| `curl_cffi`（反爬 HTTP 层） | `python -c "import curl_cffi"` 能过即用；缺则退 urllib，代价是 403 站点打不开 |
| Python | PATH 上的 `python` 先验一次 `-c "print(1)"`，有输出才算可用；再退 `C:\Users\xyh\AppData\Local\Programs\Python\Python313\python.exe`。**装了却缺 `Lib\encodings` 的解释器视为坏，直接跳过**，不要在坏解释器上装包 |

Python 侧库：`pymupdf`（`import pymupdf`，不是 `fitz`）、`ebooklib`、`lxml`、`zhconv`、`mobi`、`rapidocr_onnxruntime`、`onnxruntime`、`cv2`、`PIL`、`numpy`。**没有 `bs4`、`requests`**，抓网页一律 `urllib`。缺库只降级不硬装：缺 `ebooklib` 用 `zipfile+lxml` 手解 epub；缺 `mobi`/Calibre 就跳过 mobi/azw3 并记账。

代理：端口从注册表 `HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings` 的 `ProxyServer` 读（当前 `127.0.0.1:7890`），**不要写死别的端口**。命令行工具不走系统代理，Python/PowerShell 抓网要显式设 `HTTPS_PROXY`。

## 0.2 三十秒上手（只读，不改任何东西）

```powershell
pwsh -NoProfile -File "C:\Users\xyh\Doubao\skills\kb-pipeline\scripts\self-check.ps1"
```

它一次查五件事，缺什么只打印"缺"、永远 `exit 0`：依赖（python/库/外部程序）· 库（目录数、md 数、体积、台账）· 同步（`.stignore` 模式、receiveonly、Obsidian 库路径）· 服务器（只读 ssh 一行）· 代理。

开关：`-SkipServer`（不碰服务器）、`-Root D:\Book`（换库根）、`-Json`（机读输出）。

## 1. G0–G5 六关卡：每关都有"过不去的判定"和"退回动作"

**总纪律：一关没过不许进下一关；退回去只许退到上一关，不许跨关糊过去。**

### G0 立项：这本书／这批资料值不值得占一个目录

判断依据只有一条：**它的内容能不能支撑你要的用途**。

- 想**引用原文、做论证** → 要一手：亲笔、官方原发、全本、校注原典。
- 想**快速了解、摸底、对比** → 二手也可以：解读本、教科书、综述、通俗读物照样收，但 `_目录.md` 里必须标 `二手`，评级上限 A-。
- 长期偏好（用户的）：**一手文献、全集、校注原典优先，排斥解读本与通俗转述**。这决定"有得选时选哪个"，不是"没有一手就拒收"。

**不收的只有四种**：纯营销／软文、残缺到读不下去的、与库内已有内容实质重复的、明确违反版权只能私用的商业课程稿（这类标 `仅自用` 并留在 `_tmp`）。

- **退回动作**：不收就把"不收 + 理由"写进对应专题的 `_书目.md` 状态列（`不收·二手` / `不收·残缺`），**不要沉默丢弃**——下次有人问"这本为什么没有"，答案在文件里。

### G1 取源：先格式，后书名

第一步永远是限格式搜索，不许先搜 PDF：

```powershell
python scripts\zlib-get.py pick "书名" --limit 10      # 只搜不下，按甲档优先排序
python scripts\zlib-get.py get  "书名" --dir D:\Book\_tmp\econ   # 下最小份并当场判档
```

书名是最差的检索键：一个书名要搜四路——书名、作者名、原书名、ISBN、合集名。《罗念生全集》第一卷里装着《修辞学》，那本书的封面书名根本不出现在结果里，书却在里面。

来源按快慢走，不要跳层：

| 层 | 来源 | 特征 |
|---|---|---|
| S1 一手快取 | 官网 PDF、SEC 10-K、巨潮资讯、HKEXnews、政府/机构官网 | 最可靠，命名有规律 |
| S2 书库 | zlib（限格式）、Library Genesis、Gutenberg | 5–10 分钟一本 |
| S3 转载与文档站 | Bing HTML、搜狗微信、GitHub 仓库、语雀/飞书公开文档 | 中文语料主库，搜索引擎收录差 |
| S4 转写与重建 | 音视频转写、Wayback | 15 分钟以上，动手前先报耗时 |
| S5 报缺口 | 写清试过哪几层、每层结果、下次怎么补 | 只准说"这批里没有"，不准说"找不到" |

- **过不去的判定**：`exit 3`（未登录，需 `zlib login`）／连续三次换号换域名仍 `no file link`／结果里只有 PDF 扫描件。
- **退回动作**：按 §8 死路清单跳到下一层（官网 → SEC/巨潮/HKEX → IA → 官网中国站同路径）。全层空才进"待判清单"。**官方站被 Cloudflare 挡时换该品牌中国站同路径**，实测主站 403、`tesla.cn` 200 拿到同一份白皮书。

### G2 判档：抽字符数，定甲乙丙丁

`python scripts\extract.py --tier 文件` 输出字符数、中文字数、判档与理由。**中文正文不足 5 万字符即丙档**，没有例外。

- **过不去的判定**：判到丙（无文本层）或丁（需 OCR），而任务要的是"能读的正文"。
- **退回动作**：丙档先试**服务器 OCR 通道**（§3.1，机器闲着就能跑，不用等用户批准）；本机 OCR 才需要先报"页数 × 每页耗时 = 合计时长"。回 G1 换源仍然是首选。

### G3 解析：只做清洗，不改写

```powershell
python scripts\extract.py "书.epub" --out "D:\Book\_tmp\econ\out"    # 甲档 → md
python scripts\extract.py "年报.pdf" --out "…"                       # 乙档 PDF 文本层 → md
```

- **过不去的判定**：epub 的 zip 完整性或 `mimetype` 校验失败／解析后正文 < 5 万字符／`## 章节` 结构全丢（只剩一坨文字）。
- **退回动作**：zip 截断就删掉重下（最多三次，每次换号）→ 换源 → 降档并标明"结构缺失"。

### G4 入库：先查重，再落盘

```powershell
python scripts\ledger.py check "波特" "竞争战略"        # 归一化后按 (作者,书名) 查重
python scripts\ledger.py add "波特" "竞争战略" "D:\Book\money\_一手\迈克尔·波特·竞争战略" --chars 123456 --source epub --tier 甲
```

- **过不去的判定**：同一 `(作者,书名)` 已在册（31 组同书并列就是这么来的）／目录名撞车但其实是两本不同的书。
- **退回动作**：并列时保留字符数多的那份，另一份移入 `D:\Book\_tmp\dedupe\`，**原目录不动、不删**，等人工确认；不同书撞名则加限定词，不要覆盖。

### G5 验收：文件存在 ≠ 成功

```powershell
python scripts\verify.py "D:\Book\money\_一手\迈克尔·波特·竞争战略"
```

- **过不去的判定**：乱码率 > 2%／空文件／段落整篇黏连（无句末标点切分）／首尾年份缺失／混入"版权所有 侵权必究"、客服热线、下载站水印。
- **退回动作**：回 G3 重解析补清洗；OCR 件必须在 md 首行加标记（见 §2），不许与原生文本混放而不标记。

## 2. 四档取件判据

| 档 | 形态 | 判据 | 处置 |
|---|---|---|---|
| **甲** | epub / azw3 / mobi | 几百 KB–几 MB，原生文字层 | 直接作底本，抽正文 md |
| **乙** | PDF 且有文本层 | 抽取中文 > 5 万字符 | 可作底本；引文回源对页 |
| **丙** | PDF 扫描件 | 抽字符数 0；中文 PDF > 20 MB 基本是它 | 不作底本，留页图校勘；**先试服务器 OCR** |
| **丁** | 需专用 OCR 的疑难件 | 甲乙丙全空 | 先报耗时；默认只 OCR 需要的章 |

丙与丁的差别是"在哪里 OCR"：丙走服务器常驻流水线（§3.1，无感），丁是本机逐页精细跑（§3.2，要算时长）。`quality`/`q5.0` 是扫描清晰度，不是文本层，不得当判据；大 PDF 往往是同一批扫描图存得更大，不要删小的去下大的。

乙档还有一次引擎选择：**纯单栏英文用 `pymupdf`（0.34 秒/114 页），多栏、带表格、要页内定位就用版面引擎（29.5 秒/114 页，顺带产出 bbox JSON）**。判据见 [references/convert.md](references/convert.md) §1.5，命令是 `python scripts\pdf2md.py 文件.pdf --out 目录 --json`。

**OCR 产物强制 frontmatter（缺一行就不算入库）**：

```yaml
---
ocr: true
qa: 未校对
source: scan-pdf
pages: 320
engine: tesseract-5.5.0
date: 2026-07-01
---
```

`ocr: true / qa: 未校对 / source: scan-pdf` 是给后续检索与引用的红灯：带这三个字段的文本，人名、地名、数字、年份必须回原页核对后才能引用。**绝不与原生文本混放而不标记**，也绝不把 OCR 稿当定稿。

## 3. 两台机器：本机做急件，老笔记本挂长任务

| 场景 | 在哪跑 | 理由 |
|---|---|---|
| 1–3 本急件、要当场看判档结果 | **Windows 本机** | 省一次传输往返，下完立刻判档、立刻入库 |
| ≥20 本、批量解析、批量 OCR、批量重抓、整本扫描件 | **老笔记本** `xyh@192.168.2.251`（内网）／`100.82.170.93`（Tailscale） | 机器闲着，不占本机；2 核 4 线程、3.7G 内存，正好当长任务机 |

实测口径：**网络不是瓶颈**——本机取件实测 5.4 MB/s，一本 3 MB 的 epub 秒级落盘；**CPU 才是瓶颈**——解析、清洗、OCR 全在单核上排队，批量挂夜才划得来。

单本不要上老电脑：`scp` 往返 + 等队列的时间比本机直接跑还长。整批不要在本机跑：会占满单核，代理与编辑器一起卡。

### 3.1 服务器 OCR 通道（常驻，投文件就自动跑）

老笔记本上有一条**一直在跑的**流水线，不用登录、不用起命令：

```bash
# 手机或电脑上传（面板）：http://192.168.2.251:8099 → 知识库 → 传一个 PDF 上去 → 输服务器密码
# 或者直接 scp
scp 本地.pdf xyh@192.168.2.251:/data/books/inbox/
```

它每 2 分钟扫一次 `inbox`，规则：

1. 前 3 页去空白后 ≥ 80 字符 → **有文字层**，走 `pdftotext` 直取（快）
2. 否则 → **扫描件**，`pdftoppm` 渲染 200 DPI 灰度 → `tesseract -l chi_sim+eng --psm 3`
3. 成品写到 `/data/books/out/<原名>.md`，原件移 `done`，失败进 `fail`
4. 进度写 `/data/books/state.json`，面板「知识库」页实时显示

实测：**一页 1.3 秒**（含渲染），一本 300 页约 6–7 分钟。定时器是 `ocr-worker.timer`（`OnUnitActiveSec=2min`），服务 `Nice=10` + `IOSchedulingClass=idle`，所以不抢上网。

| 位置 | 作用 |
|---|---|
| `/data/books/inbox` | 投递口，放进去就会被处理 |
| `/data/books/out` | 成品 md |
| `/data/books/done` | 原件归档（处理后移过来） |
| `/data/books/fail` | 出错件，附原因 |
| `/data/ocr-tmp` | 渲染临时页，可随时清 |

需要手动催一次：`sudo systemctl start ocr-worker.service`（已进 sudo 白名单）。

### 3.2 本机精细 OCR

需要按章挑页、或要 `rapidocr` 那种带坐标的输出时用：

```powershell
python scripts\ocr-one.py "扫描件.pdf" --out "D:\Book\_tmp\ocr" --pages 1-40
```

`remote-batch.sh` 是把整批丢给老电脑用 `systemd-run` 限额跑的旧路径（CPU 60%、内存 1.5G）。**自 §3.1 上线后，批量优先走面板/inbox 通道**，只有在需要自定义参数时才回来用它。

老电脑的全部事实、硬禁忌、tmux 执行规范见 [references/server.md](references/server.md)。

## 4. 成品回流：服务器 → 本机 → 归入 Obsidian

这是整条线最容易断的一环，单独写清楚。

**为什么会断**：Syncthing 只同步 `D:\Book` → `/data/kb`（单向，服务器只收），而服务器 OCR 成品在 `/data/books/out`，**不在同步范围**。所以成品不会自己飞回本机。

**回收（一条命令）**：

```powershell
# 建一次就行
New-Item -ItemType Directory -Force "D:\Book\_incoming" | Out-Null

# 每次收成品
scp -r xyh@192.168.2.251:/data/books/out/* "D:\Book\_incoming\"
```

`_incoming` 要写进 `.stignore`（`_incoming/`），它是**待归档区**，不是库的一部分——直接同步过去会让服务器上也出现一堆没归类的半成品。

**归档三步**（对 `_incoming` 里每一份）：

1. **补 frontmatter**：服务器产出只有正文，入库前加 `ocr: true / qa: 未校对 / source: scan-pdf / pages: N`。
2. **定专题**：问一句"这份归哪个专题"——不是问用户，是从内容判断，然后按 §5 命名落进对应目录。判不准就先放 `_tmp\待定\`，在汇报里列出来。
3. **写 `_目录.md`**：作者 · 体裁 · 来源文件 · 篇幅 · 章节数 · 评级 · 判据 · 读法。评级里 `可机读性` 一栏 OCR 件只能是 B 或以下。

**进 Obsidian**：库根就是 Obsidian vault（`self-check.ps1` 会报出实际路径）。归好类就自动可见，不需要"导入"。要能被 Dataview 查到，frontmatter 必须规范（§7）。

想让它全自动（不做手工回收），加一个 Syncthing folder：服务器 `/data/books/out` 作 **sendonly**、本机 `D:\Book\_incoming` 作 **receiveonly**。**但这一步会动两端 config，务必先备份 `config.xml` 再改，且改完必须核对现有 `kb` folder 没被顺带改坏。** 没把握就用上面的 scp，一分钟的事。

## 5. 库规范

**命名三类（不得混用）**：

- 书：`作者·书名`，如 `迈克尔·波特·竞争战略`
- 机构文献：`机构·载体`，如 `腾讯控股·主席报告`、`Meta·10-K 年报`
- 官方文本：`机构·文献名`，如 `中国人民银行·货币政策执行报告`

**专题目录**是库的一级结构，名字用简短的领域词（`money`、`history`、`medicine`、`linux`、`nixiaxia`、`resolution` 这类），**不要按"一手/二手"分一级**——那是目录内部的子层。

**目录内文件**：一本书一个 md，文件名即书名；机构文献一年一个 md（`2024 致股东信.md`）；每个目录必须有 `_目录.md`；正文第一行 `# 书名`，章节一律 `## 章节名`，段间空行，不留页眉页脚、出版社版权页、下载站水印。

**`_目录.md` 冻结字段（顺序固定，只许填不许增删改名）**：作者 · 体裁 · 来源文件 · 篇幅（字符数＋中文字数）· 章节数或篇数 · 评级 · 判据 · 读法 · 篇目表。作者字段一律取目录名，**不要信 `_目录.md` 里被 `·` 截断的旧值**。

**评级** `A / A- / B+ / B / B-`，三条判据缺一降级：来源权威性（官方原发 > 平台转载 > 二手整理）、完整性（全本 > 选段 > 残卷）、可机读性（原生文字层 > 文本层 PDF > OCR）。评级与判据必须来自实测，没跑就写"未评"。

**去重铁律**：只认 `(作者, 书名)` 归一化后的键，**永不认文件名**——120 个公司文献目录里《20XX 致股东信.md》高度同名，按文件名判重已整片删错三次（共 9 个目录）。归一化含：去空白与标点、全半角统一、繁简统一、去掉括号内"珍藏版/修订版/套装"、英文字母小写。

**入库台账** `D:\Book\_入库台账.md`：一行一本，字段固定 `作者 | 书名 | 目录 | 字符数 | 来源 | 档位 | 日期`。新增与合并都走 `scripts\ledger.py`，手改容易漏。

详细规范、评级实例、目录骨架见 [references/library.md](references/library.md)。

## 6. 同步边界：只同步文本，不同步原件

| 项 | 规则 |
|---|---|
| 同步范围 | **只有库根的文本**（`.md` 与配置） |
| 必须排除 | `_tmp`、`_incoming`、`Temp`、`.work*`、`node_modules`、`.git`、`*.pdf`、`*.epub`、`*.azw3`、`*.mobi`、`*.zip`、`*~`、`~$*`、`**/.workbuddy`、`**/_build`、`*.lnk` |
| 老电脑端文件夹类型 | **receiveonly**（只收不发，防老机器回写污染主库） |
| 二进制原件 | 走 `/data/books` 独立通道，**不塞进 Syncthing** |
| 冲突处理 | 以本机为准；出现 `.sync-conflict-*` 立即人工合并，不许自动取舍 |

把 PDF 原件塞进同步，一次就能把 649 MB 撑到十几 GB、还让 receiveonly 端反复重传。排除规则落在库根 `.stignore`，改库根或加新目录后 `self-check.ps1` 会核对这几条还在不在。

三条硬约束（2026-12-21 实测）：

- **任意层级匹配必须写 `**/`**：`_build` 只命中库根，`**/_build` 才命中 `resolution\_build`；改完 `.stignore` 必须触发重扫（`POST /rest/db/scan?folder=kb`），否则旧索引生效前仍按老规则传。
- **缺口只在接收端可见**：本机（发送端）的 `needBytes` 恒为 0，真相在服务器 `http://127.0.0.1:8384/rest/db/status?folder=kb`。
- **Syncthing 不适合首次搬大库**：碎文件下实测 0.55 MB/s，同一条链路 SSH 单流 8.88 MB/s。首次播种走 tar 直传，见 [references/transfer.md](references/transfer.md)。

## 7. 检索三层：谁管文件名、谁管正文、谁管元数据

| 我要找什么 | 用哪一层 | 命令 |
|---|---|---|
| 我知道文件/文件夹叫什么，甚至只记得一个字 | **Light（Sampan）**，全盘文件名秒搜，拼音、通配、简繁互查 | `Sampan.exe --cli 报告 --limit 10` |
| 我只记得里面写过某句话／要搜 PDF 与多文件正文 | **Kensaku**，文件名＋正文 BM25 | `kensaku-cli.exe search "纳什均衡" --json --limit 10` |
| 我要按年份／体裁／评级／字符数成批取，或做时间序列 | **Dataview**（Obsidian 查 frontmatter 与目录） | 见下方查询 |

```dataview
TABLE year, grade, chars FROM "money/_一手" WHERE type = "official" SORT year DESC
```

一句话决策：**知道名字用 Light，记得内容用 Kensaku，按属性成批取用 Dataview。** Light 不带 OCR 与 pdfium，扫描件与图片文字它搜不到；Kensaku 的 OCR 默认关、语义模型默认不带神经层，这两条是"搜不到"最常见的原因，先查 `state --json` 的 `health` 再怀疑语料。

## 8. 已知死路（不要重试）

**取源类**

- **archive.org**：近三十年版权商业书全是借阅本（`access-restricted-item=true`），无可下载文本；能下的只有手册、外语书、法院判决一类无关件。
- **zlib 只余扫描 PDF 或源文件损坏**：《中国的奇迹》《中国改革做对的和没做的》《见证失衡》《A Financial History of Western Europe》《The HP Way》；《疯狂、恐慌与崩盘》《硅谷之谜》重下三次仍截断；《今天与明天》只有法文版。
- **zlib 无 epub 或误配**：《Nuts!》《Swoosh》《Tata》(Witzel)《Robert Bosch》《Food Inc》《硅谷百年史》《海上帝国》《一杯咖啡的全球史》《张化桥》《博世百年》《李健熙》。
- **官网 Cloudflare 403**：雀巢、联合利华、BHP（裸请求一律拒绝）。**2026-12-21 复测**：BHP 换 chrome TLS 指纹即可 200，联合利华两者皆通，只有雀巢仍 403——先 `python scripts\fetch.py URL --status` 分诊，别照旧清单跳。
- **ASML** 年报页 JS 渲染（HTML 里没有 PDF 链接）；**大众** `volkswagengroup.com` SSL 握手失败；**IMF WEO** 对裸请求 403；**BIS 年报** `ar20XXe.pdf` 返回伪装成 PDF 的 HTML。

**网络与反爬类**

- `raw.githubusercontent.com` 本网 000（走 `git clone`，别走 raw）；`pmc.ncbi` HEAD 200 但 GET TLS EOF；`europepmc` 403；`biorxiv` 基本全挡。学术库优先找预印本镜像或存档。
- `codeload.github.com/.../zip/refs/heads/main` 404 时先探分支名（`-I` 看 200/404），常见是 `master`。
- Gitee 搜索页是 JS 壳（849 字节），脚本抓不到，只能开浏览器。
- 内置搜索对 `site:` 基本无效；改用 Bing HTML（`b_algo` 块）或搜狗微信；搜狗会出验证码，需人工过一次。
- 公众号原文删除后无完整原文，只能靠较早的第三方镜像。
- 代理整段掉线：所有境外 HTTPS 报 `SSL: UNEXPECTED_EOF_WHILE_READING`。**这是提醒用户切节点，不是重试理由**，重试只会全部失败。

**zlib 报错分诊（别把"取不到链接"当成"这本书没有"）**

| 报错 | 真含义 | 处置 |
|---|---|---|
| `EAPI returned no file link` | 当前账号拿不到这条书的链接 | **换号**，域名与 ID 不动，重下 |
| `network request failed / timed out` | 该域名此刻不通 | 换域名 |
| `exit 4` 但 `profile` 仍有额度 | 域名或匿名搜索受限 | 先换域名，再看 `profile` |
| `exit 3` | 未登录 | `zlib login` 一次 |
| 大文件（>25 MB）反复断流 | 传输层 | 单线程、换域名、成功后核对 `size` |

纪律：**同一 ID 连续失败两次，先换号再换域名**。账号因素是 zlib 侧最常见的假阴性。

号池为空时先查 `C:\Users\xyh\.config\zlib\` 是否整个没了——目录缺失会让 `session.json` 一起消失，表现为"所有账号都没登录"，不是号被封。重建：

```powershell
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Source "账号源.txt" -Mode init   # 逐号登录
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Mode report                      # 查真实剩余
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Mode next                        # 额度 0 时切号
```

四条纪律：**密码只由脚本从源文件读入**，不进命令行、不进文档、不进日志；源文件里缺 `@` 的地址直接跳过并列出，不猜补；`-Delay 4` 必带，否则被限流成"网络/未知"；下载前先 `report` 查额度，0 次再 `next`。

**库内类**

- `_tmp` 里的 PDF 原件、音频缓存、旧 epub 池是中间物，未逐份验证，**不许当正文取用**。
- `_目录.md` 是说明文件，不是正文，不许当语料入库。
- `_incoming` 是待归档区，**没补 frontmatter、没定专题之前不算入库**。

## 9. 汇报模板（每轮结束必填）

```text
本轮 : 专题 400 → 402（+2）· 字符 197,016,788 → 198,340,000（+1,323,212）
档位 : 甲 n / 乙 n / 丙 n / 丁 n
新增 : 作者·书名（档位｜字符数｜来源层）
失败 : 名称 — 原因类（源缺失／格式不合格／误配／网络）— 下一次怎么补
待定 : 已落 _incoming 但拿不准归哪个专题的，列出来问一句
删除 : 目录或文件 — 理由 — 恢复手段（EDGAR/官网重抓）
自洽 : 开工数 + 新增 = 收尾数（对不上先查重复副本，不许直接报）
```

四条铁规：**没跑就说没跑**；字符数、年份、评级一律实测；删了什么必须交代理由与恢复手段；用户在意"能不能取回原文"，过程的艰辛只写会改变判断的部分。

## 10. 脚本清单（都在 `scripts\`，各自可直接跑）

| 脚本 | 用途 |
|---|---|
| `self-check.ps1` | 三十秒只读体检：依赖／库／同步／服务器／代理 |
| `zlib-pool.ps1` | 号池扫描（默认 `-Delay 4` 防限流），汇总全池剩余；无快照则降级单账号 |
| `zlib-get.py` | 取件闸门：限格式搜索 → 下最小份 → 验 zip/mimetype → 当场判甲/乙/丙 |
| `extract.py` | 解析：epub/azw3/mobi → md，PDF 文本层 → md；`--tier` 只判档不下手 |
| `ledger.py` | `(作者,书名)` 归一化去重、目录名冲突检查、台账追加、`backfill` 用现有库回填台账 |
| `verify.py` | 落地验真：字符数／乱码率／空文件／水印残留／结构完整性 |
| `ocr-one.py` | 本机精细 OCR 单本：逐页渲染 → 分页分流 → 识别 → 带 frontmatter 出 md |
| `remote-batch.sh` | 老电脑端批处理（`systemd-run` 限 CPU 60%、内存 1.5G） |
| `pdf2md.py` | PDF→md 双引擎：版面引擎（标题/表格/bbox）优先，缺 Java 自动降级 pymupdf |
| `fetch.py` | 抓网页/附件：curl_cffi 指纹伪装打头、urllib 兜底、`--status` 分诊 403 |

换新电脑照 [references/portable.md](references/portable.md) 的 30 分钟清单走；解析与 OCR 细节在 [references/convert.md](references/convert.md)，取源细节在 [references/fetch.md](references/fetch.md)，大库搬运在 [references/transfer.md](references/transfer.md)。

## 11. 增强件：有则更快，无则照跑

| 件 | 装上得到什么 | 缺了怎么办 |
|---|---|---|
| JDK + `opendataloader-pdf` | 版面/表格/标题层级 + 带 bbox 的 JSON（114 页 29.5 秒） | 降级 `pymupdf` 纯文本（0.34 秒），丢结构与页内定位，流水线照跑 |
| `curl_cffi` | TLS 指纹伪装，BHP 这类 403 站变 200 | 退 `urllib`，403 站点直接判"需浏览器会话" |
| `scrapling`（含 patchright 内核） | 隐身浏览器过 JS/云锁校验 | **默认不装**，依赖数百 MB 内核；只在必须过云锁时临时接 |
| `rapidocr-onnxruntime` | 本机精细 OCR 出字 | 走服务器 `tesseract` 通道，标 `engine: tesseract-5.5.0` |
| Ontology Anything（Rust） | 每条事实带出处的知识图谱 | 不做图谱，检索仍靠 Light / Kensaku / Dataview 三层 |

四条纪律：每件都**可选**且缺了只降级不改流程；新增一件就同时写进自检项与汇报；任何"AI 混合模式/模型服务"默认关；任何抓取先 `--status` 分诊再决定要不要动浏览器。
