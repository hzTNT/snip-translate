"""环境自检：把「跑不起来」变成一张能看懂的表。

`snip-translate --doctor` 依次检查运行期真正会用到的东西：Python 版本、GTK4 /
libadwaita、Pillow、node、OCR 模型、tesseract.js、启动器、桌面入口、GNOME 扩展。

只读不写：任何一项检测失败都只是打印一行 ✗ 和一句怎么办，不会去装东西、改配置。
退出码 0 表示全部就绪，1 表示还有待处理项。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unicodedata

from . import config

LAUNCHER = os.path.join(os.path.expanduser("~"), ".local", "bin", "snip-translate")
DESKTOP = os.path.join(
    os.path.expanduser("~"), ".local", "share", "applications", "snip-translate.desktop"
)
EXT_DIR = os.path.join(
    os.path.expanduser("~"),
    ".local",
    "share",
    "gnome-shell",
    "extensions",
    "snip-translate@local",
)
EXT_UUID = "snip-translate@local"
MIN_NODE = 18


class Row:
    """一行检测结果：名字、是否就绪、给人看的细节。"""

    __slots__ = ("name", "ok", "detail")

    def __init__(self, name, ok, detail=""):
        self.name = name
        self.ok = bool(ok)
        self.detail = detail

    def __repr__(self):  # 测试里读起来方便
        return f"Row({self.name!r}, {self.ok!r}, {self.detail!r})"


def check_python():
    v = ".".join(str(x) for x in sys.version_info[:3])
    return Row("Python", sys.version_info >= (3, 10), v)


def check_gtk():
    """GTK 只在 --rect / 界面 / 截图时需要；CLI 的 --file 不依赖它。"""
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw

        detail = f"libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}"
        return Row("GTK4 / libadwaita", True, detail)
    except (ImportError, ValueError) as exc:
        return Row(
            "GTK4 / libadwaita",
            False,
            f"缺 python3-gi / gir1.2-adw-1（{type(exc).__name__}）",
        )


def check_pillow():
    try:
        from PIL import __version__ as version

        return Row("Pillow", True, version)
    except ImportError:
        return Row("Pillow", False, "缺 python3-pil")


def check_node():
    exe = config.NODE
    if not exe or not (os.path.isfile(exe) or shutil.which(exe)):
        return Row("Node.js", False, "没找到 node（装 Node 18+，或设 SNIP_NODE）")
    try:
        out = subprocess.run(
            [exe, "-v"], capture_output=True, text=True, timeout=5, check=True
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return Row("Node.js", False, f"执行失败：{exc}")
    raw = (out.stdout or "").strip()
    try:
        major = int(raw.lstrip("v").split(".")[0])
    except ValueError:
        return Row("Node.js", False, f"版本号看不懂：{raw!r}")
    return Row("Node.js", major >= MIN_NODE, f"{raw}（需要 {MIN_NODE}+）")


def check_models():
    """OCR 模型缺了就一定认不出字，比其它项都常见。"""
    langs = [x for x in config.OCR_LANGS.split("+") if x]
    missing = [
        lang
        for lang in langs
        if not os.path.isfile(os.path.join(config.BASE, "tessdata", f"{lang}.traineddata.gz"))
    ]
    if missing:
        return Row(
            "OCR 模型",
            False,
            f"缺 {', '.join(missing)}；运行 ./install.sh 或 npm run models",
        )
    return Row("OCR 模型", True, ", ".join(langs))


def check_ocr_script():
    script = os.path.join(config.BASE, "ocr.mjs")
    if not os.path.isfile(script):
        return Row("ocr.mjs", False, "文件缺失，重跑 ./install.sh")
    try:
        import json

        with open(os.path.join(config.BASE, "package.json"), encoding="utf-8") as fh:
            version = json.load(fh).get("dependencies", {}).get("tesseract.js", "?")
    except (OSError, ValueError, AttributeError):
        version = "?"
    if not os.path.isdir(os.path.join(config.BASE, "node_modules", "tesseract.js")):
        return Row("tesseract.js", False, "node_modules 没装；./install.sh 或 npm install")
    return Row("tesseract.js", True, f"{version}（node_modules 已就绪）")


def check_launcher():
    if os.path.isfile(LAUNCHER):
        return Row("启动器", True, LAUNCHER)
    return Row("启动器", False, "未安装；./install.sh（仓库内可用 python3 main.py）")


def check_desktop():
    if os.path.isfile(DESKTOP):
        return Row("桌面入口", True, DESKTOP)
    return Row("桌面入口", False, "未安装；./install.sh")


def _enabled_extensions():
    """读 gsettings 里的扩展列表；读不到（无 gsettings、假 HOME）返回 None。"""
    if not shutil.which("gsettings"):
        return None
    try:
        out = subprocess.run(
            ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout or ""


def check_extension():
    if not os.path.isfile(os.path.join(EXT_DIR, "metadata.json")):
        return Row("GNOME 扩展", False, "未安装；./install.sh")
    enabled = _enabled_extensions()
    if enabled is None:
        return Row("GNOME 扩展", True, "已安装（读不到 enabled-extensions，启用状态未知）")
    if EXT_UUID not in enabled:
        return Row("GNOME 扩展", False, "已安装但没启用；注销重登或 ./install.sh")
    return Row("GNOME 扩展", True, "已安装并启用")


def check_config():
    """配置永远不算失败项：读不出来时程序会回落到默认值。"""
    where = os.path.join(config.BASE, "config.json")
    state = "已读到" if os.path.isfile(where) else "没有 config.json，用默认值"
    return Row(
        "配置",
        True,
        f"{state}：ocr_langs={config.OCR_LANGS}, min_confidence={config.MIN_CONF:g}",
    )


def collect():
    return [
        check_python(),
        check_gtk(),
        check_pillow(),
        check_node(),
        check_models(),
        check_ocr_script(),
        check_launcher(),
        check_desktop(),
        check_extension(),
        check_config(),
    ]


def _width(text):
    """终端里中文占两格，按显示宽度补空格才对得齐。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text, width):
    return text + " " * max(0, width - _width(text))


def format_report(rows):
    width = max((_width(r.name) for r in rows), default=8)
    lines = ["snip-translate 环境自检"]
    for row in rows:
        mark = "✓" if row.ok else "✗"
        lines.append(f"  {mark} {_pad(row.name, width)}  {row.detail}".rstrip())
    broken = [row.name for row in rows if not row.ok]
    lines.append("")
    if broken:
        lines.append(f"{len(broken)} 项待处理：{('、'.join(broken))}")
    else:
        lines.append("全部就绪。")
    return "\n".join(lines)


def run():
    rows = collect()
    print(format_report(rows))
    return 0 if all(row.ok for row in rows) else 1
