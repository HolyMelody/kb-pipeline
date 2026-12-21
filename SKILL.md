---
name: kb-pipeline
description: 一手商业语料库的取源—判档—解析—OCR—入库—同步—检索全流水线，自包含、不依赖其它 skill。含：四档取件判据（甲 epub/乙 PDF 文本层/丙 扫描件/丁 OCR）、G0–G5 五关卡与每关退回动作、PDF 双引擎（pymupdf 纯文本 / OpenDataLoader 版面表格 + bbox 溯源）、curl_cffi 反爬取源、zlib 14 号池管理、库命名与 `_目录.md` 冻结字段、(作者,书名) 去重铁律与入库台账、三层检索分工（文件名/正文/元数据）、Syncthing 同步边界（`.stignore` 的 `**/` 前缀、接收端 need 口径）与首次播种（tar 直传实测 8.9 MB/s）、已知死路清单、汇报模板。要下书、判档、拆书、OCR、入库、查重、定位语料、配 Obsidian、同步慢或要搬整个库、换新电脑重建时读本文件；命令可直接复制，脚本都在 scripts/ 内自带。
---

# kb-pipeline：一手语料库流水线

一座 649 MB、6,128 个 md、400 个专题目录的一手文本库，从取源到能被 AI 检索的全过程。下文命令均可直接复制；脚本互相独立，只依赖系统里的外部程序。

## 0. 硬前提：外部程序一律"候选列表 + Test-Path 探测"

外部可执行文件随时可能因为更新而从 PATH 消失。**不许把任何单一路径写死。**统一顺序：候选列表 → `Test-Path` 取第一个存在的 → 全缺就降级继续、打印缺什么、写进汇报，绝不报错退出。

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

## 1. 三十秒上手（只读，不改任何东西）

```powershell
pwsh -NoProfile -File "C:\Users\xyh\Doubao\skills\kb-pipeline\scripts\self-check.ps1"
```

它一次查五件事，缺什么只打印"缺"、永远 `exit 0`：依赖（python/库/外部程序）· 库（目录数、md 数、体积、台账）· 同步（`.stignore` 模式、receiveonly、Obsidian 库路径）· 服务器（只读 ssh 一行）· 代理。

开关：`-SkipServer`（不碰服务器）、`-Root D:\Book`（换库根）、`-Json`（机读输出）。

## 1.1 号池为空，八成不是账号失效，是配置目录整个没了

