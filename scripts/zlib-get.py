#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""取件闸门：先限格式搜索，再下最小份，下完验完整性并当场判档。

用法：
  python zlib-get.py pick "书名" [--limit 10] [--json]
  python zlib-get.py get  "书名" [--dir 目录] [--id id:hash]
  python zlib-get.py search "书名" [--limit 10] [--ext epub azw3 mobi]

设计约束：
  - zlib.exe 只按候选路径探测，绝不写死单一路径；
  - 搜不到/未登录/额度空都只是"这一步不通"，不是"这本书没有"；
  - 判档交给 extract.py --tier，本脚本只负责拿到字节并验完整性。
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
import zipfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HOME = os.path.expanduser("~")
ZLIB_CANDIDATES = [
    os.path.join(HOME, "AppData", "Local", "Microsoft", "WinGet", "Packages",
                 "heartleo.zlib_Microsoft.Winget.Source_8wekyb3d8bbwe", "zlib.exe"),
    os.path.join(HOME, "bin", "zlib.exe"),
    r"C:\Program Files\zlib\zlib.exe",
]
TEXTY = ("epub", "azw3", "mobi")
TIER_ORDER = {"epub": 0, "azw3": 1, "mobi": 2, "pdf": 3}


def find_zlib():
    for p in ZLIB_CANDIDATES:
        if os.path.isfile(p):
            return p
    for p in glob.glob(os.path.join(HOME, "AppData", "Local", "Microsoft",
                                    "WinGet", "Packages", "*zlib*", "zlib.exe")):
        return p
    from shutil import which
    return which("zlib.exe") or which("zlib")


def system_proxy():
    """从注册表读 Clash 端口，不写死。"""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        v, _ = winreg.QueryValueEx(k, "ProxyServer")
        return v if v else None
    except Exception:
        return None


def apply_env(domain=None):
    px = system_proxy()
    if px:
        if "://" not in px:
            px = "http://" + px
        os.environ.setdefault("HTTPS_PROXY", px)
        os.environ.setdefault("HTTP_PROXY", px)
    if domain:
        os.environ["ZLIB_DOMAIN"] = domain
    return os.environ.get("HTTPS_PROXY")


def run_zlib(z, args, timeout=180):
    cmd = [z] + args
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout)
        return cp.returncode, cp.stdout, cp.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def parse_json(out):
    out = (out or "").strip()
    if not out:
        return None
    for opener in ("{", "["):
        i = out.find(opener)
        if i >= 0:
            try:
                return json.loads(out[i:])
            except json.JSONDecodeError:
                continue
    return None


def search(z, query, limit=10, exts=TEXTY):
    args = ["search", query, "--json", "--count", str(limit)]
    for e in exts:
        args += ["--ext", e]
    rc, out, err = run_zlib(z, args)
    if rc == 3:
        return "LOGIN", None, err
    if rc == 4:
        return "NET", None, err or out
    data = parse_json(out)
    if not data:
        return "BAD", None, (err or out)[:200]
    books = data.get("books") or data.get("results") or []
    return "OK", books, None


def book_ext(b):
    for k in ("extension", "ext", "format"):
        v = b.get(k)
        if isinstance(v, str) and v.lower() in TIER_ORDER:
            return v.lower()
    name = b.get("name") or b.get("title") or ""
    m = re.search(r"\.(epub|azw3|mobi|pdf)$", name, re.I)
    return m.group(1).lower() if m else "?"


def size_mb(b):
    for k in ("size", "filesize", "bytes"):
        v = b.get(k)
        if isinstance(v, (int, float)) and v:
            # zlib 给的是字节；个别版本给 MB
            return round(v / 1048576, 2) if v > 1048576 else round(float(v), 2)
    return None


def rank(b):
    return (TIER_ORDER.get(book_ext(b), 9), size_mb(b) or 1e9)


