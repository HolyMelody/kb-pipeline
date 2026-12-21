<#
zlib 号池：登录全部账号、保存会话快照、按剩余额度轮换、按池报数。
密码只从 -Source 文本里读，绝不打印、绝不写入任何日志或文档。

用法：
  pwsh -NoProfile -File zlib-pool.ps1 -Mode report            # 只看池，不联网
  pwsh -NoProfile -File zlib-pool.ps1 -Mode init              # 逐号登录并快照（带 4 秒间隔）
  pwsh -NoProfile -File zlib-pool.ps1 -Mode use -Account <email>
  pwsh -NoProfile -File zlib-pool.ps1 -Mode next              # 切到今日剩余最多的号
  pwsh -NoProfile -File zlib-pool.ps1 -Mode report -Json
#>
param(
  [string]$Source = 'E:\Users\xyh\Desktop\zlib.txt',
  [ValidateSet('report', 'init', 'use', 'next', 'today')]
  [string]$Mode = 'report',
  [string]$Account,
  [int]$Delay = 4,
  [switch]$Json,
  [string]$ZlibExe
)

$ErrorActionPreference = 'Continue'
$Cfg = Join-Path $env:USERPROFILE '.config\zlib'
$Acc = Join-Path $Cfg 'accounts'
$Session = Join-Path $Cfg 'session.json'
$Ledger = Join-Path $Cfg 'quota-ledger.jsonl'
$Today = (Get-Date).ToString('yyyy-MM-dd')
if (-not (Test-Path $Acc)) { New-Item -ItemType Directory -Force $Acc | Out-Null }

# ---------- 找 zlib.exe：候选路径 + 通配，最后才认 PATH ----------
function Resolve-Zlib {
  if ($ZlibExe -and (Test-Path $ZlibExe)) { return $ZlibExe }
  $cands = @(
    'C:\Users\xyh\AppData\Local\Microsoft\WinGet\Packages\heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe\zlib.exe',
    (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages\heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe\zlib.exe'),
    (Join-Path $env:USERPROFILE 'bin\zlib.exe')
  )
  foreach ($c in $cands) { if (Test-Path $c) { return $c } }
  $hit = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages') -Recurse -Filter zlib.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($hit) { return $hit.FullName }
  $cmd = Get-Command zlib.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}

$Z = Resolve-Zlib
if (-not $Z) { Write-Output '缺 zlib.exe：候选路径全部不存在。先 winget install heartleo.zlib -e，或 -ZlibExe 指定路径。'; exit 0 }

# ---------- 代理：端口从注册表读，不写死 ----------
$proxy = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction SilentlyContinue).ProxyServer
if ($proxy) {
  if ($proxy -notmatch '://') { $proxy = "http://$proxy" }
  $env:HTTPS_PROXY = $proxy; $env:HTTP_PROXY = $proxy
}

# ---------- 读账号源 ----------
function Get-AccountSource {
  if (-not (Test-Path $Source)) { return $null }
  $emails = @(); $pw = $null; $section = 'accounts'
  foreach ($l in (Get-Content $Source -Encoding UTF8)) {
    $t = $l.Trim(); if ($t -eq '') { continue }
    if ($t -match '^账号') { $section = 'accounts'; continue }
    if ($t -match '^密码') { $section = 'password'; continue }
    if ($section -eq 'accounts') { $emails += $t }
    elseif (-not $pw) { $pw = $t }
  }
  return @{ emails = $emails; password = $pw }
}

function Get-Slug([string]$email) { ($email -replace '[^A-Za-z0-9]', '_') }

function Read-Meta([string]$email) {
  $p = Join-Path $Acc ((Get-Slug $email) + '.meta.json')
  if (Test-Path $p) { return Get-Content $p -Raw | ConvertFrom-Json }
  return $null
}

function Write-Meta([string]$email, $obj) {
  $obj | ConvertTo-Json -Compress | Set-Content -Path (Join-Path $Acc ((Get-Slug $email) + '.meta.json')) -Encoding UTF8
}

function Add-Ledger($obj) {
  $obj | ConvertTo-Json -Compress | Add-Content -Path $Ledger -Encoding UTF8
}

function Get-Profile {
  $raw = & $Z profile --json 2>&1 | Out-String
  try { return ($raw | ConvertFrom-Json) } catch { return $null }
}

# session.json 只有 cookies/domain/mode，认不出邮箱；切换后另写一个 marker 记当前号
$Current = Join-Path $Cfg 'current.json'
function Get-CurrentEmail {
  if (Test-Path $Current) {
    $c = Get-Content $Current -Raw | ConvertFrom-Json
    if ($c.email) { return $c.email }
  }
  return $null
}

function Set-Current([string]$email) {
  @{ email = $email; ts = (Get-Date -Format 's') } | ConvertTo-Json -Compress | Set-Content -Path $Current -Encoding UTF8
}

function Switch-To([string]$email) {
  $snap = Join-Path $Acc ((Get-Slug $email) + '.json')
  if (-not (Test-Path $snap)) { return $false }
  Copy-Item $snap $Session -Force
  Set-Current $email
  return $true
}

