#!/bin/sh
# 本地检查：语法 → 单测 → 有 ruff 就顺手 lint。CI 里可以直接跑这一个脚本。
set -e
cd "$(dirname "$0")/.."

python3 -m compileall -q main.py snip tests
echo "compileall ok"

python3 -m unittest discover -s tests -t .
echo "unittest ok"

if command -v ruff >/dev/null 2>&1; then
    ruff check .
    echo "ruff ok"
else
    echo "提示：没装 ruff，跳过 lint（pipx install ruff）"
fi
