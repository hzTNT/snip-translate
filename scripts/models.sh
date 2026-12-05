#!/bin/sh
# 下载 OCR 模型到 tessdata/（装完后 ocr.mjs 会从这里读）。
# 用法：npm run models  或  scripts/models.sh
set -e

BASE="https://raw.githubusercontent.com/naptha/tessdata/gh-pages/4.0.0"
DIR="$(cd "$(dirname "$0")/.." && pwd)/tessdata"
mkdir -p "$DIR"

for lang in chi_sim eng; do
    target="$DIR/$lang.traineddata.gz"
    if [ -s "$target" ] && [ "$(wc -c < "$target")" -gt 1000000 ]; then
        echo "已存在 $lang"
        continue
    fi
    echo "下载 $lang ..."
    curl -fsSL --retry 3 --retry-delay 2 -o "$target.part" "$BASE/$lang.traineddata.gz"
    mv "$target.part" "$target"
done
echo "模型就绪：$DIR"
