<#
kb-pipeline 三十秒只读自检。不写文件、不改配置、不碰服务器（-SkipServer 更彻底）。
缺什么只打印"缺"，永远 exit 0 —— 自检失败不该让流水线停摆。

用法：
  pwsh -NoProfile -File self-check.ps1
  pwsh -NoProfile -File self-check.ps1 -SkipServer -Json
  pwsh -NoProfile -File self-check.ps1 -Root D:\Book
#>
param(
  [string]$Root = 'D:\Book',
  [switch]$SkipServer,
  [switch]$Json,
  [string]$Server = 'xyh@192.168.2.251'
)

$ErrorActionPreference = 'Continue'
$missing = New-Object System.Collections.Generic.List[string]
$notes = New-Object System.Collections.Generic.List[string]

function Add-Miss([string]$who, [string]$how) { $script:missing.Add("$who —— $how") }
function Add-Note([string]$t) { $script:notes.Add($t) }

# ---------------- 1. Python：候选解释器，逐个验证能不能真跑 ----------------
function Test-Python([string]$exe) {
  if (-not (Test-Path $exe)) { return $null }
  try {
    $out = & $exe -c "import sys;print(sys.version.split()[0])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $out) { return ($out | Select-Object -First 1).Trim() }
  } catch { }
  return $null
}

$pyCands = @(
  'C:\Users\xyh\AppData\Local\Programs\Python\Python313\python.exe',
  (Get-Command python.exe -ErrorAction SilentlyContinue).Source,
  'C:\Python313\python.exe'
) | Where-Object { $_ } | Select-Object -Unique

$PY = $null; $PYver = $null
foreach ($c in $pyCands) { $v = Test-Python $c; if ($v) { $PY = $c; $PYver = $v; break } }
if (-not $PY) { Add-Miss 'Python' '候选解释器全部不可用（装了但缺 Lib\encodings 的也算不可用）' }

$libNeed = @('pymupdf', 'ebooklib', 'lxml', 'zhconv', 'mobi', 'rapidocr_onnxruntime', 'onnxruntime', 'cv2', 'PIL', 'numpy')
$libOpt = @('opendataloader_pdf', 'curl_cffi')
$libMissing = @()
if ($PY) {
  $probe = & $PY -c "import importlib.util as u,json;print(json.dumps({m: bool(u.find_spec(m)) for m in ['pymupdf','ebooklib','lxml','zhconv','mobi','rapidocr_onnxruntime','onnxruntime','cv2','PIL','numpy','opendataloader_pdf','curl_cffi']}))" 2>$null
  try { $libs = $probe | ConvertFrom-Json } catch { $libs = $null }
  foreach ($m in $libNeed) { if (-not $libs -or -not $libs.$m) { $libMissing += $m } }
  $libOptMissing = @()
  foreach ($m in $libOpt) { if (-not $libs -or -not $libs.$m) { $libOptMissing += $m } }
  if ($libMissing.Count -gt 0) { Add-Miss 'Python 库' ($libMissing -join ', ') }
  if ($libOptMissing.Count -gt 0) { Add-Note ('增强件缺：' + ($libOptMissing -join ', ') + ' —— 版面引擎/反爬层降级，流水线照跑') }
}

# ---------------- 2. 外部程序：候选路径 + 通配 ----------------
function Find-Exe([string[]]$cands, [string]$name) {
  foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
  $cmd = Get-Command $name -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}

$zlib = Find-Exe @(
  'C:\Users\xyh\AppData\Local\Microsoft\WinGet\Packages\heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe\zlib.exe',
  (Join-Path $env:USERPROFILE 'bin\zlib.exe')
) 'zlib.exe'
if (-not $zlib) { Add-Miss 'zlib.exe' '候选路径与 PATH 都没有' }

$calibre = Find-Exe @('C:\Program Files\Calibre2\ebook-convert.exe', 'C:\Program Files (x86)\Calibre2\ebook-convert.exe') 'ebook-convert.exe'
if (-not $calibre) { Add-Note 'Calibre 缺 —— azw3/mobi 无法转，遇到就跳过并记账（不阻塞 epub/PDF）' }

$java = $null
foreach ($c in @($env:JAVA_HOME, 'E:\app\jdk21')) {
  if ($c -and (Test-Path (Join-Path $c 'bin\java.exe'))) { $java = Join-Path $c 'bin\java.exe'; break }
}
if (-not $java) { $java = Find-Exe @('C:\Program Files\Eclipse Adoptium\*\bin\java.exe') 'java.exe' }
if (-not $java) { Add-Note 'Java 缺 —— 版面引擎（标题/表格/bbox）不可用，PDF 自动降级 pymupdf 纯文本' }