def fmt(b):
    ident = b.get("id") or b.get("book_id") or ""
    h = b.get("hash") or ""
    full = f"{ident}:{h}" if h else str(ident)
    return {
        "key": full,
        "title": b.get("title") or b.get("name") or "未知",
        "author": b.get("author") or "未知",
        "year": b.get("year") or "未知",
        "ext": book_ext(b),
        "size": size_mb(b),
    }


def cmd_pick(z, args):
    st, books, err = search(z, args.query, args.limit)
    if st == "LOGIN":
        print("未登录（exit 3）：先跑 `zlib login` 或 zlib-pool.ps1 -Mode init。")
        return 3
    if st == "NET":
        print(f"网络/域名不通（exit 4）：{err}")
        print("先换域名（ZLIB_DOMAIN=https://article.sk 或 https://zlib.bz），再看 profile 额度。")
        return 4
    if st == "BAD":
        print(f"搜索输出不是合法 JSON：{err}")
        return 5
    if not books:
        print(f"限格式（{', '.join(TEXTY)}）下没有命中：「{args.query}」")
        print("下一步按顺序换键：作者名 → 原书名 → ISBN → 合集名；仍空再去官网/SEC 直取。")
        return 0
    rows = [fmt(b) for b in sorted(books, key=rank)]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(f"命中 {len(rows)} 条（按甲档优先、同档取小排）")
    print(f"{'格式':<6}{'大小MB':>7}  {'年份':<6}{'作者':<18}书名")
    for r in rows:
        print(f"{r['ext']:<6}{(r['size'] if r['size'] is not None else '-'):>7}  {str(r['year']):<6}{str(r['author'])[:16]:<18}{r['title']}")
        print(f"      key={r['key']}")
    print("\n下一步：python zlib-get.py get \"%s\" --id %s" % (args.query, rows[0]["key"]))
    return 0


def verify_epub(path):
    if not zipfile.is_zipfile(path):
        return False, "不是合法 zip（下载被截断）"
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad:
                return False, f"zip 内 {bad} 校验失败"
            names = zf.namelist()
            if "mimetype" in names:
                mt = zf.read("mimetype").decode("utf-8", "replace").strip()
                if mt != "application/epub+zip":
                    return False, f"mimetype 不对：{mt}"
            if not any(n.lower().endswith((".xhtml", ".html", ".htm")) for n in names):
                return False, "zip 里没有正文 html"
        return True, "zip 完整，mimetype 正常"
    except Exception as e:
        return False, f"解包失败：{e}"


def ensure_quota(z):
    """下载前查当前账号额度；为 0 就尝试切号。"""
    rc, out, _ = run_zlib(z, ["profile", "--json"], timeout=60)
    if rc == 3:
        print("当前未登录（exit 3）。")
        return False
    prof = parse_json(out)
    if not prof:
        print("profile 读不出来（非 JSON），继续尝试下载。")
        return True
    remain = prof.get("daily_remaining")
    print(f"当前账号 {prof.get('email')} 剩余 {remain}/{prof.get('daily_allowed')}")
    if isinstance(remain, int) and remain <= 0:
        pool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zlib-pool.ps1")
        if os.path.exists(pool):
            print("额度为 0，尝试切号…")
            subprocess.run(["pwsh", "-NoProfile", "-File", pool, "-Mode", "next"], check=False)
            time.sleep(4)
            rc2, out2, _ = run_zlib(z, ["profile", "--json"], timeout=60)
            p2 = parse_json(out2)
            if p2 and isinstance(p2.get("daily_remaining"), int) and p2["daily_remaining"] > 0:
                print(f"已切到 {p2.get('email')}，剩余 {p2['daily_remaining']}")
                return True
        print("全池今日无额度：报『今天没额度』，不要判定这本书不存在。")
        return False
    return True


