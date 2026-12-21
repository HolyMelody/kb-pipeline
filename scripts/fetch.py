#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓网页/附件：curl_cffi 打头（TLS 指纹伪装），urllib 兜底，失败报原因不重试到底。

  python fetch.py "https://www.bhp.com/..." --out D:\\Book\\_tmp\\src --as html
  python fetch.py URL --as md          # 网页转成粗糙 markdown，供阅读与摘录
  python fetch.py URL --status         # 只探状态码（分诊用）

实测（2026-12-21，代理 127.0.0.1:7890）：
  bhp.com        curl_cffi 200 | urllib 报 HTTPError —— 这就是"官网 403"死路被打开的样子
  unilever.com   两者都 200 —— 该条死路已过期，别照旧清单跳过
  nestle.com     curl_cffi 仍 403 —— 需要带会话的浏览器，脚本层解决不了
"""
import argparse
import html
import os
import re
import ssl
import sys
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def get_cffi(url, impersonate="chrome", timeout=30):
    try:
        from curl_cffi import requests as cr
    except Exception as e:
        return None, f"缺 curl_cffi（pip install curl_cffi）：{e}"
    try:
        r = cr.get(url, impersonate=impersonate, timeout=timeout, allow_redirects=True)
        return (r.status_code, r.content, r.headers.get("content-type", "")), None
    except Exception as e:
        return None, f"curl_cffi 异常：{type(e).__name__}: {str(e)[:120]}"


def get_urllib(url, timeout=30):
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"})
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl._create_unverified_context()) as r:
            return (r.status, r.read(), r.headers.get("content-type", "")), None
    except Exception as e:
        return None, f"urllib 异常：{type(e).__name__}: {str(e)[:120]}"


def html_to_md(raw, charset="utf-8"):
    text = raw.decode(charset, errors="replace") if isinstance(raw, bytes) else raw
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", "", text)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n" + "#" * int(m.group(1)) + " " + m.group(2).strip() + "\n", text)
    text = re.sub(r"(?is)<li[^>]*>(.*?)</li>", r"\n- \1", text)
    text = re.sub(r"(?is)</(p|div|tr|table|section)>", "\n\n", text)
    text = re.sub(r"(?is)<a [^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", r"[\2](\1)", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default=None, help="保存目录；不给则打印")
    ap.add_argument("--as", dest="fmt", choices=["html", "md", "raw"], default="md")
    ap.add_argument("--status", action="store_true", help="只探测状态码，curl_cffi 与 urllib 各一次")
    ap.add_argument("--proxy", default=None, help="默认从注册表读 Clash 端口")
    args = ap.parse_args()

    if not args.proxy:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
            srv, _ = winreg.QueryValueEx(k, "ProxyServer")
            args.proxy = f"http://{srv}" if srv and "=" not in srv else None
        except Exception:
            args.proxy = None
    if args.proxy:
        os.environ.setdefault("HTTPS_PROXY", args.proxy)
        os.environ.setdefault("HTTP_PROXY", args.proxy)

    res, err = get_cffi(args.url)
    if res is None:
        print("curl_cffi：" + err)
        res, err = get_urllib(args.url)
        if res is None:
            print("urllib：" + err)
            print("处置：403/ERR 不是死路，是缺浏览器会话；改用带登录态的浏览器再取，别原地重试。")
            return 3

    status, body, ctype = res
    n = len(body)
    print(f"HTTP {status} · {n/1024:.1f} KB · {ctype or '未知类型'}")

    if args.status:
        r2, e2 = get_urllib(args.url)
        print("urllib 对照：" + (f"HTTP {r2[0]}" if r2 else e2))
        return 0 if status == 200 else 3
    if status != 200:
        print("非 200：Cloudflare/防盗链/session 缺失。换浏览器会话或换该品牌中国站同路径。")
        return 3

    if args.fmt == "raw" or ctype.startswith(("application/pdf", "application/zip", "application/octet-stream")):
        data = body
    elif args.fmt == "html":
        data = body.decode("utf-8", errors="replace").encode("utf-8")
    else:
        data = html_to_md(body).encode("utf-8")

    if not args.out:
        sys.stdout.write((data.decode("utf-8", errors="replace")[:4000]))
        return 0

    os.makedirs(args.out, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff._-]", "_", os.path.basename(args.url.split("?")[0]) or "index")
    ext = ".pdf" if ctype.startswith("application/pdf") else (".html" if args.fmt == "html" else ".md")
    if "." not in name:
        name += ext
    path = os.path.join(args.out, name)
    with open(path, "wb") as f:
        f.write(data)
    print(f"保存：{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
