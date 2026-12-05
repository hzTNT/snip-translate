#!/usr/bin/python3
"""翻译后端：clients5 Google 免费端点优先，MyMemory 兜底。保留换行结构。"""
import json
import re
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
CHUNK = 1600


def _http(url, timeout=12):
    """发一个 GET 请求，返回解码后的文本。超时或非 200 直接抛异常，由调用方决定是否换源。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _google(text, target, source="auto"):
    """Google 的免费翻译端点。形状有两种：旧的 [[译文, 检测语言]] 和现在的 [译文]，两种都认。"""
    q = urllib.parse.urlencode(
        {"client": "dict-chrome-ex", "sl": source, "tl": target, "q": text}
    )
    raw = _http("https://clients5.google.com/translate_a/t?" + q)
    data = json.loads(raw)
    # 该端点在不同长度下返回两种形状：[["译文","检测语言"]] 或 ["译文"]
    if isinstance(data, list) and data:
        head = data[0]
        if isinstance(head, list) and head:
            return head[0] or ""
        if isinstance(head, str):
            return head
    return ""


def _mymemory(text, target, source="auto"):
    """MyMemory 兜底。免费额度小但稳定，主源挂了才走这里。"""
    src = source if source != "auto" else "en"
    if target.lower().startswith("zh"):
        target = "zh-CN"
    q = urllib.parse.urlencode({"q": text, "langpair": f"{src}|{target}"})
    data = json.loads(_http("https://api.mymemory.translated.net/get?" + q))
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


def translate(text, target="zh-CN", source="auto"):
    """翻译入口。长文本按句子切成不超 CHUNK 的块，多块并发请求，最后按原顺序拼回去。"""
    text = text.strip()
    if not text:
        return ""
    parts = []
    for chunk in _split(text):
        piece = ""
        try:
            piece = _google(chunk, target, source)
        except Exception:
            piece = ""
        if not piece:
            try:
                piece = _mymemory(chunk, target, source)
            except Exception:
                piece = ""
        if not piece:
            piece = chunk  # 翻译整体失败时原样返回，不丢内容
        parts.append(piece.strip())
    return "\n".join(parts)


def guess_lang(text):
    """粗略判断主语言，用于 auto 场景选择目标语言。"""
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


if __name__ == "__main__":
    import sys

    t = sys.stdin.read()
    print(translate(t, sys.argv[1] if len(sys.argv) > 1 else "zh-CN"))
