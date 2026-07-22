#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core.py
=======

英语学习工具的核心处理模块（可被 CLI 与网站复用）。

功能：
    1. 从 YouTube 抓取英文字幕（youtube-transcript-api，失败回退 yt-dlp）
    2. 合并为便于阅读的段落
    3. 逐段中文翻译（Google 免费翻译）
    4. 关键词讲解：中文意思 + 音标(IPA) + 词性 + 英文释义 + 例句 + 近义词
    5. 生成排版精美的 Word 文档（含底部大标题 + 生词总表）
    6. 生成更“有人味”的 AI 男声朗读音频（Edge 在线 TTS，按句合成、自然停顿、
       语速/音调可调、自动挑选更自然的嗓音）

对外主入口：process_video(url, ...) -> dict
所有联网/重依赖均在函数内部按需导入，import core 本身很轻。
"""

import asyncio
import glob
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request

# --------------------------------------------------------------------------- #
# 配置默认值
# --------------------------------------------------------------------------- #
DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"   # 更自然、更有人味的男声
DEFAULT_RATE = "-4%"                               # 略放慢，利于学习且更从容
DEFAULT_PITCH = "+0Hz"
DEFAULT_TARGET_LANG = "zh-CN"
LANG_PREF = ["en", "en-US", "en-GB", "en-CA", "en-AU"]

# 自动回退的自然男声（当首选嗓音不可用时依次尝试）
NATURAL_VOICE_FALLBACKS = [
    "en-US-AndrewMultilingualNeural",
    "en-US-BrianMultilingualNeural",
    "en-US-GuyNeural",
    "en-US-EricNeural",
    "en-US-ChristopherNeural",
]

MAX_KEYWORDS_PER_PARA = 6
MAX_TOTAL_KEYWORDS = 150
PARAGRAPH_GAP_SECONDS = 2.0
PARAGRAPH_MAX_WORDS = 70

DICT_API = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"

STOPWORDS = set("""
a about above after again against all am an and any are aren't as at be because been
before being below between both but by can can't cannot could couldn't did didn't do
does doesn't doing don't down during each few for from further had hadn't has hasn't
have haven't having he he'd he'll he's her here here's hers herself him himself his how
how's i i'd i'll i'm i've if in into is isn't it it's its itself let's me more most
mustn't my myself no nor not of off on once only or other ought our ours ourselves out
over own same shan't she she'd she'll she's should shouldn't so some such than that
that's the their theirs them themselves then there there's these they they'd they'll
they're they've this those through to too under until up very was wasn't we we'd we'll
we're we've were weren't what what's when when's where where's which while who who's
whom why why's with won't would wouldn't you you'd you'll you're you've your yours
yourself yourselves get got just like really going gonna wanna know think thing things
one two also many much made make makes made way well yeah okay right okay said says say
will shall may might must upon every people time day today lot lots kind sort even still
back come came goes went done being able around another something someone anything
everything nothing however therefore actually basically literally maybe perhaps
""".split())

_DEBUG = False


def set_debug(flag):
    global _DEBUG
    _DEBUG = bool(flag)


def _dbg(*args):
    if _DEBUG:
        print("[debug]", *args, file=sys.stderr)


# --------------------------------------------------------------------------- #
# 依赖检查
# --------------------------------------------------------------------------- #
REQUIRED = {
    "youtube_transcript_api": "youtube-transcript-api",
    "deep_translator": "deep-translator",
    "docx": "python-docx",
    "requests": "requests",
}


def has_module(name):
    return importlib.util.find_spec(name) is not None


def missing_required():
    return [pip for mod, pip in REQUIRED.items() if not has_module(mod)]


# --------------------------------------------------------------------------- #
# URL / video id
# --------------------------------------------------------------------------- #
def extract_video_id(url_or_id):
    """从各种形式的 YouTube 链接中解析出 11 位 video id。"""
    if not url_or_id:
        return None
    url_or_id = url_or_id.strip()
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", url_or_id):
        return url_or_id
    parsed = urllib.parse.urlparse(url_or_id)
    host = (parsed.hostname or "").lower()
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
        if vid:
            return vid
    if "youtube" in host:
        qs = urllib.parse.parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            return qs["v"][0]
        m = re.search(r"/(embed|shorts|v|live)/([0-9A-Za-z_-]{11})", parsed.path)
        if m:
            return m.group(2)
    m = re.search(r"([0-9A-Za-z_-]{11})", url_or_id)
    return m.group(1) if m else None


def get_video_title(video_id):
    """通过 YouTube oEmbed 接口获取视频标题（无需 API Key）。"""
    api = ("https://www.youtube.com/oembed?url="
           + urllib.parse.quote(f"https://www.youtube.com/watch?v={video_id}", safe="")
           + "&format=json")
    try:
        req = urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            title = (data.get("title") or "").strip()
            if title:
                return title
    except Exception as exc:  # noqa: BLE001
        _dbg("oembed title failed:", exc)
    return None


# --------------------------------------------------------------------------- #
# 抓取字幕
# --------------------------------------------------------------------------- #
def _normalize_segments(raw):
    segs = []
    for item in raw:
        if isinstance(item, dict):
            text = item.get("text", "")
            start = float(item.get("start", 0) or 0)
            dur = float(item.get("duration", 0) or 0)
        else:  # FetchedTranscriptSnippet
            text = getattr(item, "text", "") or ""
            start = float(getattr(item, "start", 0) or 0)
            dur = float(getattr(item, "duration", 0) or 0)
        segs.append({"text": text, "start": start, "duration": dur})
    return segs


def fetch_via_transcript_api(video_id, languages):
    """使用 youtube-transcript-api 抓取字幕，兼容 1.x 与 0.6.x。"""
    from youtube_transcript_api import YouTubeTranscriptApi

    # -------- 新版 1.x：实例方法 --------
    try:
        api = YouTubeTranscriptApi()
        fetch = getattr(api, "fetch", None)
        if callable(fetch):
            fetched = fetch(video_id, languages=languages)
            if hasattr(fetched, "to_raw_data"):
                return _normalize_segments(fetched.to_raw_data())
            return _normalize_segments(list(fetched))
    except Exception as exc:  # noqa: BLE001
        _dbg("transcript-api v1 fetch failed:", exc)

    # -------- 旧版 0.6.x：静态方法 --------
    get_transcript = getattr(YouTubeTranscriptApi, "get_transcript", None)
    if callable(get_transcript):
        data = get_transcript(video_id, languages=languages)
        return _normalize_segments(data)

    raise RuntimeError("当前的 youtube-transcript-api 版本不受支持")


def _parse_json3(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    segs = []
    for ev in data.get("events", []):
        if "segs" not in ev:
            continue
        text = "".join(seg.get("utf8", "") for seg in ev["segs"]).strip()
        if not text:
            continue
        segs.append({
            "text": text,
            "start": float(ev.get("tStartMs", 0)) / 1000.0,
            "duration": float(ev.get("dDurationMs", 0)) / 1000.0,
        })
    return segs


def fetch_via_ytdlp(video_id, languages):
    """备用方案：用 yt-dlp 下载字幕（json3）并解析，同时返回标题。"""
    import yt_dlp  # type: ignore

    url = f"https://www.youtube.com/watch?v={video_id}"
    with tempfile.TemporaryDirectory() as tmp:
        opts = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": languages + ["en.*"],
            "subtitlesformat": "json3",
            "outtmpl": os.path.join(tmp, "%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        title = (info or {}).get("title")

        candidates = []
        for lang in languages:
            candidates += glob.glob(os.path.join(tmp, f"*.{lang}.json3"))
        candidates += glob.glob(os.path.join(tmp, "*en*.json3"))
        candidates += glob.glob(os.path.join(tmp, "*.json3"))
        seen = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            try:
                segs = _parse_json3(path)
                if segs:
                    return segs, title
            except Exception as exc:  # noqa: BLE001
                _dbg("json3 parse failed:", exc)
        return [], title


def get_transcript_and_title(video_id, languages):
    """抓取字幕（优先 transcript-api，失败则 yt-dlp）并返回 (segments, title)。"""
    title = get_video_title(video_id)

    try:
        segs = fetch_via_transcript_api(video_id, languages)
        if segs:
            return segs, title
        _dbg("transcript-api returned empty")
    except Exception as exc:  # noqa: BLE001
        _dbg("youtube-transcript-api failed:", exc)

    if has_module("yt_dlp"):
        _dbg("fallback to yt-dlp ...")
        try:
            segs, yt_title = fetch_via_ytdlp(video_id, languages)
            if not title and yt_title:
                title = yt_title
            if segs:
                return segs, title
        except Exception as exc:  # noqa: BLE001
            _dbg("yt-dlp failed:", exc)

    raise RuntimeError(
        "无法获取该视频的英文字幕。可能原因：视频没有英文字幕 / 该 IP 被 YouTube 限制。"
        "可尝试：1) 更换视频；2) 安装 yt-dlp；3) 使用代理。"
    )


# --------------------------------------------------------------------------- #
# 文本处理：清洗 + 分段
# --------------------------------------------------------------------------- #
def normalize_text(text):
    text = re.sub(r"\[[^\]]*\]", " ", text)     # 去掉 [Music] [Applause] 等
    text = re.sub(r"\([^)]*\)", " ", text)      # 去掉 (laughs) 等
    text = text.replace("\n", " ").replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def group_paragraphs(segments):
    """把大量短字幕合并成便于阅读的段落，返回 [(start_seconds, text), ...]。"""
    paras = []
    cur_words = []
    cur_start = None
    prev_end = None

    for seg in segments:
        text = normalize_text(seg["text"])
        if not text:
            continue
        start = seg["start"]
        end = start + seg.get("duration", 0)
        gap = (start - prev_end) if prev_end is not None else 0.0

        if cur_words and (gap >= PARAGRAPH_GAP_SECONDS or len(cur_words) >= PARAGRAPH_MAX_WORDS):
            paras.append((cur_start, " ".join(cur_words)))
            cur_words = []
            cur_start = None

        if cur_start is None:
            cur_start = start
        cur_words.extend(text.split())
        prev_end = end

    if cur_words:
        paras.append((cur_start, " ".join(cur_words)))

    # 合并意外产生的过短碎片
    merged = []
    for start, text in paras:
        if merged and len(text.split()) < 6:
            ps, pt = merged[-1]
            merged[-1] = (ps, pt + " " + text)
        else:
            merged.append((start, text))
    return merged


def fmt_timestamp(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"


# --------------------------------------------------------------------------- #
# 翻译
# --------------------------------------------------------------------------- #
_translate_cache = {}


def _split_by_length(text, max_len):
    parts, buf = [], ""
    for sentence in re.split(r"(?<=[.!?。！？])\s+", text):
        if not sentence:
            continue
        if len(buf) + len(sentence) + 1 > max_len and buf:
            parts.append(buf)
            buf = sentence
        else:
            buf = (buf + " " + sentence).strip()
    if buf:
        parts.append(buf)
    # 仍然超长（无标点的自动字幕）则按字符硬切
    final = []
    for p in parts:
        while len(p) > max_len:
            final.append(p[:max_len])
            p = p[max_len:]
        if p:
            final.append(p)
    return final or [text[:max_len]]


def translate_text(text, target=DEFAULT_TARGET_LANG):
    text = (text or "").strip()
    if not text:
        return ""
    key = (target, text)
    if key in _translate_cache:
        return _translate_cache[key]

    from deep_translator import GoogleTranslator

    translator = GoogleTranslator(source="auto", target=target)
    chunks = [text] if len(text) <= 4500 else _split_by_length(text, 4500)
    out = []
    for chunk in chunks:
        result = None
        for attempt in range(3):
            try:
                result = translator.translate(chunk)
                break
            except Exception as exc:  # noqa: BLE001
                _dbg("translate retry:", exc)
                time.sleep(1.2 * (attempt + 1))
        out.append(result or "[翻译失败]")
    translated = " ".join(out).strip()
    _translate_cache[key] = translated
    return translated


# --------------------------------------------------------------------------- #
# 关键词讲解
# --------------------------------------------------------------------------- #
_keyword_cache = {}

# 常见词性英文 -> 中文缩写
_POS_ZH = {
    "noun": "n. 名词",
    "verb": "v. 动词",
    "adjective": "adj. 形容词",
    "adverb": "adv. 副词",
    "pronoun": "pron. 代词",
    "preposition": "prep. 介词",
    "conjunction": "conj. 连词",
    "interjection": "int. 感叹词",
    "determiner": "det. 限定词",
    "exclamation": "int. 感叹词",
}


def get_dictionary_info(word):
    """从免费词典 API 获取详细信息，返回 dict：
    {phonetic, pos, definition, example, synonyms:[...]}，失败字段为 None/[]。"""
    import requests

    info = {"phonetic": None, "pos": None, "definition": None,
            "example": None, "synonyms": []}
    try:
        resp = requests.get(DICT_API.format(word=urllib.parse.quote(word)), timeout=12)
        if resp.status_code != 200:
            return info
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        _dbg("dict api failed:", word, exc)
        return info

    if not isinstance(data, list):
        return info

    synonyms = []
    for entry in data:
        # 音标：优先顶层 phonetic，其次 phonetics[].text
        if not info["phonetic"]:
            if (entry.get("phonetic") or "").strip():
                info["phonetic"] = entry["phonetic"].strip()
            else:
                for ph in entry.get("phonetics", []):
                    if (ph.get("text") or "").strip():
                        info["phonetic"] = ph["text"].strip()
                        break

        for meaning in entry.get("meanings", []):
            if not info["pos"]:
                pos = (meaning.get("partOfSpeech") or "").strip().lower()
                if pos:
                    info["pos"] = _POS_ZH.get(pos, pos)
            for syn in meaning.get("synonyms", []):
                if syn and syn not in synonyms:
                    synonyms.append(syn)
            for d in meaning.get("definitions", []):
                if info["definition"] is None and d.get("definition"):
                    info["definition"] = d["definition"].strip()
                if not info["example"] and d.get("example"):
                    info["example"] = d["example"].strip()
                for syn in d.get("synonyms", []):
                    if syn and syn not in synonyms:
                        synonyms.append(syn)

    info["synonyms"] = synonyms[:4]
    return info


def build_word_frequency(paragraphs):
    freq = {}
    for _, text in paragraphs:
        for w in re.findall(r"[A-Za-z][A-Za-z'-]*", text.lower()):
            w = w.strip("'-")
            if w:
                freq[w] = freq.get(w, 0) + 1
    return freq


def select_keywords(text, global_freq, already, max_n):
    candidates, seen = [], set()
    for w in re.findall(r"[A-Za-z][A-Za-z'-]*", text.lower()):
        w = w.strip("'-")
        if len(w) < 5 or w in STOPWORDS or w in already or w in seen:
            continue
        seen.add(w)
        candidates.append(w)
    # 越少见（全篇频率越低）、越长的词，越“值得学”
    candidates.sort(key=lambda w: (global_freq.get(w, 1), -len(w)))
    return candidates[:max_n]


def explain_keyword(word, target=DEFAULT_TARGET_LANG):
    if word in _keyword_cache:
        return _keyword_cache[word]
    zh = translate_text(word, target=target)
    d = get_dictionary_info(word)
    info = {
        "word": word,
        "zh": zh,
        "phonetic": d["phonetic"],
        "pos": d["pos"],
        "definition": d["definition"],
        "example": d["example"],
        "synonyms": d["synonyms"],
    }
    _keyword_cache[word] = info
    return info


# --------------------------------------------------------------------------- #
# 生成 Word 文档
# --------------------------------------------------------------------------- #
def _set_cjk_font(doc, font_name="Microsoft YaHei"):
    from docx.oxml.ns import qn

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), font_name)


def build_document(paragraphs, enriched, video_title, source_url, audio_name, out_path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    doc = Document()
    _set_cjk_font(doc)

    # ---- 顶部信息 ----
    head = doc.add_heading("英语学习笔记 · English Study Notes", level=0)
    head.alignment = WD_ALIGN_PARAGRAPH.CENTER

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = meta.add_run(video_title or "(未知标题)")
    r.italic = True
    r.font.size = Pt(12)

    link = doc.add_paragraph()
    link.alignment = WD_ALIGN_PARAGRAPH.CENTER
    lr = link.add_run(source_url)
    lr.font.size = Pt(9)
    lr.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    if audio_name:
        note = doc.add_paragraph()
        note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        nr = note.add_run(f"🔊 英文朗读音频（男声）：{audio_name}（与本文档同目录）")
        nr.font.size = Pt(9)
        nr.font.color.rgb = RGBColor(0x88, 0x88, 0x88)

    doc.add_paragraph()

    # ---- 逐段 ----
    all_keywords = []
    for idx, (start, en_text) in enumerate(paragraphs, 1):
        data = enriched[idx - 1]

        h = doc.add_heading(level=2)
        h.add_run(f"第 {idx} 段  ·  [{fmt_timestamp(start)}]")

        # 英文原文
        p_en = doc.add_paragraph()
        lab = p_en.add_run("English  ")
        lab.bold = True
        lab.font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)
        run_en = p_en.add_run(en_text)
        run_en.font.size = Pt(12)

        # 中文翻译
        p_zh = doc.add_paragraph()
        labz = p_zh.add_run("中文翻译  ")
        labz.bold = True
        labz.font.color.rgb = RGBColor(0xC0, 0x50, 0x4D)
        p_zh.add_run(data["translation"])

        # 关键词
        if data["keywords"]:
            kh = doc.add_paragraph()
            khr = kh.add_run("关键词 Key Words")
            khr.bold = True
            khr.font.color.rgb = RGBColor(0x4F, 0x81, 0x40)

            for kw in data["keywords"]:
                all_keywords.append(kw)
                item = doc.add_paragraph(style="List Bullet")
                wr = item.add_run(kw["word"])
                wr.bold = True
                # 音标
                if kw.get("phonetic"):
                    ph = item.add_run(f"  {kw['phonetic']}")
                    ph.italic = True
                    ph.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
                # 词性
                if kw.get("pos"):
                    po = item.add_run(f"  ({kw['pos']})")
                    po.font.color.rgb = RGBColor(0x4F, 0x81, 0x40)
                item.add_run(f"  —  {kw['zh']}")

                if kw.get("definition"):
                    d = doc.add_paragraph(style="List Bullet 2")
                    dl = d.add_run("释义(EN): ")
                    dl.italic = True
                    dl.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
                    d.add_run(kw["definition"])

                if kw.get("example"):
                    e = doc.add_paragraph(style="List Bullet 2")
                    el = e.add_run("例句(e.g.): ")
                    el.italic = True
                    el.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
                    exr = e.add_run(kw["example"])
                    exr.italic = True

                if kw.get("synonyms"):
                    s = doc.add_paragraph(style="List Bullet 2")
                    sl = s.add_run("近义词(syn.): ")
                    sl.italic = True
                    sl.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
                    s.add_run(", ".join(kw["synonyms"]))

        doc.add_paragraph()

    # ---- 生词总表 ----
    if all_keywords:
        doc.add_page_break()
        gh = doc.add_heading("生词总表 · Vocabulary List", level=1)
        gh.alignment = WD_ALIGN_PARAGRAPH.CENTER

        table = doc.add_table(rows=1, cols=4)
        table.style = "Light Grid Accent 1"
        hdr = table.rows[0].cells
        for i, name in enumerate(("单词 Word", "音标 IPA", "词性 POS", "中文 Meaning")):
            run = hdr[i].paragraphs[0].add_run(name)
            run.bold = True

        seen = set()
        for kw in all_keywords:
            if kw["word"] in seen:
                continue
            seen.add(kw["word"])
            cells = table.add_row().cells
            cells[0].paragraphs[0].add_run(kw["word"]).bold = True
            cells[1].text = kw.get("phonetic") or ""
            cells[2].text = kw.get("pos") or ""
            cells[3].text = kw.get("zh") or ""

    # ---- 底部：大大的英文标题 ----
    doc.add_paragraph()
    sep = doc.add_paragraph()
    sep.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sep.add_run("— " * 20).font.color.rgb = RGBColor(0xBB, 0xBB, 0xBB)

    label_p = doc.add_paragraph()
    label_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    lp = label_p.add_run("English Title")
    lp.bold = True
    lp.font.size = Pt(16)
    lp.font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = title_p.add_run(video_title or "Original English")
    tr.bold = True
    tr.font.size = Pt(36)

    doc.save(out_path)


# --------------------------------------------------------------------------- #
# 文字转语音（AI 朗读，男声 —— 更有人味）
# --------------------------------------------------------------------------- #
def _split_sentences(text):
    """把段落拆成句子，让每句都有自然的语调与句末停顿。"""
    text = (text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # 过长且无标点的自动字幕，按逗号再切一层，避免一口气读太久
        if len(p) > 240:
            out.extend([c.strip() for c in re.split(r"(?<=,)\s+", p) if c.strip()])
        else:
            out.append(p)
    return out


def _dedupe(seq):
    seen, out = set(), []
    for x in seq:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def generate_tts_edge(paragraphs_text, voice, out_path,
                      rate=DEFAULT_RATE, pitch=DEFAULT_PITCH, progress=None):
    """使用微软 Edge 在线 TTS 合成更自然的男声 mp3。

    更“有人味”的做法：
      * 逐句合成 —— 每句都带独立、自然的语调与句末停顿；
      * 段落之间留出更长停顿（写入一小段静音），像真人换气；
      * 略微放慢语速（rate），朗读更从容；
      * 自动挑选更自然的嗓音，首选不可用时优雅回退。
    返回实际使用的嗓音名称。
    """
    import edge_tts  # type: ignore

    # 组织成 [(sentence, is_paragraph_end), ...]
    units = []
    for para in paragraphs_text:
        sents = _split_sentences(para)
        for i, s in enumerate(sents):
            units.append((s, i == len(sents) - 1))
    if not units:
        raise RuntimeError("没有可朗读的文本")

    total = len(units)
    candidates = _dedupe([voice] + NATURAL_VOICE_FALLBACKS)

    async def _run(use_voice):
        wrote_any = False
        with open(out_path, "wb") as fh:
            for i, (sentence, is_end) in enumerate(units, 1):
                communicate = edge_tts.Communicate(
                    sentence, use_voice, rate=rate, pitch=pitch)
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        fh.write(chunk["data"])
                        wrote_any = True
                # 段末补一段更长的“换气”静音，让节奏更像真人
                if is_end:
                    fh.write(_silence_mp3(0.45))
                else:
                    fh.write(_silence_mp3(0.18))
                if progress:
                    progress(i, total)
        return wrote_any

    last_err = None
    for use_voice in candidates:
        try:
            ok = asyncio.run(_run(use_voice))
            if ok:
                return use_voice
            last_err = RuntimeError("未返回任何音频数据")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            _dbg("voice failed:", use_voice, exc)
    raise RuntimeError(f"Edge TTS 合成失败：{last_err}")


# 一个合法的 MPEG-2 Layer III / 24kHz / 48kbps / 单声道 静音帧（144 字节，约 24ms）。
# 该格式与 edge-tts 默认输出（audio-24khz-48kbitrate-mono-mp3）完全一致，
# 因此可安全拼接进合成出的 mp3，在句/段之间插入自然停顿，无需 ffmpeg。
# 帧头 FF F3 64 C0：MPEG2 + LayerIII + 48kbps + 24kHz + 单声道；其后全 0 即为静音。
_SILENCE_FRAME = b"\xff\xf3\x64\xc0" + b"\x00" * 140
_SILENCE_FRAME_SECONDS = 576 / 24000.0  # ≈ 0.024s / 帧


def _silence_mp3(seconds):
    n = max(1, int(round(seconds / _SILENCE_FRAME_SECONDS)))
    return _SILENCE_FRAME * n


def generate_tts_offline(full_text, out_path):
    """离线备用：pyttsx3（Windows 上通常是 SAPI5），尽量选择男声。"""
    import pyttsx3  # type: ignore

    engine = pyttsx3.init()
    male_hints = ("david", "mark", "george", "james", "male", "guy", "ryan")
    for v in engine.getProperty("voices"):
        blob = f"{getattr(v, 'name', '')} {getattr(v, 'id', '')}".lower()
        if any(h in blob for h in male_hints):
            engine.setProperty("voice", v.id)
            break
    engine.setProperty("rate", 165)
    engine.save_to_file(full_text, out_path)
    engine.runAndWait()


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def sanitize_filename(name, fallback="youtube_video"):
    name = (name or "").strip() or fallback
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return (name[:120].strip() or fallback)


def list_male_voices():
    """返回英文男声列表 [{ShortName, Locale, Gender}, ...]。"""
    import edge_tts  # type: ignore

    async def _run():
        voices = await edge_tts.list_voices()
        rows = [v for v in voices
                if v.get("Gender") == "Male" and v.get("Locale", "").startswith("en")]
        rows.sort(key=lambda v: v.get("ShortName", ""))
        return rows

    return asyncio.run(_run())


# --------------------------------------------------------------------------- #
# 高层主流程（供 CLI 与网站复用）
# --------------------------------------------------------------------------- #
def _noop_progress(stage, current, total, message=""):
    pass


def process_video(url, *, base_dir=None, outdir=None,
                  target_lang=DEFAULT_TARGET_LANG, voice=DEFAULT_VOICE,
                  rate=DEFAULT_RATE, pitch=DEFAULT_PITCH,
                  max_keywords=MAX_KEYWORDS_PER_PARA, max_paragraphs=0,
                  make_audio=True, make_keywords=True, offline_tts=False,
                  progress=None):
    """完整处理一个 YouTube 视频，生成 Word + 音频。

    progress(stage, current, total, message)：
        stage ∈ {resolve, transcript, paragraphs, enrich, audio, document, done}
    返回 dict：video_id/title/source_url/docx_path/audio_path/paragraph_count/keyword_count。
    """
    progress = progress or _noop_progress

    miss = missing_required()
    if miss:
        raise RuntimeError("缺少必要依赖，请先安装：pip install " + " ".join(miss))

    # --- 解析 ---
    progress("resolve", 0, 1, "解析视频链接")
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"无法从链接解析出 video id：{url}")
    source_url = f"https://www.youtube.com/watch?v={video_id}"
    progress("resolve", 1, 1, video_id)

    # --- 抓字幕 + 标题 ---
    progress("transcript", 0, 1, "抓取字幕")
    segments, title = get_transcript_and_title(video_id, LANG_PREF)
    title = title or f"YouTube Video {video_id}"
    progress("transcript", 1, 1, f"{title}（字幕 {len(segments)} 条）")

    # --- 分段 ---
    progress("paragraphs", 0, 1, "合并段落")
    paragraphs = group_paragraphs(segments)
    if not paragraphs:
        raise RuntimeError("字幕内容为空，无法继续。")
    if max_paragraphs and max_paragraphs > 0:
        paragraphs = paragraphs[:max_paragraphs]
    progress("paragraphs", 1, 1, f"共 {len(paragraphs)} 段")

    # --- 翻译 + 关键词 ---
    global_freq = build_word_frequency(paragraphs)
    already_explained = set()
    enriched = []
    total = len(paragraphs)
    for idx, (start, en_text) in enumerate(paragraphs, 1):
        translation = translate_text(en_text, target=target_lang)
        keywords = []
        if make_keywords and len(already_explained) < MAX_TOTAL_KEYWORDS:
            for word in select_keywords(en_text, global_freq, already_explained, max_keywords):
                if len(already_explained) >= MAX_TOTAL_KEYWORDS:
                    break
                info = explain_keyword(word, target=target_lang)
                already_explained.add(word)
                keywords.append(info)
        enriched.append({"translation": translation, "keywords": keywords})
        progress("enrich", idx, total, f"翻译并讲解第 {idx}/{total} 段")

    # --- 输出目录 ---
    safe_title = sanitize_filename(title, fallback=video_id)
    if not outdir:
        base = base_dir or os.path.dirname(os.path.abspath(__file__))
        outdir = os.path.join(base, safe_title)
    os.makedirs(outdir, exist_ok=True)

    docx_path = os.path.join(outdir, f"{safe_title}.docx")
    audio_ext = "wav" if offline_tts else "mp3"
    audio_name = f"{safe_title}.{audio_ext}"
    audio_path = os.path.join(outdir, audio_name)

    # --- 生成音频 ---
    made_audio = False
    used_voice = None
    if make_audio:
        english_paragraphs = [t for _, t in paragraphs]
        progress("audio", 0, 1, "生成 AI 男声朗读")
        try:
            if offline_tts:
                if not has_module("pyttsx3"):
                    raise RuntimeError("未安装 pyttsx3（pip install pyttsx3）")
                generate_tts_offline("\n".join(english_paragraphs), audio_path)
            else:
                if not has_module("edge_tts"):
                    raise RuntimeError("未安装 edge-tts（pip install edge-tts）")

                def _audio_progress(cur, tot):
                    progress("audio", cur, tot, f"合成语音 {cur}/{tot} 句")

                used_voice = generate_tts_edge(
                    english_paragraphs, voice, audio_path,
                    rate=rate, pitch=pitch, progress=_audio_progress)
            made_audio = True
        except Exception as exc:  # noqa: BLE001
            _dbg("audio failed:", exc)
            progress("audio", 1, 1, f"音频生成失败：{exc}")

    # --- 生成 Word ---
    progress("document", 0, 1, "生成 Word 文档")
    build_document(
        paragraphs=paragraphs,
        enriched=enriched,
        video_title=title,
        source_url=source_url,
        audio_name=audio_name if made_audio else None,
        out_path=docx_path,
    )
    progress("document", 1, 1, "Word 文档已生成")

    result = {
        "video_id": video_id,
        "title": title,
        "source_url": source_url,
        "docx_path": docx_path,
        "audio_path": audio_path if made_audio else None,
        "voice": used_voice,
        "paragraph_count": len(paragraphs),
        "keyword_count": len(already_explained),
        "outdir": outdir,
    }
    progress("done", 1, 1, "完成")
    return result
