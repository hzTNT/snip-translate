#!/usr/bin/python3
"""截图翻译 —— GNOME 原生选区截图 + OCR + 翻译浮窗。

用法：
  snip-translate             # 拉起系统选区截图，识别并翻译
  snip-translate --file IMG  # 翻译已有图片
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw, ImageFont
import tempfile
import threading
import time
import urllib.parse
from urllib.parse import urlparse

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))

def _node_bin():
    """定位 node 可执行文件。nvm 装的 node 常常不在 systemd/PATH 里，按候选路径依次找。"""
    cand = shutil.which("node")
    if cand:
        return cand
    home = os.path.expanduser("~")
    nvm = os.path.join(home, ".nvm", "versions", "node")
    if os.path.isdir(nvm):
        for v in sorted(os.listdir(nvm), reverse=True):
            c = os.path.join(nvm, v, "bin", "node")
            if os.path.isfile(c):
                return c
    for c in ("/usr/local/bin/node", "/usr/bin/node"):
        if os.path.isfile(c):
            return c
    return "node"

NODE = _node_bin()

def dbg(msg):
    """调试输出。设了 SNIP_DEBUG 环境变量才往 stderr 打，平时静默。"""
    if os.environ.get("SNIP_DEBUG"):
        print(f"[snip] {msg}", file=sys.stderr, flush=True)

def _shot_dir():
    """找系统截图目录。中文系统是 ~/图片/截图，英文系统是 ~/Pictures/Screenshots。"""
    pics = os.path.expanduser("~/图片")
    for cand in (os.path.join(pics, "截图"), os.path.expanduser("~/Pictures/Screenshots"), pics):
        if os.path.isdir(cand):
            return cand
    return pics

SHOT_DIR = _shot_dir()


def _portal_shot_dir():
    """portal 截图实际落盘的位置。

    和 SHOT_DIR 不是一个地方：GNOME 把 portal 截的图直接写进 ~/图片，
    而不是 ~/图片/截图。以前两处混用，导致兜底轮询扫了个空目录，
    响应丢失时永远捞不回图。
    """
    for cand in (os.path.expanduser("~/图片"), os.path.expanduser("~/Pictures")):
        if os.path.isdir(cand):
            return cand
    return os.path.expanduser("~")


PORTAL_SHOT_DIR = _portal_shot_dir()
sys.path.insert(0, BASE)
from translate import guess_lang, translate  # noqa: E402

def latest_shot():
    """最新的一张截图。两个目录都扫：用户手按 Print 存的图和 portal 截的图
    不在同一个地方。"""
    files = []
    for d in dict.fromkeys((SHOT_DIR, PORTAL_SHOT_DIR)):
        try:
            files += [
                os.path.join(d, f) for f in os.listdir(d)
                if f.lower().endswith((".png", ".jpg", ".jpeg"))
            ]
        except OSError:
            continue
    return max(files, key=os.path.getmtime) if files else None


def _load_config():
    """读 config.json。文件不存在或字段缺失时用默认值，不让配置问题挡住主流程。"""
    try:
        with open(os.path.join(BASE, "config.json")) as fh:
            return json.load(fh)
    except Exception:
        return {}


CFG = _load_config()
OCR_LANGS = CFG.get("ocr_langs", "chi_sim+eng")

LANGS = [
    ("中文", "zh-CN"),
    ("英语", "en"),
    ("日语", "ja"),
    ("韩语", "ko"),
    ("法语", "fr"),
    ("德语", "de"),
    ("俄语", "ru"),
    ("西班牙语", "es"),
]

CSS = b"""
.trans { font-size: 15pt; }
.src   { font-size: 10.5pt; opacity: 0.75; }
.meta  { font-size: 10pt; opacity: 0.55; }
"""


# ---------------------------------------------------------------- 截图
def portal_screenshot(timeout=240):
    """调用 xdg-desktop-portal 的交互式截图，返回本地文件路径或 None。

    在子线程里跑，必须用独立的 GMainContext，否则会和 GTK 主循环抢默认 context
    而永久阻塞（表现为按了 Print 之后窗口一直不出来）。
    """
    ctx = GLib.MainContext.new()
    ctx.push_thread_default()
    try:
        return _portal_screenshot(ctx, timeout)
    finally:
        ctx.pop_thread_default()


def _portal_screenshot(ctx, timeout=240):
    """通过 xdg-desktop-portal 弹系统选区截图。interactive=True 会拉起 GNOME 原生选区 UI，返回裁剪后的图。返回 (成功与否, file:// URI, 错误信息)。"""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    proxy = Gio.DBusProxy.new_sync(
        bus,
        Gio.DBusProxyFlags.NONE,
        None,
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
        "org.freedesktop.portal.Screenshot",
        None,
    )
    token = "snip" + secrets.token_hex(8)
    sender = bus.get_unique_name().lstrip(":").replace(".", "_")
    predicted = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

    start_ts = time.time()
    state = {}
    loop = GLib.MainLoop.new(ctx, False)

    def on_response(_c, _s, _p, _i, _sig, params):
        """portal Screenshot 调用的响应回调：把返回码和图 URI 写进 state，然后退出子循环。"""
        code, results = params.unpack()
        state["code"] = code
        state["uri"] = results.get("uri") if results else None
        loop.quit()

    dbg("portal: subscribing " + predicted)
    sub = bus.signal_subscribe(
        "org.freedesktop.portal.Desktop",
        "org.freedesktop.portal.Request",
        "Response",
        predicted,
        None,
        Gio.DBusSignalFlags.NONE,
        on_response,
    )
    try:
        dbg("portal: calling Screenshot(interactive)")
        proxy.call_sync(
            "Screenshot",
            GLib.Variant(
                "(sa{sv})",
                (
                    "",
                    {
                        "interactive": GLib.Variant("b", True),
                        "handle_token": GLib.Variant("s", token),
                    },
                ),
            ),
            Gio.DBusCallFlags.NONE,
            8000,
            None,
        )
        GLib.timeout_add_seconds(timeout, lambda: (loop.quit(), False)[1])
        dbg("portal: waiting for response")
        loop.run()
        dbg(f"portal: done code={state.get('code')} uri={state.get('uri')} fallback={state.get('uri_path')}")
    finally:
        bus.signal_unsubscribe(sub)

    # 兜底：portal 后端崩溃时 Response 可能丢失，改为盯截图目录
    def poll_dir():
        """扫截图目录的兜底轮询。xdg-desktop-portal-gnome 在交互截图后偶尔 SEGV，D-Bus 响应就丢了，这里靠文件 mtime 把图捞回来。"""
        if loop.is_running() is False:
            return False
        try:
            fresh = [
                os.path.join(PORTAL_SHOT_DIR, f)
                for f in os.listdir(PORTAL_SHOT_DIR)
                if f.lower().endswith((".png", ".jpg", ".jpeg"))
                and os.path.getmtime(os.path.join(PORTAL_SHOT_DIR, f)) >= start_ts - 0.5
            ]
        except OSError:
            fresh = []
        if fresh:
            state["uri_path"] = max(fresh, key=os.path.getmtime)
            loop.quit()
        return True

    GLib.timeout_add(1200, poll_dir)

    if state.get("code") == 0 and state.get("uri"):
        local = urllib.parse.unquote(urlparse(state["uri"]).path)
        return local
    if state.get("uri_path"):
        return state["uri_path"]
    return None


