#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""丁档 OCR：只做用户点名批准的书，产物必须带 frontmatter 标记。

用法（两步，第一步是闸门）：
  python ocr-one.py "扫描.pdf" --title "书名" --pages 1-3
      → 不写任何文件，只渲染并 OCR 第 1 页实测耗时，报"页数 × 每页耗时 = 合计"
  python ocr-one.py "扫描.pdf" --title "书名" --yes [--pages 1-200] [--out 目录] [--keep-images]

红线：
  - 没有 --yes 不跑批，只报耗时等人点头；
  - 产物首行 frontmatter 固定 ocr: true / qa: 未校对 / source: scan-pdf；
  - 手稿、手写提纲、叠压整版扫描不做文字识别，只出图板（脚本会跳过明显非文字页并记账）。
"""
import argparse
import datetime
import os
import re
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SENT = "。！？：…；」』”\"'》】.!?:;)]"
JUNK = re.compile(r"第\s*\d+\s*页|版权所有|侵权必究|www\.|http[s]?://", re.I)


def parse_pages(spec, total):
    if not spec:
        return 1, total
    if "-" in spec:
        a, b = spec.split("-", 1)
        return max(1, int(a)), min(total, int(b))
    n = int(spec)
    return n, n


def render_page(page, dpi):
    import pymupdf
    pix = page.get_pixmap(dpi=dpi)
    return pix


def ink_ratio(pix):
    """白页/扉页：墨迹占比低于 1% 直接跳过，别浪费 OCR。"""
    import numpy as np
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    gray = arr[:, :, :3].mean(axis=2) if pix.n >= 3 else arr[:, :, 0]
    return float((gray < 200).mean())


def to_lines(result):
    if not result:
        return []
    items = []
    for box, text, score in result:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append((min(ys), min(xs), text.strip(), float(score)))
    items.sort(key=lambda t: (round(t[0] / 12), t[1]))
    return [t[2] for t in items if t[2]]


def join_line(buf, ln):
    """中英混排：中文直接接，英文词之间补空格，行末连字符断词要接回去。"""
    if not buf:
        return ln
    if buf.endswith("-") and ln[:1].islower():
        return buf[:-1] + ln
    if buf[-1:].isascii() and buf[-1:].isalnum() and ln[:1].isascii() and ln[:1].isalnum():
        return buf + " " + ln
    if buf[-1:] in ",;:%" and ln[:1].isascii() and ln[:1].isalnum():
        return buf + " " + ln
    return buf + ln


def merge_paragraphs(pages_lines):
    # 页眉页脚：跨页重复出现的短行（去掉数字后同一串，出现 ≥2 页）
    freq = {}
    for lines in pages_lines:
        for ln in lines:
            key = re.sub(r"\d", "", ln).strip().lower()
            if key and len(key) <= 70:
                freq[key] = freq.get(key, 0) + 1
    drop = {k for k, v in freq.items() if v >= 2}

    paras = []
    for lines in pages_lines:
        buf = ""
        for ln in lines:
            key = re.sub(r"\d", "", ln).strip().lower()
            if (key in drop and len(key) <= 70) or (JUNK.search(ln) and len(ln) < 40):
                continue
            ln = re.sub(r"(?<=[\u4e00-\u9fff])\s+", "", ln)
            buf = join_line(buf, ln)
            if ln[-1:] in SENT:
                paras.append(buf); buf = ""
        if buf:
            if paras and paras[-1][-1:] not in SENT:
                paras[-1] = join_line(paras[-1], buf)
            else:
                paras.append(buf)
    out = []
    for p in paras:
        p = re.sub(r"\s{2,}", " ", p).strip()
        if len(p) >= 2:
            out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--title")
    ap.add_argument("--pages", help="1-3 或 5")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--out")
    ap.add_argument("--yes", action="store_true", help="确认跑批（没有它只报耗时）")
    ap.add_argument("--keep-images", action="store_true")
    args = ap.parse_args()

    import pymupdf
    src = os.path.abspath(args.pdf)
    if not os.path.isfile(src):
        print(f"文件不存在：{src}")
        return 2
    doc = pymupdf.open(src)
    total = len(doc)
    start, end = parse_pages(args.pages, total)
    n = end - start + 1
    title = args.title or os.path.splitext(os.path.basename(src))[0]

    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as e:
        print(f"缺 rapidocr_onnxruntime：{e}")
        print("先 python -m pip install rapidocr-onnxruntime onnxruntime")
        return 3
    engine = RapidOCR()

    # 闸门：只测一页，报真实耗时
    t0 = time.time()
    pix = render_page(doc[start - 1], args.dpi)
    tmp = os.path.join(os.environ.get("TEMP", "."), "_ocr_probe.png")
    pix.save(tmp)
    res, _ = engine(tmp)
    per_page = time.time() - t0
    os.remove(tmp)
    est = per_page * n
    print(f"文件 : {os.path.basename(src)}（共 {total} 页）")
    print(f"范围 : 第 {start}–{end} 页，{n} 页")
    print(f"实测 : 单页 {per_page:.2f} 秒（渲染 + OCR，dpi {args.dpi}）")
    print(f"合计 : 约 {est/60:.1f} 分钟")
    if not args.yes:
        print("\n闸门：没加 --yes，不跑批、不写文件。确认耗时后加 --yes 再执行。")
        print("提醒：丁档只做用户点名的书，默认只 OCR 需要的章，不做全本。")
        return 0

    outdir = args.out or os.path.join(os.path.dirname(src), "_ocr")
    imgs = os.path.join(outdir, "assets")
    os.makedirs(imgs if args.keep_images else outdir, exist_ok=True)

    pages_lines = []
    skipped = []
    t_start = time.time()
    for i in range(start - 1, end):
        pix = render_page(doc[i], args.dpi)
        ratio = ink_ratio(pix)
        if ratio < 0.01:
            skipped.append(i + 1)
            print(f"  第 {i+1} 页墨迹 {ratio*100:.1f}% → 跳过（空白/扉页）")
            continue
        img = os.path.join(imgs if args.keep_images else outdir, f"p{i+1:04d}.png")
        pix.save(img)
        res, _ = engine(img)
        lines = to_lines(res)
        if len(lines) <= 2 and ratio > 0.3:
            skipped.append(i + 1)   # 图多字少：判图板页，不留乱码文字
            print(f"  第 {i+1} 页识别到 {len(lines)} 行且墨迹 {ratio*100:.0f}% → 按图板处理，不出文字")
        else:
            pages_lines.append(lines)
        if not args.keep_images:
            os.remove(img)
        if (i - start + 1) % 10 == 0:
            print(f"  …已处理 {i - start + 2}/{n} 页，用时 {time.time()-t_start:.0f}s")

    paras = merge_paragraphs(pages_lines)
    body = "\n\n".join(paras)
    total_chars = len(re.sub(r"\s", "", body))
    front = (
        "---\n"
        "ocr: true\n"
        "qa: 未校对\n"
        "source: scan-pdf\n"
        f"pages: {end - start + 1}\n"
        "engine: rapidocr-onnxruntime\n"
        f"date: {datetime.date.today().isoformat()}\n"
        "---\n\n"
    )
    note = (f"> OCR 产物，未校对。原件 {os.path.basename(src)} 第 {start}–{end} 页；"
            f"跳过 {len(skipped)} 页（空白或图板：{skipped[:12]}{'…' if len(skipped) > 12 else ''}）。"
            "人名、地名、数字、年份引用前必须回原页核对。\n\n")
    md = front + f"# {title}\n\n" + note + body + "\n"
    safe = re.sub(r'[\\/:*?"<>|]', "_", title)[:100]
    out = os.path.join(outdir, safe + ".md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"\n写出 : {out}")
    print(f"统计 : {total_chars} 字符 · {len(paras)} 段 · 总用时 {time.time()-t_start:.0f}s")
    print("入库前: 必须带上面三行 frontmatter；引用专名前回原页核对。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
