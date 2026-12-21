#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""落地验真：文件存在 ≠ 成功。

用法：
  python verify.py "D:\\Book\\money\\_一手\\某目录"
  python verify.py "某个.md" --json

查七件事：字符数、中文字数、乱码率、空文件、水印/版权残留、章节结构、段落是否黏连；
另查 OCR 标记（ocr: true / qa: 未校对 / source: scan-pdf）是否齐全。
"""
import argparse
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

JUNK = [r"版权所有", r"侵权必究", r"客服热线", r"www\.", r"下载站", r"电子书下载", r"公众号"]
JUNK_RE = re.compile("|".join(JUNK))
SENT = "。！？：…；」』”\"'》】.!?:;)]"
BAD_CHARS = re.compile(r"[\ufffd\u25a1\u25cb\ue000-\uf8ff]")


def md_files(path):
    if os.path.isdir(path):
        return [os.path.join(path, f) for f in sorted(os.listdir(path))
                if f.lower().endswith(".md") and not f.startswith("_目录")]
    return [path]


def analyze(fp):
    with open(fp, encoding="utf-8", errors="replace") as f:
        text = f.read()
    total = len(re.sub(r"\s", "", text))
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    bad = len(BAD_CHARS.findall(text))
    rate = (bad / total * 100) if total else 0
    junk = len(JUNK_RE.findall(text))
    h2 = len(re.findall(r"^## ", text, re.M))
    paras = [p for p in text.split("\n\n") if p.strip() and not p.strip().startswith(("#", "*", ">", "|"))]
    ended = sum(1 for p in paras if p.strip()[-1:] in SENT)
    ratio = round(ended / len(paras) * 100, 1) if paras else 0
    ocr = bool(re.search(r"^ocr:\s*true", text, re.M)) or ("source: scan-pdf" in text)
    qa_marked = "qa: 未校对" in text
    return {
        "file": os.path.basename(fp), "chars": total, "zh": zh,
        "badRate": round(rate, 2), "junk": junk, "h2": h2,
        "paras": len(paras), "paraEndRate": ratio,
        "ocr": ocr, "ocrQA": qa_marked, "bytes": os.path.getsize(fp),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    files = md_files(os.path.abspath(args.path))
    if not files:
        print("没有 md 文件：先确认是不是解析失败，不要当成功")
        return 1

    rows = [analyze(f) for f in files]
    tot_chars = sum(r["chars"] for r in rows)
    tot_zh = sum(r["zh"] for r in rows)
    problems = []
    for r in rows:
        if r["chars"] < 100:
            problems.append(f"{r['file']}：几乎为空（{r['chars']} 字符）")
        if r["badRate"] > 2:
            problems.append(f"{r['file']}：乱码率 {r['badRate']}% > 2%")
        if r["junk"] >= 3:
            problems.append(f"{r['file']}：水印/版权残留 {r['junk']} 处")
        if r["h2"] == 0 and r["chars"] > 3000:
            problems.append(f"{r['file']}：无 ## 章节，结构可能全丢")
        if r["paraEndRate"] < 60 and r["chars"] > 3000:
            problems.append(f"{r['file']}：段落收尾率 {r['paraEndRate']}%，疑似黏连")
        if r["ocr"] and not r["ocrQA"]:
            problems.append(f"{r['file']}：标了 ocr 但缺 qa: 未校对 / source: scan-pdf，不许这样入库")

    summary = {"dir": args.path, "files": len(rows), "chars": tot_chars, "zh": tot_zh,
               "zhRatio": round(tot_zh / tot_chars * 100, 1) if tot_chars else 0,
               "problems": problems, "rows": rows}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print(f"目录 : {args.path}")
        print(f"文件 : {len(rows)} 个 · {tot_chars} 字符 · 中文 {tot_zh}（{summary['zhRatio']}%）")
        for r in rows:
            flag = "OCR" if r["ocr"] else "原生"
            print(f"  {r['file']}  {r['chars']} 字 · ##{r['h2']} · 乱码{r['badRate']}% · 收尾{r['paraEndRate']}% · {flag}")
        if problems:
            print(f"\n不合格 {len(problems)} 项：")
            for p in problems:
                print("  - " + p)
            print("处置：回 G3 重解析补清洗；OCR 件必须带 frontmatter 三行。")
        else:
            print("\n通过：可以进 G4 入库。")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
