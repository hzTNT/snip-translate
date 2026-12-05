"""路径、配置与运行环境探测。

所有「文件在哪」的判断集中在这里，其它模块只引用常量，不各算各的。
"""
from __future__ import annotations

import json
import os
import shutil
import sys

# 安装目录：snip/ 的上一层，main.py、ocr.mjs、config.json 都在这
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEBUG = bool(os.environ.get("SNIP_DEBUG"))


def dbg(msg):
    """调试输出。设了 SNIP_DEBUG 才往 stderr 打，平时静默。"""
    if DEBUG:
        print(f"[snip] {msg}", file=sys.stderr, flush=True)


def find_node():
    """定位 node。nvm 装的 node 常常不在 systemd/PATH 里，按候选路径依次找。"""
    cand = shutil.which("node")
    if cand:
        return cand
    nvm = os.path.join(os.path.expanduser("~"), ".nvm", "versions", "node")
    if os.path.isdir(nvm):
        for v in sorted(os.listdir(nvm), reverse=True):
            c = os.path.join(nvm, v, "bin", "node")
            if os.path.isfile(c):
                return c
    for c in ("/usr/local/bin/node", "/usr/bin/node"):
        if os.path.isfile(c):
            return c
    return "node"


NODE = find_node()


def _first_dir(cands, fallback):
    for c in cands:
        if os.path.isdir(c):
            return c
    return fallback


# 用户按 Print 存的图：中文系统 ~/图片/截图，英文系统 ~/Pictures/Screenshots
SHOT_DIR = _first_dir(
    (
        os.path.expanduser("~/图片/截图"),
        os.path.expanduser("~/Pictures/Screenshots"),
        os.path.expanduser("~/图片"),
        os.path.expanduser("~/Pictures"),
    ),
    os.path.expanduser("~/图片"),
)

# portal 截的图落在 ~/图片，不是 ~/图片/截图。两处混用会让兜底轮询扫到空目录。
PORTAL_SHOT_DIR = _first_dir(
    (os.path.expanduser("~/图片"), os.path.expanduser("~/Pictures")),
    os.path.expanduser("~"),
)


def load_config():
    """读 config.json。文件不存在或格式错误时用默认值，不让配置问题挡住主流程。"""
    try:
        with open(os.path.join(BASE, "config.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


CFG = load_config()
OCR_LANGS = str(CFG.get("ocr_langs") or "chi_sim+eng")
# 低于这个置信度的行直接丢：小字号噪声，翻了也是垃圾
MIN_CONF = float(CFG.get("min_confidence") or 55)
# 指定渲染字体；空表示按 render.py 里的候选列表自动找
FONT_PATH = CFG.get("font") or None


# 扩展和 GUI 共用一个方向文件：界面上改了，下次注入按钮时 tooltip 就是新方向
DIRECTION_FILE = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "snip-translate",
    "direction",
)
_DIRECTIONS = ("auto", "zh2en", "en2zh", "zh2ja")


def saved_direction(default="auto"):
    """读上次用的方向；文件缺失或内容不认识就返回 default。"""
    try:
        with open(DIRECTION_FILE, encoding="utf-8") as fh:
            value = fh.read().strip()
    except OSError:
        return default
    return value if value in _DIRECTIONS else default


def save_direction(direction):
    """记住方向。写不进去也不影响本次使用，静默跳过。"""
    if direction not in _DIRECTIONS:
        return
    try:
        os.makedirs(os.path.dirname(DIRECTION_FILE), exist_ok=True)
        with open(DIRECTION_FILE, "w", encoding="utf-8") as fh:
            fh.write(direction + "\n")
    except OSError:
        pass


def latest_shot():
    """最新的一张截图。用户按 Print 存的图和 portal 截的图不在同一个目录，两处都扫。"""
    files = []
    for d in dict.fromkeys((SHOT_DIR, PORTAL_SHOT_DIR)):
        try:
            files += [
                os.path.join(d, f)
                for f in os.listdir(d)
                if f.lower().endswith((".png", ".jpg", ".jpeg"))
            ]
        except OSError:
            continue
    return max(files, key=os.path.getmtime) if files else None
