# 取源：从哪拿，拿不到怎么办

取源的成败不在"搜得勤"，在"先把场合列全，再按快慢穷尽"。这份只写可执行的判据与实测过的路。

> 索引：§1 场合→载体 · §2 zlib（域名分诊/号池）· §3 跨源降级 · §4 反爬矩阵 · §4.5 TLS 指纹 · §4.6 社媒线索 · §5 死路 · §6 报缺口

## 1. 先列场合，再定载体

对一个人或一个主题，先写下"他在哪些场合说过话"，每个场合标最可能的载体：

| 场合 | 最可能的载体 | 落在哪一层 |
|---|---|---|
| 年报、股东信、招股书 | 官网 PDF、SEC 10-K、巨潮、HKEXnews | S1 一手快取 |
| 上市/司庆演讲、全员信 | 官网新闻页、官方公众号 | S1–S2 |
| 公开课、课程讲义 | GitHub 仓库、语雀/飞书公开文档 | S3 |
| 播客、长访谈 | 官方转写、视频站 | S4 转写 |
| 微博/饭否 | 第三方导出合集（GitHub 常见全量 md） | S3 |
| 论文、专利 | 作者主页、NBER/arXiv、机构库 | S1 |

直接搜"清华产品课 书"会落空，因为它根本不是书——这是顺序错的典型代价。

## 2. zlib：先格式，后书名

```powershell
$ZLIB = 'C:\Users\xyh\AppData\Local\Microsoft\WinGet\Packages\heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe\zlib.exe'
& $ZLIB search "书名" --ext epub --ext azw3 --ext mobi --json --count 10
& $ZLIB search "9787300202105" --json          # ISBN 专治译名不一
& $ZLIB profile --json                          # daily_remaining
& $ZLIB download "id:hash" --json               # 返回 {id,name,path,size}
```

- `id:hash` 两段都要原样复制，改一段就 404。
- 成功判据：`exit 0` 且拿到 `path`。`3` 未登录；`5` 已保存但投递失败（不要重下）；`130` 取消。
- 拿到后先验 `zip` 完整性与 `mimetype`（`zlib-get.py` 已内置），截断则删掉重下一次，最多三次。

### 域名分诊

`zlib doctor --json` 报"全 healthy"也可能不通：实测默认域 `z-lib.by` 上 `search` 一律 `exit 4 · network request failed`，换域名立刻正常。**不要把 `exit 4` 直接当"额度用完"或"网络挂了"**，三种成因（额度／域名／真断网）用 `profile` + 换域名两步分开。

```powershell
$env:ZLIB_DOMAIN="https://zlib.bz"      # 只影响当前会话，不动全局配置
```

首页对浏览器 UA 返回 JS 校验页（HTTP 503），`doctor` 会因此误报"无可用域名"，但 `/eapi/` 接口正常，CLI 搜索下载不受影响——**以 `search` 能不能出结果为准，不要以 `doctor` 为准**。

### 号池

号池快照在 `%USERPROFILE%\.config\zlib\accounts\*.json`，每个文件一个账号（含 `domain` 字段）。域名失效会导致"全员读取失败"，需先归一化 `domain`。

```powershell
pwsh -NoProfile -File ..\scripts\zlib-pool.ps1 -Delay 4     # 默认就带 4 秒间隔
pwsh -NoProfile -File ..\scripts\zlib-pool.ps1 -Json
```

- **必须带 `-Delay 4`**：连打会被限流成"网络/未知"，看起来像全池都死了。
- 报数一律按池：`号池 N 个：可用 a · 已用完 b · 失效 c · 全池今日剩余 d 次`。只有**全池**都空才可以说"今天没额度"。
- 快照目录为空或账号全失效时，脚本降级为单账号模式并提示 `zlib login`，**不要伪造池大小**。

## 3. 跨源降级顺序

zlib 空了按这个顺序走，不要跳：

