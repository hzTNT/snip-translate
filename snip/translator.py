"""翻译后端：Google 免费端点优先，MyMemory 兜底，都失败就原样返回。

只用 urllib，不依赖 gi/PIL，方便单测和命令行复用。
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
# 单次请求的最大字符数。太长会被端点截断或直接 400
CHUNK = 1600
# 多块并发数。免费端点会限流，再高收益不大
PARALLEL = 4


def _http(url, timeout=12):
    """发一个 GET，返回解码后的文本。超时或非 200 直接抛异常，由调用方换源。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def _google(text, target, source="auto"):
    """Google 免费端点。返回形状有两种：旧的 [[译文, 检测语言]] 和现在的 [译文]。"""
    query = urllib.parse.urlencode(
        {"client": "dict-chrome-ex", "sl": source, "tl": target, "q": text}
    )
    data = json.loads(_http("https://clients5.google.com/translate_a/t?" + query))
    if isinstance(data, list) and data:
        head = data[0]
        if isinstance(head, list) and head:
            return head[0] or ""
        if isinstance(head, str):
            return head
    return ""


def _mymemory(text, target, source="auto"):
    """MyMemory 兜底。免费额度小但稳定，主源挂了才走这里。"""
    src = guess_lang(text) if source == "auto" else source
    if target.lower().startswith("zh"):
        target = "zh-CN"
    query = urllib.parse.urlencode({"q": text, "langpair": f"{src}|{target}"})
    data = json.loads(_http("https://api.mymemory.translated.net/get?" + query))
    return (data.get("responseData") or {}).get("translatedText") or ""


def _split(text, limit=CHUNK):
    """按段落切块，尽量不切断句子。"""
    if len(text) <= limit:
        return [text]
    out, buf = [], ""
    for para in text.split("\n"):
        if len(buf) + len(para) + 1 > limit and buf:
            out.append(buf)
            buf = para
        else:
            buf = (buf + "\n" + para) if buf else para
    if buf:
        out.append(buf)
    return out or [text]


def _translate_chunk(chunk, target, source):
    """翻一块：Google → MyMemory → 原文。永不抛异常。"""
    for backend in (_google, _mymemory):
        try:
            piece = backend(chunk, target, source)
        except Exception:  # noqa: BLE001 - 网络/解析错误都换下一个源
            piece = ""
        if piece:
            return piece.strip()
    return chunk  # 整体失败时原样返回，不丢内容


def translate(text, target="zh-CN", source="auto"):
    """翻译入口。长文本按段落切块后并发请求，结果按原顺序拼回去。"""
    text = text.strip()
    if not text:
        return ""
    chunks = _split(text)
    if len(chunks) == 1:
        return _translate_chunk(chunks[0], target, source)
    with ThreadPoolExecutor(max_workers=min(PARALLEL, len(chunks))) as pool:
        parts = list(pool.map(lambda c: _translate_chunk(c, target, source), chunks))
    return "\n".join(part.strip() for part in parts)


def guess_lang(text):
    """粗略判断主语言，用于 auto 场景挑目标语言。"""
    han = len(re.findall(r"[\u4e00-\u9fff]", text))
    kana = len(re.findall(r"[\u3040-\u30ff]", text))
    hangul = len(re.findall(r"[\uac00-\ud7af]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = max(han + kana + hangul + latin, 1)
    if kana / total > 0.08:
        return "ja"
    if hangul / total > 0.08:
        return "ko"
    if han / total > 0.25:
        return "zh"
    return "en"
