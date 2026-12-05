#!/bin/sh
# 安装：node 依赖 + OCR 模型 + 启动器 + GNOME 扩展
set -e
REPO="$(cd "$(dirname "$0")" && pwd)"
DATA="$HOME/.local/share/snip-translate"
EXTDIR="$HOME/.local/share/gnome-shell/extensions/snip-translate@local"

command -v node >/dev/null 2>&1 || { echo "需要 Node.js >= 18"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "需要 python3"; exit 1; }

echo "[1/3] node 依赖 (~21MB)"
mkdir -p "$DATA"
cp "$REPO/package.json" "$REPO/package-lock.json" "$DATA/" 2>/dev/null || cp "$REPO/package.json" "$DATA/"
(cd "$DATA" && npm install --omit=dev --no-audit --no-fund >/dev/null)

# 瘦身 ~30MB：浏览器专用的 wasm.js、只在浏览器分支用的 zlibjs、
# Node 18+ 有全局 fetch 就不需要 node-fetch
rm -f "$DATA/node_modules/tesseract.js-core"/*.wasm.js
rm -rf "$DATA/node_modules/zlibjs"
if [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ] 2>/dev/null; then
    rm -rf "$DATA/node_modules/node-fetch" "$DATA/node_modules/tr46" "$DATA/node_modules/whatwg-url"
fi
rm -rf "$DATA/node_modules/tesseract.js"/{docs,examples,scripts}

echo "[2/3] OCR 模型 (~31MB)"
mkdir -p "$DATA/tessdata"
for lang in chi_sim eng; do
    f="$DATA/tessdata/$lang.traineddata.gz"
    [ -s "$f" ] || curl -fsSL -o "$f" "https://tessdata.projectnaptha.com/4.0.0/$lang.traineddata.gz"
done

echo "[3/3] 部署"
cp "$REPO/main.py" "$REPO/ocr.mjs" "$REPO/translate.py" "$DATA/"
[ -f "$DATA/config.json" ] || printf '{"ocr_langs": "chi_sim+eng"}\n' > "$DATA/config.json"

mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/snip-translate" <<'EOF'
#!/bin/sh
# 把 node 放进 PATH 再跑主程序（nvm 装的 node 默认不在 PATH 里）
N="${SNIP_NODE:-$(command -v node 2>/dev/null)}"
[ -z "$N" ] && [ -d "$HOME/.nvm/versions/node" ] && \
    N="$(ls -d "$HOME"/.nvm/versions/node/*/bin/node 2>/dev/null | sort -V | tail -1)"
[ -n "$N" ] && PATH="$(dirname "$N"):$PATH"
exec python3 "$HOME/.local/share/snip-translate/main.py" "$@"
EOF
chmod +x "$HOME/.local/bin/snip-translate"

mkdir -p "$EXTDIR"
cp "$REPO/extension/extension.js" "$REPO/extension/metadata.json" "$EXTDIR/"
python3 -c "
import subprocess, ast
g = lambda: subprocess.run(['gsettings','get','org.gnome.shell','enabled-extensions'],
                           capture_output=True, text=True).stdout.strip()
cur = g()
lst = ast.literal_eval(cur) if cur.startswith('[') else []
if 'snip-translate@local' not in lst:
    lst.append('snip-translate@local')
    subprocess.run(['gsettings','set','org.gnome.shell','enabled-extensions',
                    '[' + ', '.join(repr(x) for x in lst) + ']'])
    print('  已启用扩展，注销重登生效')
else:
    print('  扩展已启用')
"
echo "占用 $(du -sh "$DATA" | cut -f1)。注销重登后按 Print，拖选文字点「译」。"
