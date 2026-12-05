#!/bin/sh
# 一键安装：依赖 + OCR 语言模型 + 启动器 + GNOME Shell 扩展
set -e
REPO="$(cd "$(dirname "$0")" && pwd)"
DATA="$HOME/.local/share/snip-translate"
EXTDIR="$HOME/.local/share/gnome-shell/extensions/snip-translate@local"
BINDIR="$HOME/.local/bin"

command -v node >/dev/null 2>&1 || { echo "缺少 node，请先安装 Node.js >= 18"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "缺少 python3"; exit 1; }

echo "[1/4] 安装 node 依赖到 $DATA"
mkdir -p "$DATA"
cp "$REPO/package.json" "$REPO/package-lock.json" "$DATA/" 2>/dev/null || cp "$REPO/package.json" "$DATA/"
(cd "$DATA" && npm install --omit=dev)

# 瘦身：删掉 Node 环境用不到的东西，约省 30MB
#   *.wasm.js        内嵌 base64 的 wasm，浏览器专用；Node 走 .js + .wasm
#   zlibjs           只在 browser/gunzip.js 里用，Node 用内置 zlib
#   node-fetch 系列  Node 18+ 有全局 fetch，tesseract.js 里是 `global.fetch || require(...)` 短路
#   docs/examples 等 打包时带进来的文档
CORE="$DATA/node_modules/tesseract.js-core"
rm -f "$CORE"/*.wasm.js
rm -rf "$DATA/node_modules/zlibjs"
NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)
if [ "$NODE_MAJOR" -ge 18 ] 2>/dev/null; then
    rm -rf "$DATA/node_modules/node-fetch" "$DATA/node_modules/tr46" "$DATA/node_modules/whatwg-url"
fi
rm -rf "$DATA/node_modules/tesseract.js/docs" \
       "$DATA/node_modules/tesseract.js/examples" \
       "$DATA/node_modules/tesseract.js/scripts"

echo "[2/4] 下载 tesseract 语言模型 (~31MB)"
mkdir -p "$DATA/tessdata"
for lang in chi_sim eng; do
    f="$DATA/tessdata/$lang.traineddata.gz"
    [ -s "$f" ] || curl -fsSL -o "$f" "https://tessdata.projectnaptha.com/4.0.0/$lang.traineddata.gz"
done

echo "[3/4] 部署程序到 $DATA"
mkdir -p "$DATA"
cp "$REPO/main.py" "$REPO/ocr.mjs" "$REPO/translate.py" "$DATA/"
[ -f "$DATA/config.json" ] || cp "$REPO/config.example.json" "$DATA/config.json" 2>/dev/null || \
    printf '{"ocr_langs": "chi_sim+eng"}\n' > "$DATA/config.json"
[ -d "$DATA/node_modules" ] || { echo "node_modules 缺失，npm install 没成功"; exit 1; }

mkdir -p "$BINDIR"
sed "s#\$(dirname \"\$0\")/../main.py#$DATA/main.py#" "$REPO/bin/snip-translate" > "$BINDIR/snip-translate"
chmod +x "$BINDIR/snip-translate"

echo "[4/4] 安装 GNOME Shell 扩展"
mkdir -p "$EXTDIR"
cp "$REPO/extension/extension.js" "$REPO/extension/metadata.json" "$EXTDIR/"

python3 - <<'PY'
import subprocess, ast
def get():
    return subprocess.run(['gsettings','get','org.gnome.shell','enabled-extensions'],
                          capture_output=True, text=True).stdout.strip()
cur = get()
lst = ast.literal_eval(cur) if cur.startswith('[') else []
if 'snip-translate@local' not in lst:
    lst.append('snip-translate@local')
    val = "[" + ", ".join(f"'{x}'" for x in lst) + "]"
    subprocess.run(['gsettings','set','org.gnome.shell','enabled-extensions', val])
    print("已加入 enabled-extensions，注销重登后生效")
else:
    print("扩展已在 enabled-extensions 中")
PY

echo "占用：$(du -sh "$DATA" 2>/dev/null | cut -f1)"
echo "完成。注销重登后，按 Print 打开截图界面，拖选一段文字后点工具栏上的「译」即可。"
