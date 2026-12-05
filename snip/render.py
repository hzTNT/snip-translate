"""译文贴图渲染：在截图上盖不透明底块写白字，导出一张 PNG。

底块必须不透明：半透明的话原文会从底色里透出来，和译文叠成重影。
扩展那边只认图片，所以不用 GTK 画布，直接用 PIL——字号自适应、字体度量
都和真正画出来的像素一致，不会出现行尾被截断。
"""
from __future__ import annotations

import os
import secrets
import statistics
import tempfile
import time

from PIL import Image, ImageDraw, ImageFont

from . import config
from .textproc import HAN_CHAR

# 中文字体候选。NotoSansCJK-Regular.ttc 里 index 2 才是简体中文
# （0 是日文、1 是韩文），索引给错会出现日式汉字字形。
FONT_CANDIDATES = (
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
)

# 必须是全不透明：留一点透明度的话原文会从底色里透出来，看着像重影
BOX_FILL = (20, 21, 26, 255)
TEXT_FILL = (255, 255, 255, 255)
LINE_RATIO = 1.32
MIN_SIZE = 6
_CJK_PUNCT = "，。！？；：、（）「」『』《》…—"

_path = None
_index = 0
_cache = {}


def configure(font_path=None, font_index=None):
    """允许 config.json 里的 font 覆盖内置候选，方便换字体。"""
    global _path, _index
    _path = font_path or None
    _index = int(font_index or 0)
    _cache.clear()


def _resolve():
    """挑第一个存在的字体文件；都没装就交给 Pillow 的默认字体。"""
    if _path and os.path.exists(_path):
        return _path, _index
    for candidate, index in FONT_CANDIDATES:
        if os.path.exists(candidate):
            return candidate, index
    return None, 0


def _font(size):
    """按字号缓存字体对象：PIL 每次 truetype() 都要读文件，逐个块调用很慢。"""
    size = max(MIN_SIZE, int(size))
    cached = _cache.get(size)
    if cached is not None:
        return cached
    path, index = _resolve()
    font = None
    if path:
        for fallback in (index, 0):
            try:
                font = ImageFont.truetype(path, size, index=fallback)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default(size)
    _cache[size] = font
    return font


def _tokenize(text):
    """切成排版单位：汉字/中文标点一个字一个，拉丁单词整词，空格挂在前一个词上。"""
    tokens, buf = [], ""
    for ch in text:
        if ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        elif HAN_CHAR.match(ch) or ch in _CJK_PUNCT:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        else:
            buf += ch
    if buf:
        tokens.append(buf)

    merged = []
    for token in tokens:
        if token == " ":
            if merged:
                merged[-1] += " "
        else:
            merged.append(token)
    return merged


def _wrap(text, font, max_w):
    """按像素宽度折行。中文按字断，英文按词断，行尾空格吃掉。"""
    limit = max_w * 0.985
    rows, cur = [], ""
    for token in _tokenize(text):
        trial = cur + token
        if cur and font.getlength(trial.rstrip()) > limit:
            rows.append(cur.rstrip())
            cur = token.lstrip()
        else:
            cur = trial
    if cur.strip():
        rows.append(cur.rstrip())
    return rows or [""]


def _layout(text, max_w, max_h, base):
    """从 base*1.8 往下试字号，直到折行后的高度塞得下。返回 (字体, 行, 行高)。"""
    size = max(MIN_SIZE, int(base * 1.8))
    while size > MIN_SIZE:
        font = _font(size)
        rows = _wrap(text, font, max_w)
        step = size * LINE_RATIO
        if len(rows) * step <= max_h:
            return font, rows, step
        size -= 1
    font = _font(MIN_SIZE)
    return font, _wrap(text, font, max_w), MIN_SIZE * LINE_RATIO


def render_overlay(lines, src_path, out_path=None):
    """把译文画到截图上，返回 (输出路径, 画布尺寸)。没有可画的内容时返回 (None, 尺寸)。"""
    # config.json 里的 font 优先，没配就用内置候选列表
    if config.FONT_PATH and config.FONT_PATH != _path:
        configure(config.FONT_PATH)

    with Image.open(src_path) as img:
        canvas = img.convert("RGBA")
    width, height = canvas.size

    heights = [max(1, int((row.get("y1") or 0) - (row.get("y0") or 0))) for row in lines]
    median = statistics.median(heights) if heights else 16
    base = min(64.0, max(9.0, median * 0.76))

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    drawn = 0

    for index, row in enumerate(lines):
        text = (row.get("trans") or "").strip()
        if not text:
            continue
        x0 = int(row.get("x0") or 0)
        y0 = int(row.get("y0") or 0)
        x1 = int(row.get("x1") or 0)
        y1 = int(row.get("y1") or 0)
        if x1 <= x0 or y1 <= y0:
            continue

        pad = max(3.0, base * 0.25)
        src_h = y1 - y0
        # 上下扩张都要卡在「上一行的底边」和「下一行的顶边」之间：
        # 只按自身行高放余量时，遇到行距大的段落会一路吃过去，
        # 把旁边那行没翻译的加粗标题整片盖掉。
        prev_bottom = int(lines[index - 1].get("y1") or 0) if index > 0 else 0
        next_top = int(lines[index + 1].get("y0") or 0) if index + 1 < len(lines) else height
        headroom = max(0, y0 - prev_bottom) if prev_bottom else y0
        tailroom = max(0, next_top - y1) if next_top else height - y1

        # tesseract 给的行框对 CJK 常常整体偏低一点，直接用会露出汉字上半截；
        # 上下各留一截余量再铺底色，相当于把原文彻底擦掉。余量最多吃到行间空隙的
        # 三分之一，保证不会咬到相邻行。
        top = int(max(0, y0 - min(src_h * 0.45, headroom * 0.34)))
        erase_bottom = int(min(height - 2, y1 + min(src_h * 0.12, tailroom * 0.34)))

        # 译文比原文长时可以往下长，但绝不越过下一行的顶边
        limit = int(min(height - 2, next_top - 2))
        if limit <= top:
            limit = erase_bottom
        max_h = max(10.0, limit - top)

        # 原文框太窄时用译文自然宽度补一点，否则中文被挤成竖条
        natural = _font(int(base)).getlength(text) + pad * 2
        box_w = max(24, x1 - x0)
        box_w = max(box_w, min(natural + 8, width - x0 - 2))
        box_w = int(min(box_w, width - x0 - 2))
        if box_w <= 4:
            continue

        font, rows, step = _layout(text, box_w - pad * 2, max_h - pad * 2, base)

        # 底色块至少盖满原文带，译文更多行时再往下长
        text_h = len(rows) * step
        box_h = int(min(max_h, max(erase_bottom - top, text_h + pad * 2)))
        radius = int(min(10, max(3, step * 0.35)))

        draw.rounded_rectangle(
            (x0, top, x0 + box_w, top + box_h),
            radius=radius,
            fill=BOX_FILL,
        )
        ty = top + max(pad * 0.4, (box_h - text_h) / 2)
        for line in rows:
            draw.text((x0 + pad, ty), line, font=font, fill=TEXT_FILL)
            ty += step
        drawn += 1

    if not drawn:
        return None, (width, height)

    out = out_path or os.path.join(
        tempfile.gettempdir(),
        f"snip-overlay-{os.getpid()}-{int(time.time() * 1000)}-{secrets.token_hex(2)}.png",
    )
    Image.alpha_composite(canvas, layer).convert("RGB").save(out, "PNG")
    return out, (width, height)
