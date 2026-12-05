#!/usr/bin/env python3
"""snip-translate 入口：只做参数解析和分发，具体实现都在 snip/ 包里。

    snip-translate                              打开图形界面
    snip-translate --last --json                翻译最新一张截图，输出 JSON
    snip-translate --last --copy                翻译最新一张截图并复制译文
    snip-translate --file a.png --render        翻译指定图片并导出贴图
    snip-translate --rect 100,200,300,120 --json 按选区截图后翻译
    snip-translate --doctor                    检查环境（依赖、模型、扩展）
"""
from __future__ import annotations

import argparse
import json
import sys

from snip import __version__, clipboard, pipeline


def _rect(value):
    """把 x,y,w,h 解析成四个整数。物理像素，不是 GTK 的逻辑像素。"""
    parts = str(value).replace(" ", "").split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--rect 需要 x,y,w,h 四个整数")
    try:
        return tuple(int(float(part)) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"--rect 不是整数：{value}") from exc


def build_parser():
    parser = argparse.ArgumentParser(
        prog="snip-translate", description="截图取词并翻译（中英互译，支持中日）"
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 输出，供扩展解析")
    parser.add_argument("--render", action="store_true", help="额外导出译文贴图 PNG")
    parser.add_argument(
        "--rect", type=_rect, metavar="X,Y,W,H", help="按物理像素选区抓屏后翻译"
    )
    parser.add_argument("--last", action="store_true", help="翻译最新一张截图")
    parser.add_argument(
        "--copy", action="store_true", help="翻译完把译文放进系统剪贴板"
    )
    parser.add_argument("--file", metavar="PATH", help="翻译指定图片")
    parser.add_argument(
        "--direction",
        default="auto",
        choices=pipeline.VALID_DIRECTIONS,
        help="翻译方向，默认 auto",
    )
    parser.add_argument(
        "--doctor", action="store_true", help="检查运行环境（依赖、OCR 模型、扩展）"
    )
    parser.add_argument("--version", action="version", version=f"snip-translate {__version__}")
    return parser


def _run_cli(args):
    try:
        result = pipeline.translate_image(
            path=args.file,
            direction=args.direction,
            do_render=args.render,
            rect=args.rect,
        )
    except Exception as exc:  # noqa: BLE001 - 兜底成一条 JSON 错误，扩展不会读到半截输出
        result = {"error": str(exc), "direction": args.direction}

    if args.copy and not result.get("error") and not result.get("empty"):
        # 复制失败不算任务失败：译文已经照常输出
        if not clipboard.copy(result.get("trans") or ""):
            print("提示：没找到 wl-copy/xclip/xsel，译文未复制", file=sys.stderr)

    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result.get("error"):
        print(result["error"], file=sys.stderr)
    elif result.get("empty"):
        print(result.get("message") or pipeline.EMPTY_MESSAGE)
    else:
        print(result["trans"])
        if result.get("overlay"):
            print(f"\n贴图：{result['overlay']}", file=sys.stderr)

    return 1 if result.get("error") else 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.doctor:
        from snip import doctor

        return doctor.run()
    if args.json or args.render or args.rect or args.last or args.file or args.copy:
        return _run_cli(args)

    # 只有不带任何参数才进界面；Gtk 在这里才第一次被导入
    from snip import ui

    return ui.run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