$kensaku = Find-Exe @(
  'E:\My_New\Sampan-Pro\kensaku-build\release-dist\kensaku\kensaku-cli.exe',
  'E:\My_New\Sampan-Pro\kensaku-build\target-msvc\release\kensaku-cli.exe',
  'E:\My_New\Sampan-Pro\kensaku-build\target-msvc\debug\kensaku-cli.exe'
) 'kensaku-cli.exe'
if (-not $kensaku) { Add-Note 'Kensaku 缺 —— 正文检索这一层不可用，退回 Light 文件名级' }

$sampan = Find-Exe @(
  'E:\My_New\Sampan-Pro\Sampan\build\release-0.79.0\light\Sampan.exe',
  'E:\My_New\Sampan-Pro\Sampan\build\stable-20261217\Sampan.exe',
  'E:\My_New\Sampan-Pro\Sampan\build\main-post-20261217\Sampan.exe'
) 'Sampan.exe'
if (-not $sampan) { Add-Note 'Light（Sampan）缺 —— 文件名秒搜不可用' }

# ---------------- 3. 库：目录/md/体积/台账 ----------------
$dirCount = 0; $mdCount = 0; $bytes = 0; $topics = @()
if (Test-Path $Root) {
  $topics = Get-ChildItem $Root -Directory -Force | Where-Object { $_.Name -notin @('_tmp', 'Temp', '.obsidian', '.trash') }
  $dirCount = $topics.Count
  $md = Get-ChildItem $Root -Filter *.md -Recurse -File -ErrorAction SilentlyContinue
  $mdCount = $md.Count
  $bytes = ($md | Measure-Object Length -Sum).Sum
  if (-not (Test-Path (Join-Path $Root '_入库台账.md'))) { Add-Note "台账缺：$Root\_入库台账.md 未建，去重失去基准" }
  if (Test-Path (Join-Path $Root 'money\_一手')) {
    $oneHand = (Get-ChildItem (Join-Path $Root 'money\_一手') -Directory -Force).Count
    Add-Note "money\_一手 专题目录 $oneHand 个"
  }
} else { Add-Miss "库根 $Root" '路径不存在' }

# ---------------- 4. 同步：排除模式 / receiveonly / Obsidian 指向 ----------------
$stignore = Join-Path $Root '.stignore'
# 任意层级匹配必须带 **/ 前缀：_build 只命中库根，**/_build 才命中子目录
$needPatterns = @('_tmp', 'Temp', '.work', '*.pdf', '*.epub', '*.azw3', '*.mobi', '**/.workbuddy', '**/_build')
if (Test-Path $stignore) {
  $content = Get-Content $stignore -Raw
  $absent = @($needPatterns | Where-Object { $content -notmatch ([regex]::Escape($_) + '\*?') })
  if ($absent.Count -gt 0) { Add-Miss '同步排除' ("缺模式：" + ($absent -join ', ')) }
} else { Add-Miss '.stignore' '不存在，二进制原件会被同步上去' }

$obs = Join-Path $env:APPDATA 'obsidian\obsidian.json'
if (Test-Path $obs) {
  try {
    $oj = Get-Content $obs -Raw | ConvertFrom-Json
    $vaultPaths = @($oj.vaults.PSObject.Properties.Value.PSObject.Properties.Value | Where-Object { $_ -like '*:\*' })
    $vaultPaths = @($oj.vaults.PSObject.Properties | ForEach-Object { $_.Value.path })
    if (-not ($vaultPaths | Where-Object { $_ -and ($_ -eq $Root -or $_ -like ($Root + '*')) })) {
      Add-Miss 'Obsidian 库路径' ("当前指向 " + ($vaultPaths -join ' / ') + "，不是 $Root")
    }
    $appJson = Join-Path $Root '.obsidian\app.json'
    if (Test-Path $appJson) {
      $aj = Get-Content $appJson -Raw | ConvertFrom-Json
      $filters = @($aj.userIgnoreFilters)
      foreach ($f in @('_tmp/', 'Temp/', 'node_modules/')) {
        if (-not ($filters -contains $f)) { Add-Miss 'Obsidian 忽略过滤' "userIgnoreFilters 缺 $f" }
      }
    } else { Add-Note 'Obsidian app.json 缺，userIgnoreFilters 未设' }
    $cp = Join-Path $Root '.obsidian\community-plugins.json'
    if (Test-Path $cp) {
      $enabled = @(Get-Content $cp -Raw | ConvertFrom-Json)
      Add-Note ("Obsidian 已启用插件 " + $enabled.Count + " 个：" + ($enabled -join ', '))
      foreach ($p in @('templater-obsidian', 'dataview')) {
        if (-not ($enabled -contains $p)) { Add-Miss 'Obsidian 插件' "未启用 $p" }
        elseif (-not (Test-Path (Join-Path $Root ".obsidian\plugins\$p\main.js"))) { Add-Miss 'Obsidian 插件' "$p 已登记但 main.js 不存在" }
      }
    } else { Add-Miss 'community-plugins.json' '不存在，两个插件都没启用' }
  } catch { Add-Note "obsidian.json 解析失败：$($_.Exception.Message)" }
} else { Add-Miss 'obsidian.json' 'Obsidian 没装或没打开过库' }

