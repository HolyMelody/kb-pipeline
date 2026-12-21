# 换新电脑：30 分钟清单

目标：一台干净 Windows 机器从零到"能跑完整流水线、Obsidian 里能看到全部专题、老电脑照旧收同步"。按顺序做，每步都有验收信号；某步缺件就跳过并在末尾记账，**不要为一个可选依赖耽误整条链**。

> 索引：§0 三件事 · §1 Python · §2 Calibre · §3 zlib · §4 检索引擎 · §5 Obsidian · §6 Syncthing · §7 目录骨架 · §8 总验收 · §9 必须重做的三件事

## 0. 先确认三件事（2 分钟）

```powershell
Get-PSDrive -PSProvider FileSystem | Select Name,@{n='GB';e={[math]::Round($_.Used/1GB,1)}}   # 数据盘在哪
(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings').ProxyServer  # Clash 端口
ssh -o BatchMode=yes -o ConnectTimeout=5 xyh@192.168.2.251 hostname                                   # 老电脑通不通
```

记下：库根（默认 `D:\Book`）、代理端口（默认 `127.0.0.1:7890`）、老电脑在本网段。三项任一不同，后面命令里的路径参数跟着改。

## 1. Python（6 分钟）

```powershell
winget install --id Python.Python.3.13 -e
# 装完重开终端，确认解释器真的能用（有的安装缺 Lib\encodings，装了等于没装）
python -c "import sys;print(sys.version)"
python -m pip install --upgrade pip
python -m pip install pymupdf ebooklib lxml zhconv mobi rapidocr-onnxruntime onnxruntime opencv-python pillow numpy
```

验收：`python -c "import pymupdf,ebooklib,lxml,zhconv,rapidocr_onnxruntime;print('ok')"` 打出 `ok`。
**不要装** `bs4`、`requests`（抓网页一律 `urllib`）；不要装 PaddlePaddle。

## 2. Calibre（3 分钟，只在要处理 azw3/mobi 时必需）

```powershell
winget install --id calibre.calibre -e
Test-Path 'C:\Program Files\Calibre2\ebook-convert.exe'
```

缺了不阻塞：`extract.py` 遇 azw3/mobi 会打印"缺 Calibre，跳过"，台账记 `来源: azw3·未转`。

## 3. zlib CLI（4 分钟）

```powershell
winget install --id heartleo.zlib -e
zlib --version
zlib login          # 交互一次；登录态存本机，不进任何仓库
zlib profile --json # 看 daily_remaining
```

验收：`profile` 有 `daily_remaining` 字段。**不要**把账号、密码、token 写进脚本或文档。号池快照在 `%USERPROFILE%\.config\zlib\accounts\*.json`，从旧机器整目录拷过来即可（含 `domain` 字段，失效时归一化）。

## 4. 检索引擎（5 分钟，可选但强烈建议）