`zlib profile` 报 `exit 3`（not logged in）而账号明明登录过，先查这一条：`C:\Users\xyh\.config\zlib\` 是否还存在。这个目录一旦缺失，`session.json` 跟着消失，所有账号就"看起来没登录"——号池为空就是这个原因，不是号被封。

| 位置 | 内容 |
|---|---|
| `%USERPROFILE%\.config\zlib\session.json` | **只有 `cookies`/`domain`/`mode` 三个字段，不含 email**，认不出是谁 |
| `…\config.json`、`.env` | 域名、模式、环境变量 |
| `…\accounts\<slug>.json` | 每个号一份会话快照，这才是"号池" |
| `…\accounts\<slug>.meta.json` | 每号额度与 `date`，**跨日即 stale** |
| `…\current.json` | 当前在用哪个号（session.json 认不出邮箱，靠它） |
| `…\quota-ledger.jsonl` | 登录流水，一行一次 |

重建和日常都用同一个脚本：

```powershell
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Source "账号源.txt" -Mode init   # 逐号登录、写快照与 meta
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Mode report                      # 取真实剩余，别信旧快照
pwsh -NoProfile -File scripts\zlib-pool.ps1 -Mode next                        # 额度 0 时切下一个号
```

四条纪律：**密码只由脚本从源文件读入**，不进命令行、不进文档、不进日志；源文件里缺 `@` 的地址直接跳过并列出，不猜补；`-Delay 4` 必带，否则被限流成"网络/未知"；下载前先 `report` 查额度，0 次再 `next`。当日实测：12 号在池、全池 120 次（`2026-12-21`，次日会重置）。

## 2. G0–G5 五关卡：每关都有"过不去的判定"和"退回动作"

**总纪律：一关没过不许进下一关；退回去只许退到上一关，不许跨关糊过去。**

### G0 立项：这本书配不配进库

判据是"一手"：亲笔自传、致股东信、年报、招股书、官方政策文本、本人博客访谈。排斥解读本、他人评传、教科书、他人序。

- **过不去的判定**：全文只有二手转述／整理者第一人称（"笔者""我们可以看到""本文将"）／主体是他人的解读。
- **退回动作**：不下载。把"不收 + 理由"写进 `money\_经济学书目.md` 的状态列（`不收·二手`），不要沉默丢弃。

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
| S1 一手快取 | 官网 PDF、SEC 10-K、巨潮资讯、HKEXnews | 最可靠，命名有规律 |
| S2 书库 | zlib（限格式）、Library Genesis、Gutenberg | 5–10 分钟一本 |
| S3 转载与文档站 | Bing HTML、搜狗微信、GitHub 仓库、语雀/飞书公开文档 | 中文语料主库，搜索引擎收录差 |
| S4 转写与重建 | 音视频转写、Wayback | 15 分钟以上，动手前先报耗时 |
| S5 报缺口 | 写清试过哪几层、每层结果、下次怎么补 | 只准说"这批里没有"，不准说"找不到" |

- **过不去的判定**：`exit 3`（未登录，需 `zlib login`）／连续三次换号换域名仍 `no file link`／结果里只有 PDF 扫描件。
- **退回动作**：按 §8 死路清单跳到下一层（官网 → SEC/巨潮/HKEX → IA → 官网中国站同路径）。全层空才进"待判清单"。**官方站被 Cloudflare 挡时换该品牌中国站同路径**，实测主站 403、`tesla.cn` 200 拿到同一份白皮书。

### G2 判档：抽字符数，定甲乙丙丁

`python scripts\extract.py --tier 文件` 输出字符数、中文字数、判档与理由。**中文正文不足 5 万字符即丙档**，没有例外。

- **过不去的判定**：判到丙（无文本层）或丁（需 OCR），而任务要的是"能读的正文"。
- **退回动作**：丙档只留页图校勘，**不进底本目录、不许自动 OCR**；回 G1 换源。确要丁档，先报"页数 × 每页耗时 = 合计时长"并等一句"可以"。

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
- **退回动作**：回 G3 重解析补清洗；OCR 件必须在 md 首行加标记（见 §3），不许与原生文本混放而不标记。

## 3. 四档取件判据与 OCR 启动条件

| 档 | 形态 | 判据 | 处置 |
|---|---|---|---|
| **甲** | epub / azw3 / mobi | 几百 KB–几 MB，原生文字层 | 直接作底本，抽正文 md |
| **乙** | PDF 且有文本层 | 抽取中文 > 5 万字符 | 可作底本；引文回源对页 |
| **丙** | PDF 扫描件 | 抽字符数 0；中文 PDF > 20 MB 基本是它 | **不作底本**，留页图校勘；进"待判清单" |
| **丁** | OCR | 甲乙丙全空，且用户点名批准 | 先报耗时；默认只 OCR 需要的章 |

丙与丁之间不是一步之差，是一道门：**丙可以下（留校勘），丁必须用户开口。**`quality`/`q5.0` 是扫描清晰度，不是文本层，不得当判据；大 PDF 往往是同一批扫描图存得更大，不要删小的去下大的。

乙档还有一次引擎选择：**纯单栏英文用 `pymupdf`（0.34 秒/114 页），多栏、带表格、要页内定位就用版面引擎（29.5 秒/114 页，顺带产出 bbox JSON）**。判据见 [references/convert.md](references/convert.md) §1.5，命令是 `python scripts\pdf2md.py 文件.pdf --out 目录 --json`。

**丁档产物强制 frontmatter（缺一行就不算入库）**：

```yaml
---
ocr: true
qa: 未校对
source: scan-pdf
pages: 320
engine: rapidocr-onnxruntime
date: 2026-07-01
---
```

`ocr: true / qa: 未校对 / source: scan-pdf` 是给后续检索与引用的红灯：带这三个字段的文本，人名、地名、数字、年份必须回原页核对后才能引用。**绝不与原生文本混放而不标记**，也绝不把 OCR 稿当定稿。

## 4. 执行位置：本机跑急件，老电脑挂夜跑批量

| 场景 | 在哪跑 | 理由 |
|---|---|---|
| 1–3 本急件、要当场看判档结果 | **Windows 本机** | 省一次传输往返，下完立刻判档、立刻入库 |
| ≥20 本、批量解析、批量 OCR、批量重抓 | **老电脑** `xyh@192.168.2.251`，`systemd-run` 限 **CPU 60%**、**内存 1.5G** | 机器闲着，不占本机；限额防止 4G 内存被挤爆 |

实测口径：**网络不是瓶颈**——本机取件实测 5.4 MB/s，一本 3 MB 的 epub 秒级落盘；**CPU 才是瓶颈**——解析、清洗、OCR 全在单核上排队，批量挂夜才划得来。老电脑只有 2 核 4 线程、3.7G 可用内存，故必须限额，且一次只跑一个批。

单本不要上老电脑：`scp` 往返 + 等队列的时间比本机直接跑还长。整批不要在本机跑：会占满单核，代理与编辑器一起卡。

老电脑的全部事实、硬禁忌、tmux 执行规范见 [references/server.md](references/server.md)。

## 5. 库规范

**命名三类（不得混用）**：

- 书：`作者·书名`，如 `迈克尔·波特·竞争战略`
- 公司文献：`公司·载体`，如 `腾讯控股·主席报告`、`Meta·10-K 年报`
- 官方文本：`机构·文献名`，如 `中国人民银行·货币政策执行报告`

**目录内文件**：一本书一个 md，文件名即书名；公司文献一年一个 md（`2024 致股东信.md`、`2026 10-K.md`）；每个目录必须有 `_目录.md`；正文第一行 `# 书名`，章节一律 `## 章节名`，段间空行，不留页眉页脚、出版社版权页、下载站水印。

