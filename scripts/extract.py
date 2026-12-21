#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析：epub/azw3/mobi → md，PDF 文本层 → md；--tier 只判档不动手。

用法：
  python extract.py --tier "书.epub"                 # 只报字符数与档位，退出码 0/3
  python extract.py "书.epub" --out D:\\Book\\_tmp\\econ\\out
  python extract.py "年报.pdf" --out ... --title "某公司 2024 年报"

判档口径（不让步）：
  中文正文 < 5 万字符 → 丙（扫描件/无文本层/节选本），不自动 OCR；
  英文或双语 PDF 用总字符 ≥ 15 万兜底，理由里写清用的是哪条。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ZH_MIN = 50000
TOTAL_MIN_EN = 150000
EXT_KIND = {".epub": "epub", ".azw3": "azw3", ".mobi": "mobi", ".pdf": "pdf"}

CALIBRE_CANDIDATES = [
    r"C:\Program Files\Calibre2\ebook-convert.exe",
    r"C:\Program Files (x86)\Calibre2\ebook-convert.exe",
]

# 必须清掉的东西：版权页、水印、导流、下载站（中英双语，缺一类就会漏一类）
JUNK_PATTERNS = [
    r"版权所有[，,、 ]*侵权必究", r"侵权必究", r"版权所有", r"客服热线", r"客服电话",
    r"ISBN\s*[:：]?\s*\d", r"出版发行", r"出版社", r"责任编辑", r"封面设计",
    r"www\.", r"http[s]?://", r"下载站", r"电子书下载", r"公众号", r"微信号",
    r"QQ\s*群", r"仅供[^，。]{0,10}使用", r"内部资料", r"禁止转载", r"扫码",
    r"本书由.*制作", r"更多电子书", r"免费下载",
    r"All rights reserved", r"Published in the United States", r"Library of Congress",
    r"Cataloging-in-Publication", r"Printed in the United States", r"Book design by",
    r"Cover design by", r"trademark", r"registered trademark", r"no part of this",
    r"Special editions", r"special discounts", r"Premium Sales",
]
JUNK_RE = re.compile("|".join(JUNK_PATTERNS), re.I)
# 纯版式残留（如 v3.1、ISBN 行、单独一个页码）：短且无句读
LAYOUT_RE = re.compile(r"^(v\d+(\.\d+)*|\d+|[ivxlc]{1,6})$", re.I)
SENT_END = "。！？：…；」』”\"'》】)"
SENT_END_LATIN = ".!?:;)]\"'"
HEADING_TAGS = {"h1": 2, "h2": 2, "h3": 3, "h4": 3, "h5": 4, "h6": 4}


def count_chars(text):
    total = len(re.sub(r"\s", "", text))
    zh = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", text))
    return total, zh


def find_calibre():
    for p in CALIBRE_CANDIDATES:
        if os.path.isfile(p):
            return p
    return shutil.which("ebook-convert") or shutil.which("ebook-convert.exe")


# ---------------- epub ----------------
def epub_blocks_via_ebooklib(path):
    try:
        import ebooklib
        from ebooklib import epub
        from lxml import html as LH
    except Exception:
        return None
    book = epub.read_epub(path, options={"ignore_ncx": True})
    blocks = []
    for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        name = (item.get_name() or "").lower()
        if any(k in name for k in ("nav", "toc", "contents", "cover")):
            continue
        try:
            tree = LH.fromstring(item.get_content())
        except Exception:
            continue
        blocks.extend(_blocks_from_tree(tree))
    return blocks


def epub_blocks_manual(path):
    """没装 ebooklib 时的备路：zipfile + lxml 手解。"""
    from lxml import html as LH
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".xhtml", ".html", ".htm"))]
        names.sort()
        blocks = []
        for n in names:
            try:
                tree = LH.fromstring(zf.read(n))
            except Exception:
                continue
            blocks.extend(_blocks_from_tree(tree))
    return blocks