1. **Library Genesis**（libgen）：epub/PDF 都有，质量参差，先看文件大小与页数。
2. **Internet Archive**：只对**无版权限制**的书有效。近三十年的商业书全是借阅本（`access-restricted-item=true`），**别把它当下载源**。
3. **Project Gutenberg**：公版书、古典经济学文本。
4. **中文专题站**：马克思主义文库、书格。
5. **官网直取**：SEC / 巨潮 / HKEXnews / 央行 / 美联储 / 公司 IR 站。

官网直取的具体入口（都是纯中文一手，不耗额度）：

| 目标 | 入口 | 形态 |
|---|---|---|
| 美股年报 | `data.sec.gov/submissions/CIK##########.json` 取最近三份，把主 HTML 转文本 | 10-K 全文 |
| A 股年报 | 巨潮资讯 `cninfo.com.cn` | 中文年报 PDF |
| 港股年报 | HKEXnews `hkexnews.hk` | 中英双语 PDF |
| 央行货币政策 | 央行官网 PDF 直取，无需代理 | 一期一 md |
| 中国金融稳定报告 | 央行官网年度页 | 一年一 md |
| 美联储 FOMC | 按年索引页：声明 html + 纪要 pdf 合成一份 | 一次会议一 md |
| 褐皮书 | 年份索引页挖 `BeigeBook_YYYYMMDD.pdf` | 一年八期 |
| 欧洲公司 | 各 IR 站直取（ASML 例外，见死路） | 年报 PDF |

## 4. 反爬：按矩阵走，别每次重测

| 类别 | 常见域名 | 本网实测 |
|---|---|---|
| 中文门户与社区 | 163、sohu、zhihu、bilibili、gitee | 通，反爬弱 |
| 企业官网 | tesla.com、多数美股 IR 站 | 常 403，需带浏览 UA 或改中国站同路径 |
| 学术库 | pmc.ncbi（HEAD 200 但 GET TLS EOF）、europepmc（403）、biorxiv | 基本全挡 |
| 代码托管 | raw.githubusercontent（000）；GitHub 网页与 git 协议 | 走 `git clone`，别走 raw |
| 存档 | web.archive.org https 可用、http 时断 | 只当兜底 |
| 视频 | youtube（bot 校验） | 换 B 站同题视频 + 转写 |

判序：**先中文门户，再 git 仓库，再存档，最后企业官网与学术库。**

工程细节：

- PowerShell 的 `curl.exe`（schannel）对部分站点报 `SSL_ERROR_SYSCALL`：换 `python urllib`（unverified context）或给 git 加 `-c http.sslBackend=openssl`。反向也成立，两条通道都留着。
- `CRYPT_E_REVOCATION_OFFLINE`（吊销列表拉不到）：`--ssl-no-revoke`。`Recv failure: Connection was reset`：换 urllib。
- 大文件（>25 MB）断流是常态：单线程、超时 120–200 秒、失败换域名，**不要并发**。
- Wayback 必须用 `web.archive.org/web/<时间戳>id_/<原URL>`，缺 `id_` 拿到的是套边框的展示页；批量请求间隔 ≥5 秒（否则 429）；PDF 命中率低于 HTML。
- GitHub API 匿名 403 限流：改用 `git -c http.sslBackend=openssl clone --depth 1 --filter=blob:none --sparse`，再 `git -C <dir> ls-tree -r --name-only HEAD` 看清单，只 checkout 需要的 md。
- 36氪移动页、modb 文档页有积分墙：优先找系列转载（新浪财经、腾讯新闻）或官方 PDF。

## 4.5 反爬层：先换 TLS 指纹，再谈浏览器

`urllib` 的指纹一眼是脚本，很多企业站直接 403。先加一层 TLS 指纹伪装（`curl_cffi`，`impersonate="chrome"`），代价近乎为零：

```powershell
python ..\scripts\fetch.py URL --status                  # curl_cffi 与 urllib 各探一次，直接看谁通
python ..\scripts\fetch.py URL --out D:\Book\_tmp\src --as md
```