# ---------------- 5. zlib 号池（读本地快照，不联网） ----------------
$cfgDir = Join-Path $env:USERPROFILE '.config\zlib'
$accDir = Join-Path $cfgDir 'accounts'
if (-not (Test-Path (Join-Path $cfgDir 'session.json'))) {
  Add-Miss 'zlib 登录态' 'session.json 缺失 → 所有取件都会 exit 3，先跑 zlib-pool.ps1 -Mode init'
} else {
  $metas = @()
  if (Test-Path $accDir) {
    $metas = Get-ChildItem $accDir -Filter '*.meta.json' -ErrorAction SilentlyContinue | ForEach-Object { try { Get-Content $_.FullName -Raw | ConvertFrom-Json } catch { } }
  }
  $today = (Get-Date).ToString('yyyy-MM-dd')
  $alive = @($metas | Where-Object { $_.date -eq $today })
  $sum = ($alive | Measure-Object -Property remaining -Sum).Sum
  if ($metas.Count -eq 0) { Add-Note '号池空：只有单账号在跑，跑 zlib-pool.ps1 -Mode init 建池' }
  else { Add-Note ("号池 " + $metas.Count + " 个，今日有效 " + $alive.Count + " 个，今日剩余 " + [int]$sum + " 次") }
}

# ---------------- 6. 代理 ----------------
$proxy = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction SilentlyContinue).ProxyServer
if ($proxy) { Add-Note "代理（注册表）：$proxy —— 命令行不走系统代理，Python 需显式设 HTTPS_PROXY" }
else { Add-Note '注册表里没有系统代理，境外抓取可能直连失败' }

# ---------------- 7. 服务器（只读一行，不改任何东西） ----------------
$serverLine = $null
if (-not $SkipServer) {
  $ssh = Find-Exe @('C:\Windows\System32\OpenSSH\ssh.exe') 'ssh.exe'
  if ($ssh) {
    try {
      $serverLine = & $ssh -o BatchMode=yes -o ConnectTimeout=6 $Server 'echo "$(hostname) 负载$(cut -d" " -f1 /proc/loadavg) 可用$(free -m|awk "/Mem:/{print `$7}")M 数据盘$(df -h /data|tail -1|awk "{print `$4}")"' 2>&1 | Select-Object -First 1
      if ($LASTEXITCODE -ne 0) { Add-Miss '老电脑 SSH' '连不上（不同网段／关机／密钥失效）'; $serverLine = $null }
    } catch { Add-Miss '老电脑 SSH' $_.Exception.Message; $serverLine = $null }
  } else { Add-Note '本机没有 ssh.exe，跳过服务器检查' }
}

# ---------------- 输出 ----------------
$res = [pscustomobject]@{
  root         = $Root
  python       = $PY
  pythonVer    = $PYver
  pyMissing    = $libMissing
  zlib         = $zlib
  calibre      = $calibre
  kensaku      = $kensaku
  sampan       = $sampan
  topics       = $dirCount
  md           = $mdCount
  mdMB         = [math]::Round(($bytes / 1MB), 1)
  proxy        = $proxy
  server       = $serverLine
  missing      = $missing
  notes        = $notes
  ok           = ($missing.Count -eq 0)
}

if ($Json) { $res | ConvertTo-Json -Depth 4; exit 0 }

Write-Output "== kb-pipeline 自检 · $Root =="
Write-Output ("Python   : {0} {1}" -f ($PY ?? '缺'), ($PYver ?? ''))
if ($libMissing.Count -gt 0) { Write-Output ("库缺     : " + ($libMissing -join ', ')) } else { Write-Output '库       : 齐' }
Write-Output ("zlib     : {0}" -f ($zlib ?? '缺'))
Write-Output ("Calibre  : {0}" -f ($calibre ?? '缺（azw3/mobi 跳过）'))
Write-Output ("Java     : {0}" -f ($java ?? '缺（PDF 走 pymupdf 纯文本）'))
Write-Output ("Kensaku  : {0}" -f ($kensaku ?? '缺（正文检索不可用）'))
Write-Output ("Light    : {0}" -f ($sampan ?? '缺（文件名秒搜不可用）'))
Write-Output ("库       : {0} 个专题目录 · {1} 个 md · {2} MB" -f $dirCount, $mdCount, $res.mdMB)
if ($serverLine) { Write-Output ("老电脑   : {0}" -f $serverLine) }
Write-Output ''
if ($notes.Count -gt 0) { $notes | ForEach-Object { Write-Output ("提示 · " + $_) } }
if ($missing.Count -gt 0) {
  Write-Output ''
  Write-Output ("缺 {0} 项：" -f $missing.Count)
  $missing | ForEach-Object { Write-Output ("  - " + $_) }
} else { Write-Output '结论：依赖与配置齐全，可以开跑。' }
exit 0