| 程序 | 装法 | 数据目录 | 要索引的根 |
|---|---|---|---|
| `kensaku-cli.exe` | 从 `E:\My_New\Sampan-Pro\kensaku-build` 拷 `target-msvc\release\` 整个目录，或自行编译 | `%APPDATA%\kensaku`（可 `KENSAKU_DATA_DIR` 覆盖） | `D:\Book`、`E:\考研`、`D:\Magzine` |
| `Sampan.exe`（Light） | 从 `E:\My_New\Sampan-Pro\Sampan\build\release-0.79.0\light\` 拷 | `%LOCALAPPDATA%\WinShun\Sampan` | 全固定盘 |

```powershell
& 'E:\My_New\Sampan-Pro\kensaku-build\target-msvc\release\kensaku-cli.exe' state --json
& 'E:\My_New\Sampan-Pro\Sampan\build\release-0.79.0\light\Sampan.exe' --status
```

验收：Kensaku `health` 为 `ok`、`files` 数量合理；Light `ready=true`。刚装机首次建索引要几分钟，**`files=0` 先等，不要判故障**。

## 5. Obsidian（5 分钟）

```powershell
winget install --id Obsidian.Obsidian -e      # 或沿用旧机器 E:\app\Obsidian 整个目录
```

1. 库要指向库根（`D:\Book`），**不要指向空目录**——指向空目录等于 Obsidian 里什么都没有。
2. 打开 Obsidian → 选择"打开文件夹作为库" → 选 `D:\Book`。
3. 装两个插件（设置 → 第三方插件 → 关闭安全模式 → 浏览 → 搜名安装）：

| 插件 | 仓库 | 用途 |
|---|---|---|
| Templater | `SilentVoid13/Templater` | `_目录.md` 模板一键生成 |
| Dataview | `blacksmithgu/obsidian-dataview` | 按 frontmatter 查年份/体裁/评级 |

**不要装任何需要填 API key 的插件。**
4. `D:\Book\.obsidian\app.json` 的 `userIgnoreFilters` 必须含 `"_tmp/"`、`"Temp/"`、`"node_modules/"`，否则 16.5 GB 中间物会拖死索引。
5. 端口/旧库清理：确认 `%APPDATA%\obsidian\obsidian.json` 里只有 `D:\Book` 一个库，旧的空库目录删掉，避免出现两个库互相抢配置。

验收：搜索面板能搜到 `money\_一手` 下的内容；设置里两个插件状态为"已启用"。

## 6. Syncthing（4 分钟）

```powershell
# 装：winget install --id Syncthing.Syncthing -e，或沿用 E:\app\syncthing
```

- 文件夹路径 `D:\Book`，**类型 receiveonly 由接收端设置**；本机作为主库保持 sendonly 或 send-receive。
- 排除规则必须落在 `D:\Book\.stignore`（内容见主文件 §6），重点是 `_tmp`、`Temp`、`.work*`、`*.pdf`、`*.epub`、`*.azw3`、`*.mobi`、`*.zip`。
- 二进制原件走 `/data/books` 独立通道（U 盘/rsync），**不进同步**。
- 出现 `.sync-conflict-*` 立即人工合并，不许自动取舍。

验收：`Test-Path D:\Book\.stignore` 为真且含上述模式；Syncthing 面板里文件夹状态为 Up to Date。

## 7. 目录骨架（2 分钟）

```powershell
New-Item -ItemType Directory -Force D:\Book\_tmp\econ, D:\Book\_tmp\dedupe, D:\Book\_save | Out-Null
```

- `_tmp\econ` 放下载与解析中间物；`_tmp\dedupe` 放判重后待确认的副本；`_save` 放备份。
- 专题目录沿用旧库结构，**不要重构**——接手续建的人按现有命名往里加。

## 8. 总验收（3 分钟）

```powershell
pwsh -NoProfile -File "C:\Users\xyh\Doubao\skills\kb-pipeline\scripts\self-check.ps1"
```

通过标准：依赖项除 Calibre（可选）外全绿；库目录数与旧库一致；同步三条排除模式在；服务器三行回得来（`-SkipServer` 时跳过）；代理端口与第 0 步记下的一致。

**端到端抽验**：拿一本真书走一遍 G0→G5——

```powershell
python scripts\zlib-get.py pick "竞争战略"
python scripts\extract.py "下载到的.epub" --out D:\Book\_tmp\econ\out
python scripts\ledger.py check "波特" "竞争战略"
python scripts\verify.py "D:\Book\_tmp\econ\out"
```

四步都出结果，说明整条链通了；任一步报缺件，按第 1–4 节补，不要改脚本绕过。

## 9. 新机器上必须重做的三件事

1. **代理显式设**：命令行工具不走系统代理，`$env:HTTPS_PROXY='http://127.0.0.1:7890'` 每个新会话设一次。
2. **备份目录**：旧机器 `/root/fix-backup-*` 与 `~/deploy/` 不随同步走，手工拷。
3. **台账合并**：新机器若从零建库，`_入库台账.md` 与 `_总目录.md` 要从旧库带过来，否则去重失去基准、汇报数对不上。
