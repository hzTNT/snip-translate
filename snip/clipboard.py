"""把文本塞进系统剪贴板。

命令行场景没有 GTK 窗口，借 wl-copy / xclip / xsel 之一。三个都没有就返回
False，由调用方提示一句，不把整条流程当失败——译文已经打出来了。
"""
from __future__ import annotations

import shutil
import subprocess

# 顺序有讲究：Wayland 会话优先 wl-copy，X11 才轮到 xclip/xsel
_BACKENDS = (
    ("wl-copy", ()),
    ("xclip", ("-selection", "clipboard")),
    ("xsel", ("--clipboard", "--input")),
)

TIMEOUT = 2


def copy(text):
    """复制成功返回 True。空文本直接 False，不去清空用户的剪贴板。"""
    if not text:
        return False
    payload = text.encode("utf-8")
    for name, args in _BACKENDS:
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            subprocess.run(
                (exe,) + args,
                input=payload,
                timeout=TIMEOUT,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False