**`_目录.md` 冻结字段（顺序固定，只许填不许增删改名）**：作者 · 体裁 · 来源文件 · 篇幅（字符数＋中文字数）· 章节数或篇数 · 评级 · 判据 · 读法 · 篇目表。作者字段一律取目录名，**不要信 `_目录.md` 里被 `·` 截断的旧值**（写"迈克尔"实为"迈克尔·波特"）。

**评级** `A / A- / B+ / B / B-`，三条判据缺一降级：来源权威性（官方原发 > 平台转载 > 二手整理）、完整性（全本 > 选段 > 残卷）、可机读性（原生文字层 > 文本层 PDF > OCR）。评级与判据必须来自实测，没跑就写"未评"。

**去重铁律**：只认 `(作者, 书名)` 归一化后的键，**永不认文件名**——120 个公司文献目录里《20XX 致股东信.md》高度同名，按文件名判重已整片删错三次（共 9 个目录）。归一化含：去空白与标点、全半角统一、繁简统一、去掉括号内"珍藏版/修订版/套装"、英文字母小写。

**入库台账** `D:\Book\_入库台账.md`：一行一本，字段固定 `作者 | 书名 | 目录 | 字符数 | 来源 | 档位 | 日期`。新增与合并都走 `scripts\ledger.py`，手改容易漏。

详细规范、评级实例、目录骨架见 [references/library.md](references/library.md)。

## 6. 同步边界：只同步文本，不同步原件

| 项 | 规则 |
|---|---|
| 同步范围 | **只有 `D:\Book` 的文本**（`.md` 与配置） |
| 必须排除 | `_tmp`、`Temp`、`.work*`（解析中间稿）、`node_modules`、`.git`、`*.pdf`、`*.epub`、`*.azw3`、`*.mobi`、`*.zip`、`*~`、`~$*`、`**/.workbuddy`（抓取工具 UUID 缓存）、`**/_build`（浏览器用户数据）、`*.lnk` |
| 老电脑端文件夹类型 | **receiveonly**（只收不发，防老机器回写污染主库） |
| 二进制原件 | 走 `/data/books` 独立通道（usb/rsync），**不塞进 Syncthing** |
| 冲突处理 | 以本机为准；出现 `.sync-conflict-*` 立即人工合并，不许自动取舍 |

排除规则已落在 `D:\Book\.stignore`，改库根或加新目录后 `self-check.ps1` 会核对这几条还在不在。把 PDF 原件塞进同步是一次就把 649 MB 撑到十几 GB、还让 receiveonly 端反复重传的典型事故。

三条硬约束（2026-12-21 实测）：

- **任意层级匹配必须写 `**/`**：`_build` 只命中库根，`**/_build` 才命中 `resolution\_build`；改完 `.stignore` 必须触发重扫（`POST /rest/db/scan?folder=kb`），否则旧索引还没生效之前仍按老规则传。
- **缺口只在接收端可见**：本机（发送端）的 `needBytes` 恒为 0，真相在老电脑 `http://127.0.0.1:8384/rest/db/status?folder=kb`。
- **Syncthing 不适合首次搬大库**：碎文件下实测 0.55 MB/s，同一条链路 SSH 单流 8.88 MB/s。首次播种走 tar 直传，分诊、流程、验收、回滚全在 [references/transfer.md](references/transfer.md)。

## 7. 检索三层：谁管文件名、谁管正文、谁管元数据

| 我要找什么 | 用哪一层 | 命令 |
|---|---|---|
| 我知道文件/文件夹叫什么，甚至只记得一个字 | **Light（Sampan）**，全盘文件名秒搜，拼音全拼与首字母、通配、简繁互查 | `Sampan.exe --cli 报告 --limit 10` |
| 我只记得里面写过某句话／要搜 PDF 与多文件正文 | **Kensaku**，文件名＋正文 BM25 | `kensaku-cli.exe search "纳什均衡" --json --limit 10` |
| 我要按年份／体裁／评级／字符数成批取，或做时间序列 | **Dataview**（Obsidian 查 frontmatter 与目录） | 见下方查询 |

```dataview
TABLE year, grade, chars FROM "money/_一手" WHERE type = "official" SORT year DESC
```