# ---------------------------------------------------------------- OCR
def clean_text(raw):
    """清掉 OCR 产生的噪声行：纯符号、单字符、常见误认。"""
    lines = [ln.strip() for ln in raw.splitlines()]
    lines = [ln for ln in lines if ln and ln not in ("|", "-", "_")]
    out = []
    for ln in lines:
        if out and re.match(r"[\u4e00-\u9fff\uff00-\uffef]", out[-1][-1:]) and re.match(
            r"[\u4e00-\u9fff]", ln[:1]
        ) and not re.match(r"^[•·\-\*\d]+[\.\)、]?\s", ln):
            out[-1] += ln  # 中文被 OCR 断行时接回去
        else:
            out.append(ln)
    return "\n".join(out)


_HAN_RE = re.compile(r"[\u4e00-\u9fff](?:[ \t]*[\u4e00-\u9fff])+")
_LATIN_RE = re.compile(r"[A-Za-z]")
_ZH_BLOCK = re.compile(r"[\u4e00-\u9fff](?:[ \t]*[\u4e00-\u9fff])+")
_NON_ZH_BLOCK = re.compile(r"[^\u4e00-\u9fff\n]+")


def _translate_blocks(text, pattern, target, src_lang):
    """只翻译匹配到的片段，其余原样保留。多片段并发，避免串行等待网络。"""
    from concurrent.futures import ThreadPoolExecutor

    # 整段几乎都是目标语言时直接整段翻：一次请求、保留上下文，比分块翻更准也更快
    matches = list(pattern.finditer(text))
    if matches:
        covered = sum(len(m.group()) for m in matches)
        total = len(text.strip())
        if total and covered >= total * 0.7:
            whole = text.strip()
            try:
                tr = translate(whole, target, src_lang)
            except Exception:  # noqa: BLE001
                tr = None
            if tr and tr != whole:
                return tr

    pieces = []   # 按原文顺序排好的待拼接片段
    jobs = []     # (片段下标, 去掉首尾空白后的文本, lead, tail)

    last = 0
    for m in pattern.finditer(text):
        if m.start() > last:
            pieces.append(text[last:m.start()])
        chunk = m.group()
        if _LATIN_RE.search(chunk) or _HAN_RE.search(chunk):
            stripped = chunk.strip()
            lead = chunk[:len(chunk) - len(chunk.lstrip())]
            tail = chunk[len(chunk.rstrip()):]
            if stripped:
                jobs.append((len(pieces), stripped, lead, tail))
                pieces.append(None)          # 占位，等并发结果回填
            else:
                pieces.append(chunk)
        else:
            pieces.append(chunk)
        last = m.end()
    if last < len(text):
        pieces.append(text[last:])

    if jobs:
        def _run(job):
            """并发翻译单个文本块。失败时原样返回，让上层决定跳过还是保留。"""
            idx, src, lead, tail = job
            try:
                tr = translate(src, target, src_lang)
            except Exception:  # noqa: BLE001
                tr = src
            return idx, lead + tr + tail

        with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as ex:
            for idx, text_piece in ex.map(_run, jobs):
                pieces[idx] = text_piece

    return "".join(p for p in pieces if p is not None)


