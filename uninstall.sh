#!/bin/sh
# 卸载：删程序目录、扩展，并把扩展从启用列表里摘掉。
# 只删自己装的东西，config.json 里的个人配置在 ~/.local/share/snip-translate 里，一并清掉。
set -e

DATA="$HOME/.local/share/snip-translate"
EXTDIR="$HOME/.local/share/gnome-shell/extensions/snip-translate@local"
LAUNCHER="$HOME/.local/bin/snip-translate"
DESKTOP="$HOME/.local/share/applications/snip-translate.desktop"
ICON="$HOME/.local/share/icons/hicolor/scalable/apps/snip-translate.svg"

say() { printf '%s\n' "$*"; }

if [ -e "$LAUNCHER" ]; then
    rm -f "$LAUNCHER"
    say "已删除启动器 $LAUNCHER"
fi

if [ -e "$DESKTOP" ]; then
    rm -f "$DESKTOP"
    say "已删除桌面入口 $DESKTOP"
fi

if [ -e "$ICON" ]; then
    rm -f "$ICON"
    say "已删除图标 $ICON"
fi

if [ -d "$DATA" ]; then
    rm -rf "$DATA"
    say "已删除程序目录 $DATA"
fi

if [ -d "$EXTDIR" ]; then
    rm -rf "$EXTDIR"
    say "已删除扩展 $EXTDIR"
fi

python3 - <<'PY'
import ast, shutil, subprocess
if not shutil.which("gsettings"):
    raise SystemExit(0)
UUID = "snip-translate@local"
res = subprocess.run(
    ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
    capture_output=True, text=True,
)
out = res.stdout.strip()
if res.returncode != 0 or not out.startswith("["):
    raise SystemExit(0)
try:
    current = list(ast.literal_eval(out))
except (ValueError, SyntaxError):
    raise SystemExit(0)
if UUID in current:
    current = [x for x in current if x != UUID]
    subprocess.run(
        ["gsettings", "set", "org.gnome.shell", "enabled-extensions",
         "[" + ", ".join(repr(x) for x in current) + "]"],
        check=False,
    )
    print("已从扩展启用列表移除（注销重登后生效）")
PY

say "卸载完成。"