一句话决策：**知道名字用 Light，记得内容用 Kensaku，按属性成批取用 Dataview。** Light 包不带 OCR 与 pdfium，扫描件与图片文字它搜不到；Kensaku 的 OCR 默认关、语义模型默认不带神经层，这两条是"搜不到"最常见的原因，先查 `state --json` 的 `health` 再怀疑语料。

## 8. 已知死路（不要重试）

**取源类**

- **archive.org**：近三十年版权商业书全是借阅本（`access-restricted-item=true`），无可下载文本；能下的只有手册、外语书、法院判决一类无关件。
- **zlib 只余扫描 PDF 或源文件损坏**：《中国的奇迹》《中国改革做对的和没做的》《见证失衡》《A Financial History of Western Europe》《The HP Way》；《疯狂、恐慌与崩盘》《硅谷之谜》重下三次仍截断；《今天与明天》只有法文版。
- **zlib 无 epub 或误配**：《Nuts!》《Swoosh》《Tata》(Witzel)《Robert Bosch》《Food Inc》《硅谷百年史》《海上帝国》《一杯咖啡的全球史》《张化桥》《博世百年》《李健熙》。
- **官网 Cloudflare 403**：雀巢、联合利华、BHP（裸请求一律拒绝，要取只能开浏览器或走披露库）。**2026-12-21 复测**：BHP 换 chrome TLS 指纹即可 200，联合利华两者皆通，只有雀巢仍 403——先 `python scripts\fetch.py URL --status` 分诊，别照旧清单跳。
- **ASML** 年报页 JS 渲染（HTML 里没有 PDF 链接）；**大众** `volkswagengroup.com` SSL 握手失败；**IMF WEO** 页面对裸请求 403；**BIS 年报** `ar20XXe.pdf` 返回伪装成 PDF 的 HTML。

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

**库内类**

- `money\_tmp` 那 16.5 GB（PDF 原件、音频缓存、旧 epub 池）是中间物，未逐份验证，**不许当正文取用**。
- `_目录.md` 是说明文件，不是正文，不许当语料入库。

## 9. 汇报模板（每轮结束必填）

```text
本轮 : 专题 400 → 402（+2）· 字符 197,016,788 → 198,340,000（+1,323,212）
档位 : 甲 n / 乙 n / 丙 n / 丁 n
新增 : 作者·书名（档位｜字符数｜来源层）
失败 : 名称 — 原因类（源缺失／格式不合格／误配／网络）— 下一次怎么补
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
| `ledger.py` | `(作者,书名)` 归一化去重、目录名冲突检查、台账追加、`backfill` 用现有库回填台账（来源/档位写未记/未评，不猜） |
| `verify.py` | 落地验真：字符数／乱码率／空文件／水印残留／结构完整性 |
| `ocr-one.py` | 丁档 OCR 单本：逐页渲染 → 分页分流 → rapidocr → 带 frontmatter 出 md |
| `remote-batch.sh` | 老电脑端批处理（`systemd-run` 限 CPU 60%、内存 1.5G） |
| `pdf2md.py` | PDF→md 双引擎：版面引擎（标题/表格/bbox）优先，缺 Java 自动降级 pymupdf |
| `fetch.py` | 抓网页/附件：curl_cffi 指纹伪装打头、urllib 兜底、`--status` 分诊 403 |

换新电脑照 [references/portable.md](references/portable.md) 的 30 分钟清单走；解析与 OCR 细节在 [references/convert.md](references/convert.md)，取源细节在 [references/fetch.md](references/fetch.md)，大库搬运与首次播种在 [references/transfer.md](references/transfer.md)。

## 11. 增强件：有则更快，无则照跑

| 件 | 装上得到什么 | 缺了怎么办 |
|---|---|---|
| JDK + `opendataloader-pdf` | 版面/表格/标题层级 + 带 bbox 的 JSON（114 页 29.5 秒） | 降级 `pymupdf` 纯文本（0.34 秒），丢结构与页内定位，流水线照跑 |
| `curl_cffi` | TLS 指纹伪装，BHP 这类 403 站变 200 | 退 `urllib`，403 站点直接判"需浏览器会话"，不原地重试 |
| `scrapling`（含 patchright 内核） | 隐身浏览器过 JS/云锁校验 | **默认不装**，依赖数百 MB 浏览器内核；只在必须过云锁时临时接 |
| `rapidocr-onnxruntime` | 丁档 OCR 出字 | 丁档不做，标"源侧不可得"，不拿扫描件凑数量 |
| Ontology Anything（Rust） | 每条事实带出处的知识图谱 | 不做图谱，检索仍靠 Light / Kensaku / Dataview 三层 |

四条纪律：每件都**可选**且缺了只降级不改流程；新增一件就同时写进自检项与汇报，否则下次没人知道它存在；任何"AI 混合模式/模型服务"默认关；任何抓取先 `--status` 分诊再决定要不要动浏览器。
