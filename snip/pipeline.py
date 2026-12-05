"""一条龙流程：拿到图 → 裁剪 → OCR → 合行 → 翻译 → 可选的贴图渲染。

CLI 和图形界面都只调这里，保证两边结果完全一致。
返回的 dict 就是 --json 输出的全部内容。
"""
from __future__ import annotations

import os

from . import config, imaging, ocr, render, textproc
from .translator import guess_lang

# 显式方向 → (目标语言, 源语言)
DIRECTIONS = {
    "zh2en": ("en", "zh-CN"),
    "en2zh": ("zh-CN", "en"),
    "zh2ja": ("ja", "zh-CN"),
}
VALID_DIRECTIONS = ("auto",) + tuple(DIRECTIONS)

EMPTY_MESSAGE = "选区里没有中文/英文"


def resolve(direction, text=""):
    """把 auto 落成具体方向，返回 (方向, 目标语言, 源语言)。"""
    if direction in DIRECTIONS:
        target, source = DIRECTIONS[direction]
        return direction, target, source
    if guess_lang(text) in ("zh", "ja"):
        return "zh2en", "en", "auto"
    return "en2zh", "zh-CN", "auto"


def _empty(direction, image=None):
    result = {"empty": True, "message": EMPTY_MESSAGE, "direction": direction}
    if image:
        result["image"] = image
    return result


def translate_image(path=None, direction="auto", do_render=False, rect=None):
    """跑完整流程。

    path   图片路径；和 rect 二选一
    rect   物理像素的 (x, y, w, h)：先静默抓全屏再按选区裁
    """
    if direction not in VALID_DIRECTIONS:
        direction = "auto"

    if rect:
        # 只有 --rect 才用得到门户；放在这里 import，纯 CLI 场景不必加载 Gio
        from . import portal

        full = portal.grab_fullscreen()
        if not full:
            return {"error": "抓屏失败：门户没有返回图片", "direction": direction}
        cropped = imaging.crop_to_rect(full, rect)
        if not cropped:
            return _empty(direction)
        path = cropped
    elif not path:
        path = config.latest_shot()
    if not path:
        return {"error": "没找到可翻译的图片", "direction": direction}
    # OCR 跑到 node 子进程时 cwd 是安装目录，相对路径会找不到图，这里统一落成绝对路径
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        # 早报错：交给 OCR 子进程的话，用户只会看到一句 ENOENT
        return {"error": f"图片不存在：{path}", "direction": direction}

    raw = ocr.run(path)
    lines = textproc.merge_lines(raw.get("lines") or [])
    if not lines:
        return _empty(direction, path)

    src = textproc.clean_text(raw.get("text") or "\n".join(row["text"] for row in lines))
    direction, target, source = resolve(direction, src)

    rows = textproc.translate_lines(
        lines, direction, target, source, min_conf=config.MIN_CONF
    )
    if not rows:
        return _empty(direction, path)

    trans = "\n".join(row["trans"] for row in rows)
    result = {
        "src": src,
        "trans": trans,
        "lang": target,
        "direction": direction,
        "lines": rows,
        "image": path,
    }

    if do_render:
        overlay, size = render.render_overlay(rows, path)
        if overlay:
            result["overlay"] = overlay
            result["overlay_size"] = [size[0], size[1]]
    return result
