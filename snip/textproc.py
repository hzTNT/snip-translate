"""文本清洗、合行、方向过滤 —— 全是纯函数，不碰网络也不碰 GTK。

方向语义：
    zh2en  只翻汉字片段，英文原样保留
    en2zh  只翻非汉字片段，汉字原样保留
    auto   整行送去翻译，由后端判断语种
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from .translator import translate

HAN_CHAR = re.compile(r"[\u4e00-\u9fff]")
# 连续汉字（允许中间夹空格）：只有这样才能避免单字被当成片段反复请求
HAN_RUN = re.compile(r"[\u4e00-\u9fff](?:[ \t]*[\u4e00-\u9fff])+")
LATIN = re.compile(r"[A-Za-z]")
NON_HAN_RUN = re.compile(r"[^\u4e00-\u9fff\n]+")

# 列表项开头：破折号/圆点/数字序号。合行时不能把它们接到上一行末尾
_LIST_HEAD = re.compile(r"^(?:[•·\-*]+\s|\d+[.)、]\s?)")
# 句末标点：到这里就该另起一段，不能往前接
_SENT_END = "。！？；：…」』）】》!?"
_SENT_START = "「『（【《(\"'"

_ZH_PUNCT = str.maketrans({
    "，": ", ", "。": ". ", "！": "! ", "？": "? ", "；": "; ",
    "：": ": ", "、": ", ", "（": " (", "）": ") ", "「": ' "',
    "」": '" ', "『": ' "', "』": '" ', "　": " ",
})

# 弯引号统一成直引号：Noto Sans SC 没有这些字形，PIL 会回退到别的字体，
# 量出来的宽度和实际画出来的不一致，行尾就顶出块外。
_QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...",
})

# OCR 会把表格线、下划线认成一行内容，整行只有这些符号时直接丢掉
_SEPARATOR = re.compile(r"^[|_\-—–=·•\s]+$")

# OCR 常在汉字之间插空格（tesseract 按词切分）。中文本来不用空格分词，
# 留着会同时毁掉翻译质量（后端按空格断词）和贴图排版，所以一律挤掉。
_CJK_GAP = re.compile(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])")


def despace_cjk(text):
    """删掉汉字之间的空格；汉字与英文、英文之间的空格保持原样。"""
    if not text:
        return text or ""
    return _CJK_GAP.sub("", text)


def clean_text(raw):
    """清掉 OCR 噪声行，并把被 OCR 断开的汉字行接回去。

    只接「上一行以汉字结尾、下一行以汉字开头」的情况；句末标点后不接，
    否则两句话会被挤成一行，译文块的行数也跟着乱。
    """
    lines = []
    for line in raw.splitlines():
        line = despace_cjk(line.strip())
        if line and not _SEPARATOR.match(line):
            lines.append(line)

    out = []
    for line in lines:
        prev = out[-1] if out else ""
        if (
            prev
            and HAN_CHAR.match(prev[-1])
            and prev[-1] not in _SENT_END
            and HAN_CHAR.match(line[0])
            and not _LIST_HEAD.match(line)
        ):
            out[-1] = prev + line
        else:
            out.append(line)
    return "\n".join(out)


def _height(line):
    """行高，至少返回 1，避免后面做除法时除零。"""
    return max(1, (line.get("y1") or 0) - (line.get("y0") or 0))


_WORD_TAIL = re.compile(r"[A-Za-z0-9,;:)\]]$")
_WORD_HEAD = re.compile(r"[A-Za-z0-9(\[]")


def _needs_space(left, right):
    """英文断行拼回去要补空格；中文断行直接拼，补了就成了「中 文」。"""
    return bool(_WORD_TAIL.search(left) and _WORD_HEAD.match(right))


def merge_lines(lines):
    """把被换行切断的同一段落合并成一条，避免逐行翻译把句子拆碎。"""
    out = []
    cur = None
    # 上一行自身的高度。不能用 cur 的 bbox 高度：合并后它越来越高，
    # 拿它当阈值，阈值跟着膨胀，最后会把跨栏的大标题也吞进来。
    last_h = 1
    for line in lines or []:
        item = {
            "text": (line.get("text") or "").strip(),
            "conf": line.get("conf") or 0,
            "x0": line.get("x0") or 0,
            "y0": line.get("y0") or 0,
            "x1": line.get("x1") or 0,
            "y1": line.get("y1") or 0,
            "span": 1,
        }
        if not item["text"]:
            continue
        if cur is None:
            cur = item
            last_h = _height(item)
            continue

        gap = item["y0"] - cur["y1"]
        overlap = min(cur["x1"], item["x1"]) - max(cur["x0"], item["x0"])
        # 字号差太多的两行不是一段：正文接标题、小字接大字都要断开，
        # 否则合并出来的 bbox 会把中间那行标题整片盖掉。
        ratio = _height(item) / last_h
        same_size = 0.62 <= ratio <= 1.6
        same_paragraph = (
            0 <= gap < last_h * 0.9
            and overlap > 0
            and same_size
            and cur["text"][-1] not in _SENT_END
            and item["text"][0] not in _SENT_START
        )
        if same_paragraph:
            # 英文行之间要补空格，中文行直接拼；否则会拼出 "mainlyby"
            joiner = " " if _needs_space(cur["text"], item["text"]) else ""
            cur["text"] += joiner + item["text"]
            cur["conf"] = min(cur["conf"], item["conf"])
            cur["x0"] = min(cur["x0"], item["x0"])
            cur["x1"] = max(cur["x1"], item["x1"])
            cur["y1"] = item["y1"]
            cur["span"] += 1
            last_h = _height(item)
        else:
            out.append(cur)
            cur = item
            last_h = _height(item)
    if cur:
        out.append(cur)
    return out


def _translate_blocks(text, pattern, target, src_lang, direction):
    """只翻匹配到的片段，其余原样保留。多片段并发，避免串行等网络。"""
    # 整段几乎都是源语言时直接整段翻：一次请求、保留上下文，比逐块翻更准。
    # 混排（比如英文句子里夹着中文名）不算，那种逐段翻才不会把中文改坏。
    matches = list(pattern.finditer(text))
    if matches:
        covered = sum(len(m.group()) for m in matches)
        total = len(text.strip())
        foreign = HAN_CHAR.findall(text) if direction == "en2zh" else LATIN.findall(text)
        if total and covered >= total * 0.7 and len(foreign) <= total * 0.15:
            whole = text.strip()
            try:
                translated = translate(whole, target, src_lang)
            except Exception:  # noqa: BLE001
                translated = None
            if translated and translated != whole:
                return translated

    pieces = []   # 按原文顺序排好的片段，None 是等并发结果回填的占位
    jobs = []     # (片段下标, 去掉首尾空白后的文本, 前导空白, 尾随空白)

    last = 0
    for match in pattern.finditer(text):
        if match.start() > last:
            pieces.append(text[last:match.start()])
        chunk = match.group()
        if LATIN.search(chunk) or HAN_RUN.search(chunk):
            stripped = chunk.strip()
            lead = chunk[: len(chunk) - len(chunk.lstrip())]
            tail = chunk[len(chunk.rstrip()):]
            if stripped:
                jobs.append((len(pieces), stripped, lead, tail))
                pieces.append(None)
            else:
                pieces.append(chunk)
        else:
            pieces.append(chunk)
        last = match.end()
    if last < len(text):
        pieces.append(text[last:])

    def _run(job):
        index, source, lead, tail = job
        try:
            translated = translate(source, target, src_lang)
        except Exception:  # noqa: BLE001
            translated = source
        return index, lead + translated + tail

    if jobs:
        with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as pool:
            for index, piece in pool.map(_run, jobs):
                pieces[index] = piece

    return "".join(piece for piece in pieces if piece is not None)


def translate_line(src, target, src_lang, direction):
    """按方向做行级过滤；该行不含目标源语言时返回 None。"""
    if direction == "zh2en":
        if not HAN_RUN.search(src):
            return None
        return _translate_blocks(src, HAN_RUN, target, src_lang, direction)
    if direction == "en2zh":
        if not LATIN.search(src):
            return None
        return _translate_blocks(src, NON_HAN_RUN, target, src_lang, direction)
    return translate(src, target, src_lang)


def normalize_source(text, src_lang):
    """tesseract 常把英文大写 I 认成竖线，翻译前还原。"""
    if src_lang == "en" and ("|" in text or "｜" in text):
        return text.replace("｜", "I").replace("|", "I")
    return text


def clean_translation(trans, direction):
    """译文里残留的中文标点转半角，并收拾重复的空格与句号。"""
    if not trans:
        return trans
    trans = trans.translate(_QUOTE_MAP)
    if direction != "zh2en":
        return trans
    out = trans.translate(_ZH_PUNCT)
    out = re.sub(r"([,.!?;:])(?:\s*\1)+", r"\1", out)
    out = re.sub(r"([.!?;:])\s*,", r"\1", out)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


def _looks_like_garbage(text):
    """粗筛 OCR 碎词行。

    tesseract 遇到小字中英混排会吐一串 1~3 字母的词，
    例如 pa FH EHO vd ao Xu。真句子不会这样，直接扔掉。
    """
    words = text.split()
    if len(words) < 4:
        return False
    short = sum(1 for w in words if w.isalpha() and len(w) <= 3)
    return short / len(words) > 0.6


def translation_ok(trans, direction):
    """译文校验：反方向残留源语言说明没翻成，丢弃比显示乱码好。"""
    if not trans or not trans.strip():
        return False
    if _looks_like_garbage(trans):
        return False
    if direction == "zh2en":
        # 这里不能用 HAN_RUN（要求至少两个汉字），否则单个汉字的残留会漏过
        return not HAN_CHAR.search(trans)
    if direction == "en2zh":
        return bool(HAN_CHAR.search(trans))
    return True


def translate_lines(lines, direction, target, src_lang, min_conf=55, workers=4):
    """逐行翻译、过滤、清洗，返回可渲染的行（带原文 bbox）。

    置信度太低、方向不匹配、翻译失败的行直接丢弃；渲染层只处理剩下的。
    """
    def _one(item):
        source = despace_cjk(normalize_source(item.get("text", ""), src_lang))
        if (item.get("conf") or 0) < min_conf:
            return None
        trans = translate_line(source, target, src_lang, direction)
        if trans is None:
            return None
        trans = clean_translation(trans, direction)
        if not translation_ok(trans, direction):
            return None
        return {
            "text": source,
            "trans": trans,
            "x0": item.get("x0", 0),
            "y0": item.get("y0", 0),
            "x1": item.get("x1", 0),
            "y1": item.get("y1", 0),
            "span": item.get("span", 1),
        }

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [row for row in pool.map(_one, lines) if row]