def translate_line(src, target, src_lang, direction):
    """按方向做行级过滤；该行不含目标源语言时返回 None。"""
    if direction == "zh2en":
        if not _HAN_RE.search(src):
            return None
        return _translate_blocks(src, _ZH_BLOCK, target, src_lang)
    if direction == "en2zh":
        if not _LATIN_RE.search(src):
            return None
        return _translate_blocks(src, _NON_ZH_BLOCK, target, src_lang)
    return translate(src, target, src_lang)


def _upscale_for_ocr(path, factor=3, max_side=4000):
    """把图放大再送 OCR：小字号文字识别率明显提升。返回 (新路径, 临时文件或 None)。"""
    try:
        from gi.repository import GdkPixbuf

        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        w, h = pb.get_width(), pb.get_height()
        f = factor
        if max(w, h) * f > max_side:
            f = max(1, max_side // max(w, h))
        if f <= 1:
            return path, None, 1
        sp = pb.scale_simple(int(w * f), int(h * f), GdkPixbuf.InterpType.BILINEAR)
        out = os.path.join(tempfile.gettempdir(),
                           f"snip-ocr-{os.getpid()}-{secrets.token_hex(4)}.png")
        sp.savev(out, "png", [], [])
        return out, out, f
    except Exception:  # noqa: BLE001
        return path, None, 1


_ZH_PUNCT = str.maketrans({
    "，": ", ", "。": ". ", "！": "! ", "？": "? ", "；": "; ",
    "：": ": ", "、": ", ", "（": " (", "）": ") ", "「": ' "',
    "」": '" ', "『": ' "', "』": '" ', "　": " ",
})


_QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...",
})


def _clean_trans(trans, direction):
    """译文里残留的中文标点转成半角，并收拾重复的空格与句号。"""
    if not trans:
        return trans
    # 弯引号统一成直引号：Noto Sans SC 没有这些字形，PIL 会回退到别的字体，
    # 量出来的宽度和实际画出来的不一样，行尾就顶出块外。
    trans = trans.translate(_QUOTE_MAP)
    if direction != "zh2en":
        return trans
    out = trans.translate(_ZH_PUNCT)
    out = re.sub(r"([,.!?;:])(?:\s*\1)+", r"\1", out)
    out = re.sub(r"([.!?;:])\s*,", r"\1", out)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


_JUNK_RE = re.compile(r"(?:\b[A-Za-z]{1,3}\b[ ,]+){3,}")


def _looks_like_garbage(text):
    """粗筛 OCR 产出的碎词行。

    tesseract 遇到小字中英混排会吐 `pa FH EHO vied Super solid heart`
    这种东西：连着四五个 1~3 字母的词。真句子不会这样，可以直接扔掉。
    """
    words = text.split()
    if len(words) < 4:
        return False
    short = sum(1 for w in words if w.isalpha() and len(w) <= 3)
    return short / len(words) > 0.6


