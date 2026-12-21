#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去重与台账：只认 (作者, 书名)，永不认文件名。

用法：
  python ledger.py check "迈克尔·波特" "竞争战略"          # 查重（含库内目录与台账）
  python ledger.py add   "迈克尔·波特" "竞争战略" "D:\\Book\\money\\_一手\\迈克尔·波特·竞争战略" \
        --chars 412600 --zh 398120 --source "epub·zlib" --tier 甲
  python ledger.py dupes                                   # 列出库内同键并列的目录
  python ledger.py index                                   # 把目录键导出成 json，供批量比对

为什么不用文件名：120 个公司文献目录里《20XX 致股东信.md》高度同名，按文件名判重
已整片删错三次、共 9 个目录。键必须是 (作者, 书名) 归一化后的结果。
"""
import argparse
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LIB = r"D:\Book\money\_一手"
LEDGER = r"D:\Book\_入库台账.md"
LEDGER_HEAD = [
    "# 入库台账",
    "",
    "一行一本，键为 (作者, 书名)。档位：甲 epub / 乙 PDF 文本层 / 丙 扫描件 / 丁 OCR。",
    "",
    "| 作者 | 书名 | 目录 | 字符数 | 来源 | 档位 | 日期 |",
    "|---|---|---|---|---|---|---|",
]

BRACKET_NOISE = re.compile(r"（[^）]*(珍藏|修订|套装|第[一二三四五六七八九十\d]+版|全集|合订)[^）]*）|"
                           r"\([^)]*(annotated|illustrated|reprint|edition)[^)]*\)", re.I)
PUNCT = re.compile(r"[\s\-—_·・:：,，.。;；!！?？'\"“”‘’()（）\[\]【】<>《》/\\|~*]+")
ARTICLES = re.compile(r"^(the|a|an)\s+", re.I)


def to_simplified(s):
    try:
        import zhconv
        return zhconv.convert(s, "zh-cn")
    except Exception:
        return s


def norm(s):
    if not s:
        return ""
    s = to_simplified(str(s)).strip()
    s = BRACKET_NOISE.sub("", s)
    s = s.replace("｜", "·")
    s = ARTICLES.sub("", s)
    s = PUNCT.sub("", s)
    return s.lower()


def key_of(author, title):
    return (norm(author), norm(title))


GENERIC_TITLE = re.compile(
    r"^(主席报告|董事会主席报告|致股东信|股东信|年报|年度报告|年报致辞|致辞|季报|"
    r"货币政策执行报告|金融稳定报告|中国金融稳定报告|fomc声明与纪要|褐皮书|"
    r"10-?k年报|10k|annualreport|lettertoshareholders|chairmansletter|letter|"
    r"年报全文|年报致辞)$", re.I)


def parse_dir(name):
    """作者里本来就可能带 `·`（迈克尔·波特），所以从**最后一个** `·` 切：
    前面全是作者，最后一段是书名。比按第一个 `·` 切可靠得多。"""
    n = name.strip()
    if "·" not in n:
        return "", n
    i = n.rfind("·")
    return n[:i], n[i + 1:]


def dir_key(name):
    a, t = parse_dir(name)
    return key_of(a, t)


def read_ledger():
    rows = []
    if not os.path.exists(LEDGER):
        return rows
    with open(LEDGER, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) < 7 or cells[0] in ("作者", "---"):
                continue
            rows.append(cells)
    return rows


def scan_lib(root=LIB):
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if not os.path.isdir(p) or name.startswith(("_", ".")):
            continue
        a, t = parse_dir(name)
        out.append({"dir": name, "path": p, "author": a, "title": t,
                    "nkey": key_of(a, t), "nra": norm(a), "nrt": norm(t)})
    return out


def sim(a, b):
    """同书判定的相似度：书名归一化后的相似比 + 包含关系。译名变体（莱斯/里斯）只能靠这个抓。"""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) >= 6 and len(b) >= 6 and (a in b or b in a):
        return 0.92
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def cmd_check(args):
    a, t = key_of(args.author, args.title)
    if not a or not t:
        print("作者或书名归一化后为空，检查输入（如作者写了『佚名』也要保留）")
        return 2
    hits, near = [], []
    for row in scan_lib(args.root):
        whole = norm(row["dir"])
        # 严判：目录名 = 作者 + 书名（作者带 `·` 时按首段切会错，所以直接比整串）
        if row["nkey"] == a + "|" + t or whole == a + t:
            hits.append(("目录", row["dir"], row["path"]))
        elif not hits and sim(t, row["nrt"]) >= 0.75:
            near.append((round(sim(t, row["nrt"]), 2), row["dir"], row["path"]))
    for cells in read_ledger():
        if key_of(cells[0], cells[1]) == (a, t):
            hits.append(("台账", f"{cells[0]}·{cells[1]}", cells[2]))
    print(f"归一化键：{a} | {t}")
    if hits:
        print(f"命中 {len(hits)} 处 —— 不许新增，先按下面处置：")
        for kind, name, path in hits:
            print(f"  [{kind}] {name}  {path}")
        print("处置：保留字符数多的那份；另一份移入 D:\\Book\\_tmp\\dedupe\\，原目录不动不删，等人工确认。")
        return 1
    if near:
        near.sort(reverse=True)
        print(f"没有精确命中，但书名相近 {len(near)} 个 —— 很可能是同一本的译本差异，先人工比对：")
        for s, name, path in near[:8]:
            print(f"  {s}  {name}")
        print("处置：确认同一本就走并列流程；确认不同的书再加限定词入库。")
        return 1
    print("未命中：可以入库（仍要过 G0 一手判据）。")
    return 0


def ensure_ledger():
    if not os.path.exists(LEDGER):
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "w", encoding="utf-8") as f:
            f.write("\n".join(LEDGER_HEAD) + "\n")
        print(f"新建台账：{LEDGER}")


def cmd_add(args):
    a, t = key_of(args.author, args.title)
    if not a or not t:
        print("作者或书名归一化后为空，拒绝写入")
        return 2
    for row in scan_lib(args.root):
        if row["key"] == (a + "|" + t) and os.path.abspath(row["path"]) != os.path.abspath(args.dir):
            print(f"库里已有同键目录：{row['dir']} —— 不许并列入库")
            return 1
    for cells in read_ledger():
        if key_of(cells[0], cells[1]) == (a, t):
            if not args.force:
                print(f"台账已有：{cells[0]}·{cells[1]}（{cells[3]} 字符）—— 需要覆盖请加 --force")
                return 1
            print(f"台账已有同键，--force 覆盖记账（原目录不会被删）")
    ensure_ledger()
    date = args.date or __import__("datetime").date.today().isoformat()
    line = f"| {args.author} | {args.title} | {args.dir} | {args.chars} | {args.source} | {args.tier} | {date} |"
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print("已记账：" + line)
    return 0


def cmd_dupes(args):
    rows = scan_lib(args.root)
    groups = {}
    for row in rows:
        groups.setdefault(row["nkey"], []).append(row["dir"])
    dup = {k: v for k, v in groups.items() if len(v) > 1}
    # 模糊层：同书两套译本的作者写法常不同（莱斯/里斯），精确键抓不到。
    # 但「主席报告」「致股东信」这类通用标题必须靠公司名区分，否则全库互配。
    fuzzy = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            r1, r2 = rows[i], rows[j]
            if r1["nkey"] == r2["nkey"]:
                continue
            if GENERIC_TITLE.match(r1["nrt"]) and GENERIC_TITLE.match(r2["nrt"]):
                continue
            st = sim(r1["nrt"], r2["nrt"])
            if st < 0.75:
                continue
            sa = sim(r1["nra"], r2["nra"])
            if sa >= 0.5 or st >= 0.9:
                fuzzy.append((round((st + sa) / 2, 2), st, sa, r1["dir"], r2["dir"]))
    fuzzy.sort(reverse=True)

    print(f"扫描 {len(rows)} 个目录（键 = 归一化后 (作者, 书名)，作者按最后一个 `·` 切）")
    if dup:
        print(f"\n精确同键 {len(dup)} 组：")
        for k, dirs in sorted(dup.items(), key=lambda x: -len(x[1])):
            print(f"  {k}")
            for d in dirs:
                print(f"    - {d}")
    else:
        print("精确同键 0 组。")
    if fuzzy:
        print(f"\n书名相似 {len(fuzzy)} 对（机器初筛含误判，必须人工确认）：")
        for sc, st, sa, d1, d2 in fuzzy[:80]:
            print(f"  综合{sc} 书{st} 人{sa}  {d1}  ⟷  {d2}")
    if not dup and not fuzzy:
        print("没发现并列。")
        return 0
    print("\n处置：只移不改名，移入 D:\\Book\\_tmp\\dedupe\\，保留字符数多的；删除必须写理由与恢复手段。")
    return 1


def cmd_backfill(args):
    """回填台账：只写能实测的字段（目录、字符数）。来源与档位当年没记过，一律写
    未记 / 未评，不许猜 —— 台账的价值是"键齐全"，不是"字段好看"。"""
    import datetime
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = scan_lib(args.root)
    if not rows:
        print(f"没有可用目录：{args.root}")
        return 1
    today = datetime.date.today().isoformat()
    recs, empty = [], []
    for r in rows:
        chars = zh = n = 0
        for f in sorted(os.listdir(r["path"])):
            fp = os.path.join(r["path"], f)
            if not f.lower().endswith(".md") or f.startswith("_目录") or not os.path.isfile(fp):
                continue
            n += 1
            with open(fp, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            chars += len(re.sub(r"\s", "", text))
            zh += len(re.findall(r"[\u4e00-\u9fff]", text))
        if n == 0:
            empty.append(r["dir"])
        recs.append((r["author"] or "—", r["title"].replace("|", "/"), r["dir"], chars, "未记", "未评", today))
    total = sum(x[3] for x in recs)
    print(f"目录 {len(recs)} 个 · 字符 {total:,} · 无 md 的目录 {len(empty)}")
    if empty:
        print("  无正文目录：" + "、".join(empty[:8]) + ("…" if len(empty) > 8 else ""))
    if args.dry:
        print("--dry：只看不写")
        return 0
    ensure_ledger()
    with open(LEDGER, "w", encoding="utf-8") as f:
        f.write("# 入库台账 · (作者, 书名) 为准\n\n")
        f.write("| 作者 | 书名 | 目录 | 字符数 | 来源 | 档位 | 日期 |\n")
        f.write("|---|---|---|---|---|---|---|\n")
        for x in recs:
            f.write("| " + " | ".join(str(i) for i in x) + " |\n")
    print(f"已回填 {len(recs)} 行 → {LEDGER}（来源=未记、档位=未评，未逐本判档）")
    return 0


def cmd_index(args):
    rows = scan_lib(args.root)
    out = os.path.join(r"D:\Book\_tmp\dedupe")
    os.makedirs(out, exist_ok=True)
    p = os.path.join(out, "dirkeys.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"导出 {len(rows)} 个目录键 → {p}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="(作者,书名) 去重与台账")
    ap.add_argument("--root", default=LIB, help="扫描的库目录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check")
    c.add_argument("author")
    c.add_argument("title")

    a = sub.add_parser("add")
    a.add_argument("author")
    a.add_argument("title")
    a.add_argument("dir")
    a.add_argument("--chars", required=True)
    a.add_argument("--zh", default="")
    a.add_argument("--source", required=True)
    a.add_argument("--tier", required=True, choices=["甲", "乙", "丙", "丁"])
    a.add_argument("--date", default=None)
    a.add_argument("--force", action="store_true")

    sub.add_parser("dupes")
    b = sub.add_parser("backfill", help="用现有库回填台账（来源/档位写未记/未评）")
    b.add_argument("--root", default=LIB)
    b.add_argument("--dry", action="store_true")
    sub.add_parser("index")

    args = ap.parse_args()
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "add":
        return cmd_add(args)
    if args.cmd == "dupes":
        return cmd_dupes(args)
    if args.cmd == "backfill":
        return cmd_backfill(args)
    return cmd_index(args)


if __name__ == "__main__":
    sys.exit(main())
