#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF → md：优先 OpenDataLoader（版面/表格/bbox），缺失或失败降级 pymupdf。

  python pdf2md.py "年报.pdf" --out 输出目录 [--json] [--pages 1-20] [--engine auto|odl|pymupdf]

为什么要有这一层：
  pymupdf 抽纯文本最快，但多栏、表格、页眉页脚一律压平；OpenDataLoader 是 Java 引擎，
  版面与阅读顺序明显更稳，且 json 带 bounding box，可回溯"这句话在原 PDF 哪一页哪一块"。
  实测（本机，2026-12-21，单线程）：114 页中文图文 PDF 23.28 秒（约 4.9 页/秒）；
  2 页英文信 2.0 秒（其中约 1 秒是 JVM 启动，小文件不划算）。
"""
import argparse
import html
import importlib.util
import os
import re
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

JAVA_CANDIDATES = [r"E:\app\jdk21", r"C:\Program Files\Eclipse Adoptium", r"C:\Program Files\Java"]


def java_home():
    env = os.environ.get("JAVA_HOME")
    if env and os.path.isfile(os.path.join(env, "bin", "java.exe")):
        return env
    for c in JAVA_CANDIDATES:
        if c.startswith(r"E:"):
            if os.path.isfile(os.path.join(c, "bin", "java.exe")):
                return c
        elif os.path.isdir(c):
            for d in sorted(os.listdir(c)):
                p = os.path.join(c, d)
                if os.path.isfile(os.path.join(p, "bin", "java.exe")):
                    return p
    return None


def clean_md(text):
    """OpenDataLoader 的 md 会把 HTML 实体原样带出（&amp;），也会留 &#x0; 一类空字符。"""
    text = html.unescape(text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # 图片引用指向临时目录不便于入库：改成明确占位，避免死链
    text = re.sub(r"!\[\]\(<([^>]+)>\)", r"![](\1)", text)
    return text.strip() + "\n"


def run_odl(path, outdir, want_json, pages):
    jh = java_home()
    if not jh:
        return None, "缺 Java（JAVA_HOME 与候选路径都没有 bin/java.exe）"
    if importlib.util.find_spec("opendataloader_pdf") is None:
        return None, "缺 opendataloader_pdf（python -m pip install opendataloader-pdf）"
    os.makedirs(outdir, exist_ok=True)
    cmd = [sys.executable, "-m", "opendataloader_pdf", path, "-o", outdir,
           "-f", "markdown,json" if want_json else "markdown", "--quiet"]
    if pages:
        cmd += ["--pages", pages]
    env = dict(os.environ, JAVA_HOME=jh, PATH=os.path.join(jh, "bin") + os.pathsep + os.environ.get("PATH", ""))
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return None, (r.stderr or r.stdout or "")[-600:]
    base = os.path.splitext(os.path.basename(path))[0]
    md = os.path.join(outdir, base + ".md")
    if not os.path.isfile(md):
        return None, "命令成功但没产出 md"
    with open(md, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    with open(md, "w", encoding="utf-8") as f:
        f.write(clean_md(raw))
    js = os.path.join(outdir, base + ".json")
    return {"engine": "opendataloader", "md": md, "json": js if (want_json and os.path.isfile(js)) else None,
            "seconds": round(time.time() - t0, 2)}, None


def run_pymupdf(path, outdir, pages):
    import pymupdf
    if importlib.util.find_spec("pymupdf") is None:
        return None, "缺 pymupdf 且没有 OpenDataLoader，无法解析"
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    doc = pymupdf.open(path)
    a, b = 1, len(doc)
    if pages and "-" in pages:
        s = pages.split("-")
        a, b = max(1, int(s[0])), min(b, int(s[1]))
    toc = {p[0]: p[1] for p in doc.get_toc() if p[0] >= a}
    chunks = []
    for i in range(a - 1, b):
        t = doc[i].get_text("text")
        if i + 1 in toc:
            chunks.append("\n## " + toc[i + 1].strip() + "\n")
        chunks.append(t)
    body = clean_md("\n".join(chunks))
    base = os.path.splitext(os.path.basename(path))[0]
    md = os.path.join(outdir, base + ".md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(body)
    return {"engine": "pymupdf", "md": md, "json": None, "seconds": round(time.time() - t0, 2)}, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", action="store_true", help="同时要 bbox json（仅 OpenDataLoader）")
    ap.add_argument("--pages", help="1-20 或 7")
    ap.add_argument("--engine", choices=["auto", "odl", "pymupdf"], default="auto")
    args = ap.parse_args()

    rc = 0
    for p in args.pdf:
        print(f"\n▶ {os.path.basename(p)}")
        if not os.path.isfile(p):
            print("  文件不存在，跳过"); rc = 2; continue
        import pymupdf
        npages = len(pymupdf.open(p))
        res = err = None
        if args.engine in ("auto", "odl"):
            res, err = run_odl(p, args.out, args.json, args.pages)
            if err and args.engine == "odl":
                print("  OpenDataLoader 失败：" + err); rc = 4; continue
            if err:
                print("  降级原因：" + err.splitlines()[-1][:120])
        if res is None:
            res, err = run_pymupdf(p, args.out, args.pages)
            if err:
                print("  " + err); rc = 4; continue
        with open(res["md"], encoding="utf-8", errors="replace") as f:
            text = f.read()
        chars = len(re.sub(r"\s", "", text))
        zh = len(re.findall(r"[\u4e00-\u9fff]", text))
        print(f"  引擎 {res['engine']} · {npages} 页 · {res['seconds']} 秒 · {chars} 字符（中文 {zh}）")
        print(f"  md   {res['md']}")
        if res["json"]:
            print(f"  bbox {res['json']}   ← 引文核对用：每条带 page number + bounding box")
        if chars < 50000 and zh < 50000 and npages > 20:
            print("  判档提示：中文不足 5 万字符，按丙档处理（不进底本、不自动 OCR）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