def _trans_ok(trans, direction):
    """译文校验：反方向残留源语言说明这次翻译没成，直接丢弃比显示乱码好。"""
    if not trans or not trans.strip():
        return False
    if _looks_like_garbage(trans):
        return False
    if direction == "zh2en":
        # 译文里残留任何一个汉字都算没翻成。这里不能用 _HAN_RE——它要求
        # 至少两个汉字，`好, implement.` 这种单字残留会被漏过去。
        return not re.search(r"[\u4e00-\u9fff]", trans)
    if direction == "en2zh":
        return bool(re.search(r"[\u4e00-\u9fff]", trans))
    return True


_SENT_END = "。！？；：…」』）】》!?.;:)"
_SENT_START = "「『（【《(\"'"


def _merge_lines(lines):
    """把被换行切断的同一段落合并成一条，避免逐行翻译把句子拆碎。"""
    if not lines:
        return []

    def _h(ln):
        """取行高，至少返回 1，避免后面做除法时除零。"""
        return max(1, (ln.get("y1") or 0) - (ln.get("y0") or 0))

    out = []
    cur = None
    for ln in lines:
        item = {
            "text": (ln.get("text") or "").strip(),
            "conf": ln.get("conf") or 0,
            "x0": ln.get("x0") or 0,
            "y0": ln.get("y0") or 0,
            "x1": ln.get("x1") or 0,
            "y1": ln.get("y1") or 0,
            "span": 1,
        }
        if not item["text"]:
            continue
        if cur is None:
            cur = item
            continue

        gap = item["y0"] - cur["y1"]
        overlap = min(cur["x1"], item["x1"]) - max(cur["x0"], item["x0"])
        same = (
            0 <= gap < _h(cur) * 1.15
            and overlap > 0
            and cur["text"][-1] not in _SENT_END
            and item["text"][0] not in _SENT_START
        )
        if same:
            cur["text"] += item["text"]
            cur["conf"] = min(cur["conf"], item["conf"])
            cur["x0"] = min(cur["x0"], item["x0"])
            cur["x1"] = max(cur["x1"], item["x1"])
            cur["y1"] = item["y1"]
            cur["span"] += 1
        else:
            out.append(cur)
            cur = item
    if cur:
        out.append(cur)
    return out



# ── 译文浮层渲染 ──────────────────────────────────────────────
# 不在 GTK/St 里排文字，改用 PIL 把译文画成一张透明 PNG。
# 控件排版不可控：测量宽度和渲染宽度稍有出入就会静默裁掉一行，
# 字号一大就暴露。PIL 是所见即所得，画多大就是多大。
FONT_CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
_FONT_CACHE = {}


def portal_grab(out_path, timeout=25):
    """用 portal 非交互截图抓全屏，按 rect 裁剪后写到 out_path。

    为什么不走 shell 扩展里的 composite_to_stream：那条路要求扩展从 Stage
    纹理里裁，实测在 GNOME 50 上拿到的纹理和选区几何对不齐，裁出来是空白
    小图。portal 的 interactive=false 不需要任何确认框，截完直接落盘到
    截图目录，我们复制一份再裁，稳。
    """
    import shutil
    import time as _time

    shot_dir = PORTAL_SHOT_DIR
    before = set(os.listdir(shot_dir)) if os.path.isdir(shot_dir) else set()

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    token = f"snip{os.getpid()}{int(_time.time() * 1000) % 100000}"
    opts = {
        "handle_token": GLib.Variant("s", token),
        "interactive": GLib.Variant("b", False),
    }
    params = GLib.Variant("(sa{sv})", ("", opts))
    try:
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot",
            "Screenshot",
            params, None, Gio.DBusCallFlags.NONE, 5000, None)
    except Exception as exc:
        sys.stderr.write(f"portal call failed: {exc}\n")
        return None

    deadline = _time.time() + timeout
    while _time.time() < deadline:
        if os.path.isdir(shot_dir):
            fresh = [n for n in os.listdir(shot_dir)
                     if n not in before and n.lower().endswith(".png")]
            if fresh:
                src = os.path.join(shot_dir, sorted(fresh)[-1])
                shutil.copyfile(src, out_path)
                # portal 把全屏图直接留在图片目录，用完删掉，别往里堆垃圾
                try:
                    os.unlink(src)
                except OSError:
                    pass
                return out_path
        _time.sleep(0.2)
    sys.stderr.write("portal grab timed out\n")
    return None


