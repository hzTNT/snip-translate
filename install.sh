#!/bin/sh
# 安装到 ~/.local，不需要 sudo，可以重复执行（已有的直接复用）。
#   程序   ~/.local/share/snip-translate   （snip/ 包 + ocr.mjs + node_modules + tessdata）
#   启动器 ~/.local/bin/snip-translate
#   入口   ~/.local/share/applications/snip-translate.desktop（应用列表里能搜到）
#   扩展   ~/.local/share/gnome-shell/extensions/snip-translate@local
set -e

REPO="$(cd "$(dirname "$0")" && pwd)"
DATA="$HOME/.local/share/snip-translate"
EXTDIR="$HOME/.local/share/gnome-shell/extensions/snip-translate@local"
MODELS="https://raw.githubusercontent.com/naptha/tessdata/gh-pages/4.0.0"
LANGS="chi_sim eng"

say() { printf '%s\n' "$*"; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }

# ---------- 依赖检查 ----------
command -v python3 >/dev/null 2>&1 || die "找不到 python3"
python3 - <<'PY' || die "缺 Python 依赖，Debian/Ubuntu: sudo apt install python3-gi python3-pil gir1.2-gtk-4.0 gir1.2-adw-1"
import sys
missing = []
for name in ("gi", "PIL"):
    try:
        __import__(name)
    except ImportError:
        missing.append(name)
if missing:
    sys.exit(1)
PY

command -v node >/dev/null 2>&1 || die "找不到 node，需要 Node.js 18 及以上"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "${NODE_MAJOR:-0}" -ge 18 ] || die "Node.js 版本太低：$(node -v)，需要 18 及以上"
command -v npm >/dev/null 2>&1 || die "找不到 npm（装 Node.js 时通常会带上）"
command -v curl >/dev/null 2>&1 || die "找不到 curl，用它下载 OCR 模型"

# ---------- 1. 程序文件 ----------
say "[1/4] 部署程序到 $DATA"
mkdir -p "$DATA"
# snip/ 是 Python 包，整体覆盖；main.py 只做参数解析
rm -rf "$DATA/snip"
cp -R "$REPO/snip" "$DATA/snip"
rm -rf "$DATA/snip/__pycache__"
cp "$REPO/main.py" "$REPO/ocr.mjs" "$DATA/"
# 1.1 起 translate.py 已拆进 snip/translator.py，老版本残留会让人以为还能改
rm -f "$DATA/translate.py"
[ -f "$DATA/config.json" ] || printf '{"ocr_langs": "chi_sim+eng"}\n' > "$DATA/config.json"

# ---------- 2. OCR 模型 ----------
say "[2/4] OCR 模型（中文 + 英文，约 31 MB）"
mkdir -p "$DATA/tessdata"
for lang in $LANGS; do
    target="$DATA/tessdata/$lang.traineddata.gz"
    if [ -s "$target" ] && [ "$(wc -c < "$target")" -gt 1000000 ]; then
        continue
    fi
    say "  - $lang"
    # 仓库里已经有模型（跑过 npm run models 或离线拷贝过来的）就直接用，省一次下载
    if [ -s "$REPO/tessdata/$lang.traineddata.gz" ]; then
        cp "$REPO/tessdata/$lang.traineddata.gz" "$target"
        continue
    fi
    curl -fsSL --retry 3 --retry-delay 2 -o "$target.part" "$MODELS/$lang.traineddata.gz" \
        || die "下载 $lang 模型失败，检查网络后重试"
    mv "$target.part" "$target"
done

# ---------- 3. node 依赖 ----------
say "[3/4] node 依赖"
cp "$REPO/package.json" "$DATA/package.json"
if [ -f "$REPO/package-lock.json" ]; then
    cp "$REPO/package-lock.json" "$DATA/package-lock.json"
fi
(cd "$DATA" && npm install --omit=dev --no-audit --no-fund --loglevel=error)