def _join_inline(el):
    """按 inline 节点取文本：中文不插空格，英文补一个空格，避免 'ThielAll rights' 这种粘连。"""
    parts = [(p or "").strip() for p in el.itertext()]
    parts = [p for p in parts if p]
    if not parts:
        return ""
    s = " ".join(parts)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"\s+([，。！？：；、）》”])", r"\1", s)
    s = re.sub(r"（\s+", "（", s)
    # 首字下沉（drop cap）常被拆成两个节点："E VERY MOMENT" → "EVERY MOMENT"
    s = re.sub(r"^([A-Z])\s+([A-Z]{2,})", r"\1\2", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def _blocks_from_tree(tree):
    out = []
    body = tree.body if tree.body is not None else tree
    # 整页目录/导航：链接多、正文少，直接丢弃
    links = body.xpath("//a")
    text_len = len((body.text_content() or "").strip())
    if len(links) >= 15 and text_len < 1500:
        return out
    for el in body.iter():
        tag = (el.tag or "").lower() if isinstance(el.tag, str) else ""
        if tag in HEADING_TAGS:
            txt = _join_inline(el)
            if txt:
                out.append(("#" * HEADING_TAGS[tag], txt))
        elif tag in ("p", "blockquote", "li", "dd"):
            txt = _join_inline(el)
            if txt:
                out.append(("p", txt))
    dedup = []
    for b in out:
        if dedup and dedup[-1] == b:
            continue
        dedup.append(b)
    return dedup


def epub_title(path, fallback):
    try:
        import ebooklib
        from ebooklib import epub
        book = epub.read_epub(path, options={"ignore_ncx": True})
        t = book.get_metadata("DC", "title")
        names = book.get_metadata("DC", "creator")
        title = t[0][0].strip() if t and t[0] and t[0][0] else None
        author = names[0][0].strip() if names and names[0] and names[0][0] else None
        return title or fallback, author
    except Exception:
        return fallback, None


# ---------------- PDF ----------------
def pdf_extract(path):
    import pymupdf
    doc = pymupdf.open(path)
    npages = len(doc)
    raw_pages = []
    for i in range(npages):
        raw_pages.append(doc[i].get_text("text"))

    # 页眉页脚：出现在 ≥30% 页面上的短行
    from collections import Counter
    c = Counter()
    for p in raw_pages:
        lines = [l.strip() for l in p.splitlines() if l.strip()]
        for l in lines[:2] + lines[-2:]:
            if 0 < len(l) <= 40 and not re.match(r"^\d+$", l):
                c[l] += 1
    thr = max(3, int(npages * 0.3))
    headers = {l for l, n in c.items() if n >= thr}

    toc = doc.get_toc() or []
    page_titles = {}
    for lvl, title, page in toc:
        if page and page >= 1:
            page_titles.setdefault(min(page, npages), []).append((lvl, title.strip()))

    blocks = []
    for idx, p in enumerate(raw_pages, start=1):
        for lvl, t in page_titles.get(idx, []):
            blocks.append(("#" * (2 if lvl <= 1 else 3), t))
        paras = []
        buf = []
        for line in p.splitlines():
            s = line.strip()
            if not s:
                if buf:
                    paras.append("".join(buf) if _is_cjk_line(buf[0]) else " ".join(buf))
                    buf = []
                continue
            if s in headers or re.match(r"^\d+$", s) or JUNK_RE.search(s):
                continue
            buf.append(s)
        if buf:
            paras.append("".join(buf) if _is_cjk_line(buf[0]) else " ".join(buf))
        for para in paras:
            if len(para) > 1:
                blocks.append(("p", para))
    return blocks, npages


def _is_cjk_line(s):
    return bool(re.search(r"[\u4e00-\u9fff]", s))


# ---------------- azw3 / mobi ----------------
def convert_with_calibre(path):
    cal = find_calibre()
    if not cal:
        return None, "缺 Calibre（ebook-convert），azw3/mobi 无法解析；跳过并记账，不阻塞 epub/PDF"
    tmp = tempfile.mkdtemp(prefix="kb-conv-")
    out = os.path.join(tmp, "out.epub")
    cp = subprocess.run([cal, path, out, "--quiet"], capture_output=True, text=True)
    if cp.returncode != 0 or not os.path.exists(out):
        return None, f"Calibre 转换失败：{(cp.stderr or cp.stdout)[:200]}"
    blocks = epub_blocks_via_ebooklib(out) or epub_blocks_manual(out)
    return blocks, f"Calibre 转换成功（{tmp}）"


# ---------------- 组装 ----------------
def build_md(title, author, blocks, src, extra_notes=None):
    lines = [f"# {title}", ""]
    meta = f"*来源：{src}"
    if author:
        meta += f"｜作者：{author}"
    meta += "*"
    lines += [meta, ""]
    for note in (extra_notes or []):
        lines += [f"> {note}", ""]
    prev_heading = None
    for kind, text in blocks:
        if kind.startswith("#"):
            lines += ["", f"{kind} {text}", ""]
            prev_heading = text
        else:
            lines += [text, ""]
    lines.append("")
    return "\n".join(lines), prev_heading


TOC_TITLES = ("contents", "table of contents", "目录", "目 录", "插图目录")


def clean_blocks(blocks):
    out = []
    in_front = True          # 首个正文标题之前一律算前置页（版权页/献词/广告页）
    for kind, text in blocks:
        t = text.strip()
        if kind.startswith("#"):
            if t.lower() in TOC_TITLES:
                continue
            in_front = False
            out.append((kind, t))
            continue
        if not t or len(t) < 2:
            continue
        if LAYOUT_RE.match(t):
            continue
        if in_front and (JUNK_RE.search(t) or re.search(r"Copyright|Cataloging|credits|All rights", t, re.I)):
            continue
        if JUNK_RE.search(t) and len(t) < 300:
            continue
        out.append((kind, t))
    # 合并相邻未结束段落：中文认中文句末标点，英文认拉丁句末标点，否则整本会被并成一坨
    merged = []
    for kind, text in out:
        if kind == "p" and merged and merged[-1][0] == "p":
            prev = merged[-1][1]
            ends = (prev[-1:] in SENT_END) if _is_cjk_line(prev) else (prev[-1:] in SENT_END_LATIN)
            if (not ends) and len(text) > 8 and not text.startswith(("一、", "二、", "三、", "第", "Chapter")):
                merged[-1] = ("p", prev + ("" if _is_cjk_line(prev) else " ") + text)
                continue
        merged.append((kind, text))
    return merged


def parse(path):
    ext = os.path.splitext(path)[1].lower()
    kind = EXT_KIND.get(ext)
    notes = []
    if kind == "epub":
        blocks = epub_blocks_via_ebooklib(path)
        if blocks is None:
            notes.append("未装 ebooklib，走 zipfile 手工解析（结构可能有损）")
            blocks = epub_blocks_manual(path)
        return blocks, kind, notes
    if kind == "pdf":
        blocks, npages = pdf_extract(path)
        notes.append(f"PDF 共 {npages} 页，已按 TOC 生成章节；页眉页脚按重复行剔除")
        return blocks, kind, notes
    if kind in ("azw3", "mobi"):
        blocks, msg = convert_with_calibre(path)
        if blocks is None:
            return None, kind, [msg]
        notes.append(msg)
        return blocks, kind, notes
    return None, None, [f"不支持的扩展名 {ext}"]


def tier_of(path, kind_hint="book"):
    """kind_hint: book 用 5 万中文字符的底本门槛；letter/official 这类本来就短的一手文本，
    只判『有没有文本层』，不能拿书籍门槛误杀两页的致股东信。"""
    ext = os.path.splitext(path)[1].lower()
    kind = EXT_KIND.get(ext)
    res = {"file": os.path.basename(path), "kind": kind, "docKind": kind_hint}
    if kind == "epub":
        ok, why = True, "epub"
        if not zipfile.is_zipfile(path):
            ok, why = False, "不是合法 zip（下载截断）"
        else:
            try:
                with zipfile.ZipFile(path) as zf:
                    zf.testzip()
                    if "mimetype" in zf.namelist():
                        mt = zf.read("mimetype").decode("utf-8", "replace").strip()
                        if mt != "application/epub+zip":
                            ok, why = False, f"mimetype={mt}"
            except Exception as e:
                ok, why = False, f"解包失败：{e}"
        if not ok:
            res.update(tier="坏件", chars=0, zh=0, reason=why)
            return res, 5
        blocks = epub_blocks_via_ebooklib(path) or epub_blocks_manual(path)
        text = "\n".join(t for _, t in blocks)
        total, zh = count_chars(text)
        res.update(tier="甲", chars=total, zh=zh, reason=why)
        return res, 0
    if kind in ("azw3", "mobi"):
        total, zh = 0, 0
        notes = []
        if find_calibre():
            blocks, msg = convert_with_calibre(path)
            if blocks:
                text = "\n".join(t for _, t in blocks)
                total, zh = count_chars(text)
        else:
            notes.append("缺 Calibre，无法抽字符（档位按格式暂记甲，需装 Calibre 复核）")
        res.update(tier="甲(待核)", chars=total, zh=zh, reason="；".join(notes) or "原生文字层")
        return res, 0
    if kind == "pdf":
        import pymupdf
        doc = pymupdf.open(path)
        total, zh = 0, 0
        for page in doc:
            t = page.get_text("text")
            a, b = count_chars(t)
            total += a; zh += b
        short_doc = kind_hint in ("letter", "official", "annual")
        zh_min = 300 if short_doc else ZH_MIN
        total_min = 300 if short_doc else TOTAL_MIN_EN
        if zh >= zh_min:
            res.update(tier="乙", chars=total, zh=zh,
                       reason=f"中文 {zh} ≥ {zh_min}（{kind_hint} 门槛）")
            return res, 0
        if total >= total_min:
            res.update(tier="乙", chars=total, zh=zh,
                       reason=f"总字符 {total} ≥ {total_min}（{kind_hint} 门槛）")
            return res, 0
        res.update(tier="丙", chars=total, zh=zh,
                   reason=f"中文 {zh} / 总字符 {total} 低于 {kind_hint} 门槛：扫描件或无文本层")
        return res, 3
    res.update(tier="未知", chars=0, zh=0, reason=f"扩展名 {ext} 不在支持范围")
    return res, 5


def main():
    ap = argparse.ArgumentParser(description="epub/azw3/mobi/PDF → md，或只判档")
    ap.add_argument("path")
    ap.add_argument("--tier", action="store_true", help="只判档，不写文件")
    ap.add_argument("--out", help="输出目录")
    ap.add_argument("--title")
    ap.add_argument("--kind", default="book", choices=["book", "letter", "official", "annual"],
                    help="book 用 5 万中文字符门槛；letter/official/annual 只判有没有文本层")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    path = os.path.abspath(args.path)
    if not os.path.isfile(path):
        print(f"文件不存在：{path}")
        return 2

    res, code = tier_of(path, args.kind)
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"文件   : {res['file']}（{res['kind']}）")
        print(f"字符   : {res['chars']} · 中文 {res['zh']}")
        print(f"档位   : {res['tier']}")
        print(f"理由   : {res['reason']}")
        if res["tier"] == "丙":
            print("处置   : 只留页图校勘，不进底本；要文字须换源，或用户点头后走 OCR（先报页数与耗时）")
    if args.tier:
        return code

    blocks, kind, notes = parse(path)
    if blocks is None:
        print("解析失败：" + "；".join(notes))
        return 4
    blocks = clean_blocks(blocks)
    if not blocks:
        print("解析出来是空的：判坏件，回 G3 重下或换源")
        return 6

    title = args.title
    author = None
    if not title:
        if kind == "epub":
            title, author = epub_title(path, os.path.splitext(os.path.basename(path))[0])
        else:
            title = os.path.splitext(os.path.basename(path))[0]

    md, _ = build_md(title, author, blocks, os.path.basename(path), notes)
    total, zh = count_chars(md)
    if zh > 0 and total < ZH_MIN:
        notes.append(f"正文仅 {total} 字符，疑似节选本或解析丢内容，入库前复核")

    outdir = args.out or os.path.join(os.path.dirname(path), "_md")
    os.makedirs(outdir, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", title)[:120]
    outfile = os.path.join(outdir, safe + ".md")
    with open(outfile, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"写出   : {outfile}")
    print(f"统计   : {total} 字符 · 中文 {zh} · {len([b for b in blocks if b[0].startswith('#')])} 个标题")
    return 0


if __name__ == "__main__":
    sys.exit(main())