实测对照（2026-12-21，代理 7890，同一台机器）：

| 站点 | curl_cffi(chrome) | urllib | 结论 |
|---|---|---|---|
| `bhp.com` | 200 | 403 | **死路已打开**，不必开浏览器 |
| `unilever.com` | 200 | 200 | 该条死路已过期，别再照旧清单跳过 |
| `nestle.com` | 403 | 403 | 仍挡，需要带会话的真实浏览器 |

三条纪律：
1. **403 不等于死路**，先换指纹、再换中国站同路径，最后才动浏览器；
2. 抓到的 HTML 转 md 只是粗糙可读版，**不能当底本**，PDF 原件才是；
3. `Scrapling` 一类"隐身浏览器"框架需要 `patchright` + 浏览器内核（数百 MB），**默认不装**；只在"必须过 JS 校验/云锁"时才引入，并遵守目标站条款。

## 4.6 社媒与检索增强：只做线索，不做底本

GitHub 上有成套的"全网 + 16 个社媒源"调研 skill（TikWM 查 TikTok、UAPI 查 B 站、Anysearch 覆盖多平台、Redlib/Arctic Shift 查 Reddit、Wikidata 查身份线索）。它们解决的是**"去哪找"**，不是**"底本是什么"**：

- 拿来做什么：定位一本书/一次演讲/一条访谈的**原始发布位置**，再回官网、SEC、巨潮、HKEX 取原件。
- 不拿来做什么：把社媒转述、评论区、二手整理当一手语料入 `money\_一手`——这违反 G0 的"一手"判据。
- 不硬装的原因：这类 skill 依赖目标站的 Chrome 登录态、第三方免费额度与随时变动的接口，装进流水线会让"取源"变成"维护一堆会失效的通道"。要用时按当次任务临时接。
- 一条替代：公众号与微博的**全量 md 导出**（GitHub 上常见）比逐条抓稳定得多，优先找导出，其次才抓。

## 5. 已验证死路（不要重试）

- **archive.org**：近三十年版权商业书全为借阅本，无可下载文本。
- **8 本缺口书，zlib 只有扫描 PDF 或源文件损坏**：《中国的奇迹》《中国改革做对的和没做的》《见证失衡》《A Financial History of Western Europe》《The HP Way》；《疯狂、恐慌与崩盘》《硅谷之谜》重下三次仍截断；《今天与明天》只有法文版。
- **zlib 无 epub 或误配**：《Nuts!》《Swoosh》《Tata》(Witzel)《Robert Bosch》《Food Inc》《硅谷百年史》《海上帝国》《一杯咖啡的全球史》《张化桥》《博世百年》《李健熙》。
- **Cloudflare 403 挡死**：雀巢、联合利华、BHP（要取只能开浏览器或走披露库）。
  **2026-12-21 复测有变化**：BHP 用 chrome TLS 指纹（`curl_cffi`）可 200；联合利华两者皆 200，已不算死路；雀巢仍 403。
- **ASML** 年报页 JS 渲染，HTML 无 PDF 链接；**大众** `volkswagengroup.com` SSL 握手失败；**IMF WEO** 裸请求 403；**BIS 年报** `ar20XXe.pdf` 返回伪装成 PDF 的 HTML（要从年报目录页重新定位真实路径）。
- **Gitee 搜索页**是 JS 壳（849 字节），脚本抓不到。
- **内置搜索** 对 `site:` 基本无效；`搜狗微信` 会出验证码，需人工过一次。
- **代理整段掉线**症状：所有境外 HTTPS 报 `SSL: UNEXPECTED_EOF_WHILE_READING`。提醒用户切节点，**不要反复重试**。

## 6. 报缺口的口径

报失败前先自问三件事：S1 官方站和中国站都试了吗？S2 的 ISBN 检索试了吗？S4 的转写问过用户了吗？三件都做完才允许报缺口，并且必须写"下一次怎么补"。允许的结论只有"这批里没有"，不允许"找不到"。