def cmd_get(z, args):
    key = args.id
    books = None
    if not key:
        st, books, err = search(z, args.query, args.limit)
        if st == "LOGIN":
            print("未登录（exit 3）：先 `zlib login`。")
            return 3
        if st in ("NET", "BAD"):
            print(f"搜索失败（{st}）：{err}")
            return 4
        if not books:
            print("限格式下没有命中，不要直接判『没有』：换作者名/原书名/ISBN/合集名再搜。")
            return 0
        books = sorted(books, key=rank)
        key = fmt(books[0])["key"]
        cand = fmt(books[0])
        print(f"选中 {cand['title']} · {cand['author']} · {cand['ext']} · {cand['size']} MB")
        print(f"key={key}")
    if not ensure_quota(z):
        return 4

    outdir = args.dir or os.path.join(HOME, "Downloads")
    os.makedirs(outdir, exist_ok=True)
    dl = ["download", key, "--json"]
    if args.dir:
        dl += ["--dir", args.dir]
    rc, out, err = run_zlib(z, dl, timeout=300)
    data = parse_json(out) or {}
    path = data.get("path") or data.get("file")
    if rc != 0 or not path:
        msg = (err or out or "").strip()
        if "no file link" in msg.lower():
            print("EAPI 拿不到取件链接 —— 这是账号问题，先换号再换域名：")
            print("  pwsh -NoProfile -File zlib-pool.ps1 -Mode next")
        elif rc == 5:
            print("已保存但投递失败（exit 5），不要重下。")
        else:
            print(f"下载失败 exit={rc}：{msg[:200]}")
        print("纪律：同一 ID 连续失败两次，先换号再换域名；换完仍失败才判不可取。")
        return rc or 1

    size = os.path.getsize(path) if os.path.exists(path) else 0
    print(f"落地 {path}（{size/1048576:.2f} MB）")

    ext = (path.rsplit(".", 1)[-1] if "." in path else "").lower()
    if ext == "epub":
        ok, why = verify_epub(path)
        print(("完整性：" + why) if ok else ("完整性不合格：" + why))
        if not ok:
            print("删掉重下一次（最多三次，每次换号）：")
            print(f"  Remove-Item '{path}'; python zlib-get.py get \"{args.query or key}\"")
            return 6
    elif ext in ("azw3", "mobi"):
        print("完整性：azw3/mobi 无法用 zip 校验，交给 Calibre；Calibre 不在就跳过并记账。")

    tier_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extract.py")
    if os.path.exists(tier_py):
        print("—— 判档 ——")
        cp = subprocess.run([sys.executable, tier_py, "--tier", path], check=False)
        return cp.returncode
    return 0


def cmd_search(z, args):
    exts = tuple(args.ext) if args.ext else TEXTY
    st, books, err = search(z, args.query, args.limit, exts)
    if st != "OK":
        print(f"搜索失败（{st}）：{err}")
        return 3 if st == "LOGIN" else 4
    for b in sorted(books, key=rank):
        print(json.dumps(fmt(b), ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="zlib 取件闸门")
    ap.add_argument("--domain", help="临时指定登录/检索域名")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("pick", help="只搜不下，按甲档优先排序")
    p1.add_argument("query")
    p1.add_argument("--limit", type=int, default=10)
    p1.add_argument("--json", action="store_true")

    p2 = sub.add_parser("get", help="下最小份，验完整性，当场判档")
    p2.add_argument("query", nargs="?")
    p2.add_argument("--id", help="直接给 id:hash")
    p2.add_argument("--dir")
    p2.add_argument("--limit", type=int, default=10)

    p3 = sub.add_parser("search", help="原始搜索结果")
    p3.add_argument("query")
    p3.add_argument("--limit", type=int, default=10)
    p3.add_argument("--ext", nargs="*")

    args = ap.parse_args()
    z = find_zlib()
    if not z:
        print("缺 zlib.exe：候选路径与 PATH 都没有。winget install heartleo.zlib -e 后重试。")
        return 0
    proxy = apply_env(args.domain)
    print(f"[zlib] {z}")
    print(f"[代理] {proxy or '未设置（境外站点可能直连失败）'}")
    if args.cmd == "pick":
        return cmd_pick(z, args)
    if args.cmd == "get":
        return cmd_get(z, args)
    return cmd_search(z, args)


if __name__ == "__main__":
    sys.exit(main())
