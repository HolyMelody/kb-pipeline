#!/usr/bin/env bash
# 老电脑端批处理包装：限额跑、只读日志、失败可重入。
# 在 Windows 本机用 bash 写好后 scp 上去，不在老机器上直接编辑。
#
# 用法（老电脑上，tmux 会话 ai 内）：
#   bash remote-batch.sh /data/books/inbox batch-20261221
#
# 硬规矩（详见 references/server.md）：
#   1. 一律 systemd-run 限额：CPUQuota=60% / MemoryMax=1.5G / MemorySwapMax=0
#   2. 一次只跑一个批，不并发
#   3. 不碰 /data 之外的东西；不 sleep/suspend（已 mask）；不改 nouveau.modeset
#   4. 结果只写 /data/books/out，不写回主库，主库靠 Syncthing 单向收
#   5. 长任务必须进 tmux，否则 ssh 断线就死
set -euo pipefail

SRC="${1:-/data/books/inbox}"
BATCH="${2:-batch-$(date +%Y%m%d-%H%M)}"
OUT="/data/books/out/$BATCH"
LOG="/data/books/out/$BATCH.log"
PY="${PY:-python3}"
CONVERT="${CONVERT:-ebook-convert}"

[ -d "$SRC" ] || { echo "源目录不存在: $SRC" >&2; exit 2; }
mkdir -p "$OUT"

# 已完成的跳过（可重入）：同名 .done 标记
todo=()
while IFS= read -r f; do todo+=("$f"); done < <(find "$SRC" -maxdepth 1 -type f \
  \( -name '*.epub' -o -name '*.azw3' -o -name '*.mobi' -o -name '*.pdf' \) | sort)

echo "批次: $BATCH"
echo "待处理: ${#todo[@]} 个文件"
echo "输出: $OUT"
echo "日志: $LOG"

if [ "${#todo[@]}" -eq 0 ]; then echo "没有待处理文件，退出"; exit 0; fi

# 单文件处理体（在限额 unit 内被调用）
run_one() {
  local f="$1"
  local base; base="$(basename "${f%.*}")"
  local dst="$OUT/$base.md"
  [ -f "$dst.done" ] && { echo "跳过(已完成): $base"; return 0; }
  case "${f##*.}" in
    azw3|mobi)
      if ! command -v "$CONVERT" >/dev/null 2>&1; then
        echo "MISSING $base : 无 ebook-convert，azw3/mobi 跳过记账"; return 0
      fi
      "$CONVERT" "$f" -o "$OUT/$base.epub" >>"$LOG" 2>&1 || { echo "FAIL $base : calibre 转换失败"; return 0; }
      "$PY" /data/books/bin/extract.py "$OUT/$base.epub" --out "$OUT" >>"$LOG" 2>&1 \
        && touch "$dst.done" || echo "FAIL $base : 解析失败"
      ;;
    *)
      "$PY" /data/books/bin/extract.py "$f" --out "$OUT" >>"$LOG" 2>&1 \
        && touch "$dst.done" || echo "FAIL $base : 解析失败"
      ;;
  esac
}
export -f run_one
export OUT LOG PY CONVERT

# 限额执行：一次跑一个批，跑完自动清理 unit
sudo systemd-run --unit="$BATCH" --collect \
  -p CPUQuota=60% -p MemoryMax=1.5G -p MemorySwapMax=0 \
  --same-dir --wait --pipe \
  bash -c 'printf "%s\0" "$@" | while IFS= read -r -d "" f; do run_one "$f"; done' _ "${todo[@]}"

echo "--- 完成 ---"
grep -c '^FAIL' "$LOG" 2>/dev/null || echo "0"
echo "产物: $OUT"
echo "失败重跑：删掉对应 .done 后重跑本脚本；FAIL 行里带书名，按 references/server.md 故障速查分诊"
