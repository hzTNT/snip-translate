"""PIL 图像工具：放大供 OCR、按矩形裁剪。"""
from __future__ import annotations

import os
import secrets
import tempfile

from PIL import Image

# OCR 低置信度时的重试倍率；上限防止超大图把内存吃满。
# 注意不是无条件放大：清晰的截图放大反而更糊，见 ocr.run 的两遍策略
UPSCALE = 3
MAX_SIDE = 4000


def upscale(path, factor=UPSCALE, max_side=MAX_SIDE):
    """放大图片供 OCR。返回 (图片路径, 临时文件或 None, 实际倍率)。"""
    try:
        with Image.open(path) as img:
            width, height = img.size
            scale = factor
            if max(width, height) * scale > max_side:
                scale = max(1, max_side // max(width, height))
            if scale <= 1:
                return path, None, 1
            big = img.convert("RGB").resize(
                (int(width * scale), int(height * scale)), Image.LANCZOS
            )
        out = os.path.join(
            tempfile.gettempdir(), f"snip-ocr-{os.getpid()}-{secrets.token_hex(4)}.png"
        )
        big.save(out, "PNG")
        return out, out, scale
    except Exception:  # noqa: BLE001 - 放大只是优化，失败就用原图
        return path, None, 1


def crop_to_rect(path, rect):
    """把全屏截图按选区裁掉。rect 是物理像素的 (x, y, w, h)，原地覆盖。"""
    x, y, w, h = rect
    with Image.open(path) as img:
        box = (
            max(0, int(x)),
            max(0, int(y)),
            min(img.width, int(x + w)),
            min(img.height, int(y + h)),
        )
        if box[2] - box[0] < 4 or box[3] - box[1] < 4:
            return None
        crop = img.crop(box)
    crop.save(path)
    return path