# ---------- init：逐号登录 + 快照 + 记额度 ----------
if ($Mode -eq 'init') {
  $src = Get-AccountSource
  if (-not $src) { Write-Output "缺账号源文件：$Source"; exit 0 }
  if (-not $src.password) { Write-Output '源文件里没找到密码段，无法自动登录。'; exit 0 }
  $ok = 0; $fail = 0
  foreach ($mail in $src.emails) {
    if ($mail -notmatch '@') { Write-Output "跳过 $mail —— 地址缺 @，不是可登录邮箱"; $fail++; continue }
    $out = & $Z login --email $mail --password $src.password 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
      Write-Output ("失败 {0} —— {1}" -f $mail, ($out.Trim() -split "`n" | Select-Object -First 1))
      $fail++
    } else {
      $prof = Get-Profile
      if ($prof) {
        Copy-Item $Session (Join-Path $Acc ((Get-Slug $mail) + '.json')) -Force
        Set-Current $mail
        Write-Meta $mail @{ email = $mail; id = $prof.id; name = $prof.name; allowed = $prof.daily_allowed; remaining = $prof.daily_remaining; date = $Today }
        Add-Ledger @{ ts = (Get-Date -Format 's'); kind = 'login'; email = $mail; remaining = $prof.daily_remaining; allowed = $prof.daily_allowed }
        Write-Output ("登录成功 {0}（{1}）剩余 {2}/{3}" -f $mail, $prof.name, $prof.daily_remaining, $prof.daily_allowed)
        $ok++
      } else {
        Write-Output ("登录成功 {0}，但 profile 读不到（登录态未落盘？）" -f $mail); $fail++
      }
    }
    Start-Sleep -Seconds $Delay
  }
  Write-Output "—— 本轮：成功 $ok / 失败 $fail / 源内账号 $($src.emails.Count)"
  exit 0
}

# ---------- use / next ----------
if ($Mode -eq 'use') {
  if (-not $Account) { Write-Output '需要 -Account <email>'; exit 0 }
  if (-not (Switch-To $Account)) { Write-Output "没有 $Account 的快照，先跑 -Mode init"; exit 0 }
  $prof = Get-Profile
  if ($prof) { Write-Output ("已切到 {0}，剩余 {1}/{2}" -f $prof.email, $prof.daily_remaining, $prof.daily_allowed) } else { Write-Output '切换后 profile 读不到' }
  exit 0
}

if ($Mode -eq 'next') {
  $metas = Get-ChildItem $Acc -Filter '*.meta.json' -ErrorAction SilentlyContinue | ForEach-Object { Get-Content $_.FullName -Raw | ConvertFrom-Json }
  $metas = $metas | Where-Object { $_.date -eq $Today -and $_.remaining -gt 0 } | Sort-Object remaining -Descending
  if (-not $metas) { Write-Output '今日没有可用的号（快照都过期或额度耗尽），先跑 -Mode init'; exit 0 }
  $pick = $metas[0]
  Switch-To $pick.email | Out-Null
  Write-Output ("已切到 {0}，记录剩余 {1}/{2}" -f $pick.email, $pick.remaining, $pick.allowed)
  exit 0
}

# ---------- report / today ----------
$rows = @()
$metas = Get-ChildItem $Acc -Filter '*.meta.json' -ErrorAction SilentlyContinue | ForEach-Object { Get-Content $_.FullName -Raw | ConvertFrom-Json }
foreach ($m in $metas) {
  $stale = ($m.date -ne $Today)
  $rows += [pscustomobject]@{ email = $m.email; name = $m.name; remaining = $(if ($stale) { $null } else { $m.remaining }); allowed = $m.allowed; date = $m.date; stale = $stale }
}

$cur = Get-CurrentEmail
$todaySum = 0; $unknown = 0
$pool = $rows.Count
$alive = ($rows | Where-Object { -not $_.stale }).Count
foreach ($r in $rows) { if ($r.stale) { $unknown++ } elseif ($r.remaining -gt 0) { $todaySum += $r.remaining } }

$summary = [pscustomobject]@{
  pool          = $pool
  snapshotToday = $alive
  snapshotStale = $unknown
  remainingSum  = $todaySum
  current       = $cur
  ledgerToday   = $null
}
if (Test-Path $Ledger) {
  # ConvertFrom-Json 会把 ISO 时间串自动转成 DateTime，按字符串 -like 匹配会永远失败
  $tl = Get-Content $Ledger -Encoding UTF8 | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } } |
    Where-Object { (([datetime]$_.ts).ToString('yyyy-MM-dd')) -eq $Today }
  $summary.ledgerToday = @($tl).Count
}

if ($Json) { $summary | ConvertTo-Json -Compress; exit 0 }

if ($pool -eq 0) {
  Write-Output '号池快照为空：accounts\ 下没有 *.meta.json。跑 -Mode init 逐个登录。'
  if ($cur) { Write-Output ("当前会话账号：$cur") }
  exit 0
}
Write-Output ("号池 {0} 个：今日快照有效 {1} · 快照过期 {2}（过期者剩余未知，需重跑 init）" -f $pool, $alive, $unknown)
Write-Output ("全池今日剩余 {0} 次（仅统计今日有效快照）· 当前会话 {1}" -f $todaySum, ($cur ?? '未登录'))
$rows | Sort-Object -Property @{ Expression = 'remaining'; Descending = $true } |
  Format-Table email, name, remaining, allowed, date, stale -AutoSize | Out-String -Width 120
exit 0