# 瘦身：这三类只在浏览器分支用得到，Node 里删掉不影响识别（装完实测过）
#   *.wasm.js  内嵌 base64 的 wasm 副本，Node 用同目录的 .wasm 文件   -25 MB
#   zlibjs     浏览器端解压模型，Node 用内置 zlib                     -3.7 MB
#   node-fetch 等，Node 18+ 有全局 fetch                              -0.5 MB
rm -f "$DATA/node_modules/tesseract.js-core"/*.wasm.js
rm -rf "$DATA/node_modules/zlibjs" \
       "$DATA/node_modules/node-fetch" \
       "$DATA/node_modules/tr46" \
       "$DATA/node_modules/whatwg-url" \
       "$DATA/node_modules/tesseract.js/docs" \
       "$DATA/node_modules/tesseract.js/examples" \
       "$DATA/node_modules/tesseract.js/scripts"

# ---------- 4. 启动器 + 桌面入口 + 扩展 ----------
say "[4/4] 启动器、桌面入口与 GNOME 扩展"
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/snip-translate" <<'LAUNCHER'
#!/bin/sh
# 把 node 加进 PATH 再跑主程序：nvm 装的 node 默认不在桌面会话的 PATH 里
N="${SNIP_NODE:-$(command -v node 2>/dev/null)}"
[ -z "$N" ] && [ -d "$HOME/.nvm/versions/node" ] && \
    N="$(ls -d "$HOME"/.nvm/versions/node/*/bin/node 2>/dev/null | sort -V | tail -1)"
[ -n "$N" ] && [ -x "$N" ] && PATH="$(dirname "$N"):$PATH"
export PATH
exec python3 "$HOME/.local/share/snip-translate/main.py" "$@"
LAUNCHER
chmod +x "$HOME/.local/bin/snip-translate"

# 桌面入口：不是必需的，但没有它就只能从终端或截图按钮打开窗口
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$APPS" "$ICONS"
cp "$REPO/assets/snip-translate.svg" "$ICONS/snip-translate.svg"
cat > "$APPS/snip-translate.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=截译
Name[en]=Snip Translate
Comment=截图取词并翻译（中英互译，支持中日）
Comment[en]=Screenshot OCR and translation (zh/en/ja)
Exec=$HOME/.local/bin/snip-translate
Icon=snip-translate
Terminal=false
Categories=Utility;Graphics;
Keywords=translate;OCR;screenshot;snip;
StartupNotify=true
StartupWMClass=io.github.sniptranslate.App
DESKTOP
chmod +x "$APPS/snip-translate.desktop"
command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$APPS" >/dev/null 2>&1 || true

mkdir -p "$EXTDIR"
cp "$REPO/extension/extension.js" "$REPO/extension/metadata.json" "$EXTDIR/"

python3 - <<'PY'
import ast, shutil, subprocess
if not shutil.which("gsettings"):
    print("  没有 gsettings，跳过扩展启用")
    raise SystemExit(0)
UUID = "snip-translate@local"
res = subprocess.run(
    ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
    capture_output=True, text=True,
)
out = res.stdout.strip()
if res.returncode != 0 or not out.startswith("["):
    # 读不到就别写：写会把用户原有的扩展列表整个覆盖掉
    print("  读不到 enabled-extensions，跳过自动启用；请手动添加 " + UUID)
    raise SystemExit(0)
try:
    current = list(ast.literal_eval(out))
except (ValueError, SyntaxError):
    print("  enabled-extensions 格式无法解析，跳过自动启用")
    raise SystemExit(0)
if UUID in current:
    print("  扩展已启用")
else:
    current.append(UUID)
    subprocess.run(
        ["gsettings", "set", "org.gnome.shell", "enabled-extensions",
         "[" + ", ".join(repr(x) for x in current) + "]"],
        check=False,
    )
    print("  已加入扩展列表（注销重登后生效）")
PY

say ""
say "装好了，占用 $(du -sh "$DATA" | cut -f1)。"
say "注销重登一次，按 Print 拖动选区，点截图界面上的「译」。"
