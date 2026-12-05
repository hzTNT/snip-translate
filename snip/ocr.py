"""OCR 子进程：node ocr.mjs，返回行级文本和 bbox。

为什么单独起进程而不是在主程序里 import tesseract.js：首次加载模型要 1 秒
左右，常驻会白占内存（实测峰值 400 MB）；一次性进程跑完就退，平时占用为 0。
"""
from __future__ import annotations

import json
import os
import subprocess

from . import config, imaging

OCR_SCRIPT = os.path.join(config.BASE, "ocr.mjs")

# 首次识别平均置信度低于这个值，才放大重试一次。
# 放大对 12px 的界面小字是救命，对本来就清晰的截图只会引入 LANCZOS 模糊，
# 实测同一张图放大 3 倍后识别率反而下降，所以不能无条件放大。
RETRY_CONF = 62


def _score(data):
    """给一次识别结果打分，用来决定放大重试值不值得。"""
    lines = data.get("lines") or []
    if not lines:
        return (0, 0.0)
    conf = sum(line.get("conf") or 0 for line in lines) / len(lines)
    return (len(lines), conf)


def run(path, langs=None):
    """OCR 入口：先按原图识别，结果太差再放大重试，bbox 统一缩回原图坐标。"""
    langs = langs or config.OCR_LANGS
    data = _run_raw(path, langs)
    best = _score(data)
    if best[0] and best[1] >= RETRY_CONF:
        return data

    scaled, tmp, factor = imaging.upscale(path)
    if factor <= 1:
        return data
    try:
        retried = _run_raw(scaled, langs)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    if _score(retried) <= best:
        return data

    for line in retried.get("lines") or []:
        for key in ("x0", "y0", "x1", "y1"):
            line[key] = int(round((line.get(key) or 0) / factor))
    return retried


def _run_raw(path, langs):
    """起 node 子进程跑 ocr.mjs，把 stdout 的 JSON 读回来。"""
    proc = subprocess.run(
        [config.NODE, OCR_SCRIPT, path, langs],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=config.BASE,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "").strip()[-300:] or "OCR 进程失败")
    return json.loads(proc.stdout or "{}")