def crop_to_rect(path, rect):
    """把全屏截图裁成选区。rect 是物理像素的 (x, y, w, h)。"""
    x, y, w, h = rect
    img = Image.open(path)
    box = (
        max(0, int(x)), max(0, int(y)),
        min(img.width, int(x + w)), min(img.height, int(y + h)),
    )
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return None
    img.crop(box).save(path)
    return path


def _font(size):
    """按字号取字体对象。PIL 每次 new 字体都有开销，这里按字号缓存。"""
    size = max(6, int(size))
    if size not in _FONT_CACHE:
        try:
            _FONT_CACHE[size] = ImageFont.truetype(FONT_CJK, size, index=2)
        except Exception:  # noqa: BLE001
            _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def _wrap(draw, text, font, max_w):
    """断行。阈值留 1.5% 余量：PIL 用字体度量累加宽度，遇到弯引号或回退字形
    时比实际画出来的窄，量着刚好放下的行会顶出块外。

    拉丁文按单词断，中文按字符断。中译英时如果按字符断，英文单词会从中间
    被切开（"sheets" 变 "sheet s"），读起来是坏的。
    """
    limit = max_w * 0.985

    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if " " in text and latin > len(text) * 0.5:
        rows, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=font) > limit and cur:
                rows.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            rows.append(cur)
        return rows

    rows, cur = [], ""
    for ch in text:
        t = cur + ch
        if draw.textlength(t, font=font) > limit and cur:
            rows.append(cur)
            cur = ch
        else:
            cur = t
    if cur:
        rows.append(cur)
    return rows


def render_overlay(src_png, lines, out_path, whole_text=""):
    """把译文画成和原图同尺寸的透明 PNG，块位置对齐原文 bbox。"""
    img = Image.open(src_png).convert("RGBA")
    width, height = img.size
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    hs = sorted(l["y1"] - l["y0"] for l in lines if l["y1"] > l["y0"])
    med_h = hs[len(hs) // 2] if hs else 18
    base = max(9.0, min(64.0, med_h * 0.76))

    def draw_block(x0, y0, bw, bh, text, limit_bottom=None):
        """画一个译文块：先按可用宽高挑字号，再画圆角底，最后逐行写字。"""
        pad = 3
        # 字号选择按优先级排队试，目的是「内容必须放得下」优先于「块别太高」：
        #   1. 原文块高 × 1.3            —— 最好看，也不明显压住下一块
        #   2. 下一块的顶边              —— 中译英时英文比中文长得多，块会往下长，
        #                                   不拦住就会盖住下一段原文，两块叠在一起读不出顺序
        #   3. 画布剩余高度              —— 最后的手段，至少保证字看得全
        # 每个上限都从大字号往小找，前一个找不到才降级。
        hi = max(8, int(base * 1.8))
        floor_fs = 6  # 再小就纯属糊了，不如让块顶到画布边
        caps = []
        for c in (int(bh * 1.3),
                  int(limit_bottom - y0 - 2) if limit_bottom else None,
                  int(height - y0 - 2)):
            if c is None:
                continue
            c = max(c, 12)
            if c not in caps:
                caps.append(c)

        pick = None
        for cap in caps:
            for fs in range(hi, floor_fs - 1, -1):
                font = _font(fs)
                rows = _wrap(draw, text, font, bw - pad * 2)
                line_h = max(1, int(round(fs * 1.32)))
                need = len(rows) * line_h + 2
                if need <= cap:
                    pick = (font, rows, line_h, need)
                    break
            if pick:
                break
        if pick is None:
            font = _font(floor_fs)
            rows = _wrap(draw, text, font, bw - pad * 2)
            line_h = max(1, int(round(floor_fs * 1.32)))
            pick = (font, rows, line_h, len(rows) * line_h + 2)
        font, rows, line_h, need = pick
        box_h = max(bh, need)
        draw.rounded_rectangle(
            [x0 - 1, y0, x0 + bw + 1, y0 + box_h],
            radius=3, fill=(20, 21, 26, 236))
        ty = y0 + max(0, (box_h - need) // 2)
        max_line_w = bw - pad * 2
        for row in rows:
            # 兜底：万一 _wrap 还是估宽了，画之前按实测宽度截断。
            # 宁可少几个字，也不能让行尾飘到黑块外面。
            while row and draw.textlength(row, font=font) > max_line_w:
                row = row[:-1]
            draw.text((x0 + pad, ty), row, font=font, fill=(255, 255, 255, 255))
            ty += line_h

    if lines:
        for i, ln in enumerate(lines):
            trans = (ln.get("trans") or "").strip()
            if not trans:
                continue
            x0 = int(ln.get("x0", 0))
            y0 = int(ln.get("y0", 0))
            bw = max(int(ln.get("x1", 0)) - x0, 24)
            bh = max(int(ln.get("y1", 0)) - y0, 8)
            # OCR 有时给出很窄的 bbox（一行只剩个括号或半个词），按那个宽度
            # 排版会把字压成竖条。给一个下限：至少容得下译文在 base 字号下
            # 的宽度，但不能超出画布右边。
            if trans:
                _nat = draw.textlength(trans, font=_font(int(base)))
                bw = max(bw, min(int(_nat) + 8, width - x0 - 2))
            nxt = int(lines[i + 1].get("y0", 0)) if i + 1 < len(lines) else None
            draw_block(x0, y0, bw, bh, trans, nxt)
    elif whole_text.strip():
        draw_block(8, 8, width - 16, height - 16, whole_text.strip())

    layer.save(out_path, "PNG")
    return out_path


def run_ocr(path):
    """OCR 入口。先放大再识别（小字识别率提升明显），识别完把 bbox 缩回原图坐标。"""
    scaled, tmp, factor = _upscale_for_ocr(path)
    try:
        data = _run_ocr_raw(scaled)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    if factor > 1:
        for ln in data.get("lines") or []:
            for k in ("x0", "y0", "x1", "y1"):
                ln[k] = int(round((ln.get(k) or 0) / factor))
    return data


def _run_ocr_raw(path):
    """起 node 子进程跑 ocr.mjs，把 stdout 的 JSON 读回来。"""
    proc = subprocess.run(
        [NODE, os.path.join(BASE, "ocr.mjs"), path, OCR_LANGS],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=BASE,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "").strip()[-300:] or "OCR 进程失败")
    return json.loads(proc.stdout or "{}")


# ---------------------------------------------------------------- UI
class TranslateWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        """搭窗口骨架：加载页、原文页、译文页，三页叠在同一个 Stack 里。"""
        super().__init__(application=app, title="截图翻译")
        self.set_default_size(660, 500)
        self.target_lang = None
        self.src_text = ""
        self.trans_text = ""

        self.toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        self.btn_copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="复制译文")
        self.btn_copy.connect("clicked", self.on_copy)
        self.btn_shot = Gtk.Button(icon_name="camera-photo-symbolic", tooltip_text="重新截图")
        self.btn_shot.connect("clicked", self.on_reshot)
        header.pack_start(self.btn_copy)
        header.pack_start(self.btn_shot)

        self.lang_btn = Gtk.MenuButton()
        self.lang_btn.set_child(Gtk.Label(label="自动"))
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for name, code in LANGS:
            b = Gtk.Button(label=name)
            b.add_css_class("flat")
            b.set_halign(Gtk.Align.FILL)
            b.connect("clicked", self.on_lang, name, code)
            box.append(b)
        pop.set_child(box)
        self.lang_btn.set_popover(pop)
        header.pack_end(self.lang_btn)

        self.toolbar.add_top_bar(header)
        self.set_content(self.toolbar)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.toolbar.set_content(self.stack)

        # 加载页
        lb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        lb.set_valign(Gtk.Align.CENTER)
        lb.set_halign(Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(34, 34)
        self.status = Gtk.Label(label="准备中…")
        lb.append(self.spinner)
        lb.append(self.status)
        self.stack.add_named(lb, "loading")

        # 结果页
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(820)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.content.set_margin_top(22)
        self.content.set_margin_bottom(28)
        self.content.set_margin_start(22)
        self.content.set_margin_end(22)

        self.meta = Gtk.Label(label="", xalign=0)
        self.meta.add_css_class("meta")
        self.trans_label = Gtk.Label(label="", xalign=0)
        self.trans_label.set_wrap(True)
        self.trans_label.set_selectable(True)
        self.trans_label.set_valign(Gtk.Align.START)
        self.trans_label.add_css_class("trans")

        self.expander = Gtk.Expander(label="原文")
        self.src_label = Gtk.Label(label="", xalign=0)
        self.src_label.set_wrap(True)
        self.src_label.set_selectable(True)
        self.src_label.set_margin_top(8)
        self.src_label.add_css_class("src")
        self.expander.set_child(self.src_label)

        self.content.append(self.meta)
        self.content.append(self.trans_label)
        self.content.append(Gtk.Separator())
        self.content.append(self.expander)
        clamp.set_child(self.content)
        scroller.set_child(clamp)
        self.stack.add_named(scroller, "result")

        # 错误页
        self.err_page = Adw.StatusPage()
        self.err_page.set_icon_name("dialog-warning-symbolic")
        self.err_page.set_title("没识别出来")
        self.stack.add_named(self.err_page, "error")

        for w in (self.btn_copy,):
            w.set_sensitive(False)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

    def on_key(self, _c, keyval, _kc, _st):
        """Esc 关窗口。"""
        if keyval in (Gdk.KEY_Escape,):
            self.close()
            return True
        return False

    # ---------- 流程
    def start_flow(self, path=None):
        """开始一次完整流程：拿图（截图或指定文件）→ OCR → 翻译。"""
        self.stack.set_visible_child_name("loading")
        self.spinner.start()
        if path:
            self.status.set_text("正在识别文字…")
            self._process(path)
            return

        def shot():
            """在后台线程里弹 portal 选区截图，别卡住 GTK 主循环。"""
            dbg("flow: start screenshot")
            GLib.idle_add(self.hide)
            time.sleep(0.12)
            img = portal_screenshot()
            dbg(f"flow: got image {img}")
            GLib.idle_add(self.present)
            if not img:
                GLib.idle_add(self.app.quit)
                return
            GLib.idle_add(self.status.set_text, "正在识别文字…")
            self._process(img)

        threading.Thread(target=shot, daemon=True).start()

    def _process(self, path):
        """把处理丢到后台线程，OCR 和翻译都是秒级的，放主线程会卡界面。"""
        threading.Thread(target=self._work, args=(path,), daemon=True).start()

    def _work(self, path):
        """OCR + 翻译的实际执行体，跑在后台线程里。"""
        try:
            dbg("flow: ocr start")
            data = run_ocr(path)
            dbg("flow: ocr done")
            text = clean_text(data.get("text", ""))
            if not text.strip():
                raise RuntimeError("图里没有找到可识别的文字")
            target = self.target_lang
            if not target:
                target = "en" if guess_lang(text) == "zh" else "zh-CN"
            GLib.idle_add(self.status.set_text, "正在翻译…")
            result = translate(text, target)
            GLib.idle_add(self._done, text, result, target)
        except Exception as exc:  # noqa: BLE001
            GLib.idle_add(self._fail, str(exc))

    def _done(self, src, trans, target):
        """成功后填内容并切到译文页。"""
        self.spinner.stop()
        self.src_text, self.trans_text = src, trans
        name = dict((c, n) for n, c in LANGS).get(target, target)
        self.meta.set_text(f"→ {name}")
        self.trans_label.set_text(trans)
        self.src_label.set_text(src)
        self.btn_copy.set_sensitive(True)
        self.stack.set_visible_child_name("result")

    def _fail(self, msg):
        """出错时切到错误页，把原因显示出来。"""
        self.spinner.stop()
        self.err_page.set_description(msg)
        self.stack.set_visible_child_name("error")

    # ---------- 交互
    def on_copy(self, _btn):
        """复制译文到剪贴板。"""
        if self.trans_text:
            self.get_clipboard().set(self.trans_text)
            self.btn_copy.set_icon_name("object-select-symbolic")
            GLib.timeout_add(1200, lambda: (self.btn_copy.set_icon_name("edit-copy-symbolic"), False)[1])

    def on_reshot(self, _btn):
        """重新截图，整个流程重来一遍。"""
        self.start_flow()

    def on_lang(self, _btn, name, code):
        """切目标语言后，用已经识别好的原文重新翻译，不用重新 OCR。"""
        self.lang_btn.set_child(Gtk.Label(label=name))
        self.lang_btn.popover.popdown()
        self.target_lang = code
        if self.src_text:
            self.stack.set_visible_child_name("loading")
            self.spinner.start()
            self.status.set_text("正在翻译…")
            threading.Thread(target=self._retrans, daemon=True).start()

    def _retrans(self):
        """用已识别的原文按新目标语言重翻。"""
        try:
            res = translate(self.src_text, self.target_lang)
            GLib.idle_add(self._done, self.src_text, res, self.target_lang)
        except Exception as exc:  # noqa: BLE001
            GLib.idle_add(self._fail, str(exc))


class App(Adw.Application):
    def __init__(self, app_id="io.github.sniptranslate.App"):
        """搭窗口骨架：加载页、原文页、译文页，三页叠在同一个 Stack 里。"""
        super().__init__(application_id=app_id)
        self.win = None

    def do_activate(self):
        """加载 CSS、建窗口。"""
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.win = TranslateWindow(self)
        self.win.start_flow(open_target)
        self.win.present()


open_target = None

if __name__ == "__main__":
    argv = sys.argv[1:]

    # 无窗口模式：给 GNOME Shell 扩展用，输出一行 JSON 到 stdout
    if "--json" in argv:
        img = None
        rect = None
        if "--rect" in argv:
            _r = argv.index("--rect")
            if _r + 1 < len(argv):
                try:
                    rect = [int(v) for v in argv[_r + 1].split(",")]
                except ValueError:
                    rect = None
        if rect and len(rect) == 4:
            # 扩展只传选区矩形，截图和裁剪都在这里做
            img = os.path.join(GLib.get_tmp_dir(),
                               f"snip-grab-{os.getpid()}.png")
            if not portal_grab(img) or not crop_to_rect(img, rect):
                print(json.dumps({"error": "截屏失败，请重试"},
                                 ensure_ascii=False))
                sys.exit(1)
        elif "--last" in argv:
            img = latest_shot()
        elif "--file" in argv:
            _i = argv.index("--file")
            if _i + 1 < len(argv):
                img = argv[_i + 1]
        if not img:
            print(json.dumps({"error": "missing --file or --rect"},
                             ensure_ascii=False))
            sys.exit(1)
        try:
            data = run_ocr(img)
            lines = _merge_lines(data.get("lines") or [])
            text = clean_text(data.get("text", ""))
            if not lines and not text.strip():
                raise RuntimeError("图里没有找到可识别的文字")
            direction = "auto"
            if "--direction" in argv:
                _d = argv.index("--direction")
                if _d + 1 < len(argv):
                    direction = argv[_d + 1]
            if direction == "zh2en":
                target, src_lang = "en", "zh-CN"
            elif direction == "en2zh":
                target, src_lang = "zh-CN", "en"
            elif direction == "zh2ja":
                target, src_lang = "ja", "zh-CN"
            else:
                src_lang = "auto"
                target = "en" if guess_lang(text) == "zh" else "zh-CN"
            out_lines = []
            if lines:
                from concurrent.futures import ThreadPoolExecutor

                def _one(item):
                    """翻译单行，顺带清洗译文和反向校验。"""
                    src = item.get("text", "")
                    # tesseract 常把英文大写 I 认成竖线，翻译前还原
                    if src_lang == "en" and ("|" in src or "｜" in src):
                        src = src.replace("｜", "I").replace("|", "I")
                    if (item.get("conf") or 0) < 55:
                        return None
                    tr = translate_line(src, target, src_lang, direction)
                    if tr is None:
                        return None
                    tr = _clean_trans(tr, direction)
                    if not _trans_ok(tr, direction):
                        return None
                    return {
                        "text": src, "trans": tr,
                        "x0": item.get("x0", 0), "y0": item.get("y0", 0),
                        "x1": item.get("x1", 0), "y1": item.get("y1", 0),
                        "span": item.get("span", 1),
                    }

                with ThreadPoolExecutor(max_workers=4) as ex:
                    out_lines = [x for x in ex.map(_one, lines) if x]
                if not out_lines:
                    want = "中文" if direction == "zh2en" else "英文"
                    print(json.dumps({"empty": True,
                                      "message": f"选区里没有{want}",
                                      "direction": direction}, ensure_ascii=False))
                    sys.exit(0)
                result = "\n".join(l["trans"] for l in out_lines)
            else:
                result = translate(text, target, src_lang)
            payload = {"src": text, "trans": result, "lang": target,
                       "direction": direction, "lines": out_lines}
            if "--render" in argv and out_lines:
                try:
                    out_png = os.path.join(
                        GLib.get_tmp_dir(),
                        f"snip-overlay-{os.getpid()}-{int(time.time() * 1000)}.png")
                    render_overlay(img, out_lines, out_png)
                    payload["overlay"] = out_png
                    payload["overlay_size"] = list(Image.open(out_png).size)
                except Exception as exc:  # noqa: BLE001
                    payload["render_error"] = str(exc)
            print(json.dumps(payload, ensure_ascii=False))
            sys.exit(0)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
            sys.exit(1)

    if "--last" in argv:
        open_target = latest_shot()
    elif "--file" in argv:
        i = argv.index("--file")
        if i + 1 < len(argv):
            open_target = argv[i + 1]
    app_id = f"io.github.sniptranslate.App{os.getpid()}"
    app = App(app_id)
    sys.exit(app.run([sys.argv[0]]))
