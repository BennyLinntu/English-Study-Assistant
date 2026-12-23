#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core.py
=======

英语学习工具的主流程（命令行与网站共用）：

    sources.py      链接 → 英文字幕（没有字幕就听音频转写）
    textproc.py     字幕 → 段落和句子，对齐平台自带译文
    translator.py   逐句翻译
    lexicon.py      关键词 / 短语 / 句型，按级别分颜色；自动学习笔记
    docx_export.py  生成 Word
    core.py         串起以上步骤，并用 Edge TTS 合成朗读

对外主入口：process_video(url, ...) -> dict
所有联网/重依赖均在函数内部按需导入，import core 本身很轻。
"""

import asyncio
import contextlib
import datetime
import json
import os
import re
import sys
import threading

import lexicon
import sources
import textproc
import translator
from sources import SourceError, has_module  # noqa: F401  （供 app / CLI 使用）

# --------------------------------------------------------------------------- #
# 配置默认值
# --------------------------------------------------------------------------- #
DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"   # 更自然、更有人味的男声
DEFAULT_RATE = "-4%"                               # 略放慢，利于学习且更从容
DEFAULT_PITCH = "+0Hz"
DEFAULT_TARGET_LANG = "zh-CN"
DEFAULT_LEVEL = "cet4"                             # 从这个级别开始标颜色
MAX_KEYWORDS_PER_PARA = lexicon.MAX_KEYWORDS_PER_PARA

# 自动回退的自然男声（当首选嗓音不可用时依次尝试）
NATURAL_VOICE_FALLBACKS = [
    "en-US-AndrewMultilingualNeural",
    "en-US-BrianMultilingualNeural",
    "en-US-GuyNeural",
    "en-US-EricNeural",
    "en-US-ChristopherNeural",
]
TTS_CONCURRENCY = 6

STUDY_FILE = "study.json"


def set_debug(flag):
    if flag:
        os.environ["STUDY_DEBUG"] = "1"
    else:
        os.environ.pop("STUDY_DEBUG", None)


def _dbg(*args):
    if os.environ.get("STUDY_DEBUG"):
        print("[debug]", *args, file=sys.stderr)


# --------------------------------------------------------------------------- #
# 依赖检查
# --------------------------------------------------------------------------- #
REQUIRED = {
    "youtube_transcript_api": "youtube-transcript-api",
    "yt_dlp": "yt-dlp",
    "deep_translator": "deep-translator",
    "docx": "python-docx",
    "requests": "requests",
}


def missing_required():
    return [pip for mod, pip in REQUIRED.items() if not has_module(mod)]


# --------------------------------------------------------------------------- #
# 文字转语音（AI 朗读，男声）
# --------------------------------------------------------------------------- #
# 一个合法的 MPEG-2 Layer III / 24kHz / 48kbps / 单声道 静音帧（144 字节，24ms）。
# 该格式与 edge-tts 默认输出（audio-24khz-48kbitrate-mono-mp3）完全一致，
# 因此可安全拼接进合成出的 mp3，在句/段之间插入自然停顿，无需 ffmpeg。
_SILENCE_FRAME = b"\xff\xf3\x64\xc0" + b"\x00" * 140
_SILENCE_FRAME_SECONDS = 576 / 24000.0
_MP3_BYTES_PER_SECOND = 48000 / 8                  # 恒定码率，可由字节数直接换算时间


def _silence_mp3(seconds):
    return _SILENCE_FRAME * max(1, int(round(seconds / _SILENCE_FRAME_SECONDS)))


def generate_tts_edge(paragraphs, voice, out_path, rate=DEFAULT_RATE, pitch=DEFAULT_PITCH, progress=None):
    """用微软 Edge 在线 TTS 逐段合成 mp3，段间留出换气的停顿。

    整段提交，句与句之间的语调才连贯；请求数也只有逐句合成的几分之一。
    同时把每段在音频里的起止秒数写进 paragraph["audio"]，网页可以点哪段听哪段。
    返回实际使用的嗓音名称。
    """
    import edge_tts  # type: ignore

    units = [(pi, " ".join(s["en"] for s in p["sentences"])) for pi, p in enumerate(paragraphs)]
    units = [(pi, text) for pi, text in units if re.search(r"\w", text)]
    if not units:
        raise RuntimeError("没有可朗读的文本")

    async def synth(text, use_voice, gate, attempts=4):
        async with gate:
            for attempt in range(attempts):
                try:
                    data = bytearray()
                    talk = edge_tts.Communicate(text, use_voice, rate=rate, pitch=pitch, receive_timeout=25)
                    async for chunk in talk.stream():
                        if chunk["type"] == "audio":
                            data += chunk["data"]
                    if data:
                        return bytes(data)
                    raise RuntimeError("未返回任何音频数据")
                except Exception as exc:  # noqa: BLE001
                    if attempt == attempts - 1:
                        raise
                    _dbg("tts retry:", exc)
                    await asyncio.sleep(1.0 * (attempt + 1))

    async def run(use_voice):
        gate = asyncio.Semaphore(TTS_CONCURRENCY)
        # 先单独合成第一段：嗓音不可用或太慢时马上换下一个，不浪费后面的请求
        first = await synth(units[0][1], use_voice, gate, attempts=1)
        tasks = [asyncio.create_task(synth(t, use_voice, gate)) for _, t in units[1:]]
        spans, written = {}, 0
        try:
            with open(out_path, "wb") as fh:
                for i, (pi, _) in enumerate(units):
                    data = first if i == 0 else await tasks[i - 1]
                    start = written
                    written += fh.write(data)
                    spans[pi] = [start, written]
                    written += fh.write(_silence_mp3(0.45))
                    if progress:
                        progress(i + 1, len(units))
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return spans

    last_err = None
    # Multilingual 版常常排队很久；去掉后缀就是同一把嗓子的普通版，听感几乎一样
    for use_voice in dict.fromkeys([voice, voice.replace("Multilingual", "")] + NATURAL_VOICE_FALLBACKS):
        try:
            spans = asyncio.run(run(use_voice))
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            _dbg("voice failed:", use_voice, exc)
            continue
        for pi, (a, b) in spans.items():
            paragraphs[pi]["audio"] = [round(a / _MP3_BYTES_PER_SECOND, 2), round(b / _MP3_BYTES_PER_SECOND, 2)]
        return use_voice
    raise RuntimeError(f"Edge TTS 合成失败：{last_err}")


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
# 工具
# --------------------------------------------------------------------------- #
def sanitize_filename(name, fallback="video"):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:100].strip(" .") or fallback


_study_lock = threading.RLock()
_live = {}                                         # 朗读还在合成的资料；这时补译文要改同一份，否则会被它后来的保存盖掉


@contextlib.contextmanager
def _being_made(study, outdir):
    key = os.path.abspath(outdir)
    _live[key] = study
    try:
        yield
    finally:
        with _study_lock:
            _live.pop(key, None)


def _save_study(study, outdir):
    path = os.path.join(outdir, STUDY_FILE)
    with _study_lock:
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(study, fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(path + ".tmp", path)            # 网页可能正在读，整体替换才不会读到半截


def _refresh_document(study, path):
    from docx_export import build_document

    try:
        build_document(study, path)
    except OSError as exc:                         # 正用 Word 开着；网页上下载的总是现做的，不受影响
        _dbg("docx not refreshed:", exc)


def load_study(folder):
    """读取学习资料；读不到返回 None。"""
    try:
        with open(os.path.join(folder, STUDY_FILE), encoding="utf-8") as fh:
            study = json.load(fh)
    except (OSError, ValueError):
        return None
    # 1.0.0 把“没能翻译”写死在提示里，现在按实际情况显示，还可以补译
    study["notices"] = [n for n in study["notices"] if not re.match(r"有 \d+ 句没能翻译", n)]
    return study


def untranslated(study):
    return sum(1 for p in study["paragraphs"] for s in p["sentences"] if not s.get("zh"))


def fill_translation(folder, engine="auto", progress=None):
    """给已经做好的笔记补上缺的译文；返回还缺几句。你写的笔记在另一个文件里，不受影响。"""
    study = load_study(folder)
    todo = [(i, j, s["en"]) for i, p in enumerate(study["paragraphs"])
            for j, s in enumerate(p["sentences"]) if not s.get("zh")]
    if not todo:
        return 0
    texts, used = translator.translate_sentences([en for _, _, en in todo], study["target_lang"], engine, progress)
    with _study_lock:
        study = _live.get(os.path.abspath(folder)) or load_study(folder)
        for (i, j, _), text in zip(todo, texts):
            if text:
                study["paragraphs"][i]["sentences"][j]["zh"] = text
        study["translated_by"] += [name for key in ("native", "local", "google") if key in used
                                   for name in [translator.ENGINE_NAMES[key]] if name not in study["translated_by"]]
        _save_study(study, folder)
        _refresh_document(study, os.path.join(folder, sanitize_filename(study["title"]) + ".docx"))
        return untranslated(study)


def _translate_entries(entries, target_lang, engine):
    """目标语言不是中文时，词典的中文释义用不上，改为直接翻译单词。"""
    words = [e for e in entries.values() if e["category"] != "pattern"]
    texts, _ = translator.translate_sentences([e["key"] for e in words], target_lang, engine)
    for e, t in zip(words, texts):
        e["zh"] = t or ""


# --------------------------------------------------------------------------- #
# 高层主流程（供 CLI 与网站复用）
# --------------------------------------------------------------------------- #
def process_video(url, *, base_dir=None, outdir=None,
                  target_lang=DEFAULT_TARGET_LANG, voice=DEFAULT_VOICE,
                  rate=DEFAULT_RATE, pitch=DEFAULT_PITCH, level=DEFAULT_LEVEL,
                  max_keywords=MAX_KEYWORDS_PER_PARA, max_paragraphs=0,
                  make_audio=True, make_keywords=True, offline_tts=False,
                  engine="auto", force_asr=False, progress=None):
    """处理一个视频链接，生成 study.json + Word + 朗读音频。

    progress(stage, current, total, message)：
        stage ∈ {source, translate, keywords, document, ready, audio, done}
        ready 表示笔记已经可以阅读，只剩朗读还在合成。
    返回 dict：study（完整学习资料）与各文件路径。
    """
    from docx_export import build_document

    progress = progress or (lambda stage, cur, total, msg="": None)
    miss = missing_required()
    if miss:
        raise SourceError("缺少必要依赖，请先安装：pip install " + " ".join(miss))

    # --- 字幕 ---
    max_words = max_paragraphs * textproc.PARAGRAPH_MAX_WORDS * 2 if max_paragraphs > 0 else 0
    src = sources.load_source(url, target_lang, force_asr=force_asr, max_words=max_words,
                              progress=lambda c, t, m="": progress("source", c, t, m))
    paragraphs = textproc.build_paragraphs(src["segments"])
    if not paragraphs:
        raise SourceError("字幕内容为空，没有可以学习的文字。")
    if max_paragraphs > 0:
        paragraphs = paragraphs[:max_paragraphs]
    notices = list(src["notices"])
    if src["subtitle_kind"] != "asr" and textproc.punctuation_is_sparse(src["segments"]):
        notices.append("这个视频的字幕没有标点，断句只能靠推测。"
                       "想要更准确的句子，可以在高级选项里勾选「用语音识别重新听写」再生成一次。")
    progress("source", 100, 100, f"{src['title']}（{len(paragraphs)} 段）")

    # --- 翻译：平台自带译文优先，缺的再机器翻译 ---
    sentences = [s for p in paragraphs for s in p["sentences"]]
    used = set()
    if src["native"] and textproc.align_native(paragraphs, src["native"]) > 0.6:
        used.add("native")
    else:
        for s in sentences:
            s.pop("zh", None)
    todo = [s for s in sentences if not s.get("zh")]
    if todo:
        texts, engines = translator.translate_sentences(
            [s["en"] for s in todo], target_lang, engine,
            progress=lambda c, t, m="": progress("translate", c, t, m))
        used |= engines
        for s, text in zip(todo, texts):
            s["zh"] = text
    progress("translate", 1, 1, "翻译完成")

    # --- 关键词 / 短语 / 句型 / 笔记 ---
    progress("keywords", 0, 1, "挑选值得学的单词和短语")
    entries, stats = lexicon.analyse(paragraphs, level, max_keywords, find_words=make_keywords)
    if entries:
        if not target_lang.lower().startswith("zh"):
            _translate_entries(entries, target_lang, engine)
        lexicon.add_synonyms(entries, lambda c, t: progress("keywords", c, t, f"查近义词 {c}/{t}"))
    outline = lexicon.build_outline(paragraphs)
    progress("keywords", 1, 1, "关键词整理完成")

    study = {
        "version": 1,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "title": src["title"],
        "platform": src["platform"],
        "platform_name": src["platform_name"],
        "source_url": src["source_url"],
        "embed": src["embed"],
        "duration": round(src["duration"]),
        "subtitle_kind": src["subtitle_kind"],
        "translated_by": [translator.ENGINE_NAMES[k] for k in ("native", "local", "google") if k in used],
        "target_lang": target_lang,
        "level": level,
        "notices": notices,
        "categories": lexicon.CATEGORIES,
        "paragraphs": paragraphs,
        "entries": entries,
        "outline": outline,
        "stats": stats,
        "voice": None,
        "audio_file": None,
    }

    # --- 输出目录 ---
    safe_title = sanitize_filename(src["title"])
    if not outdir:
        outdir = os.path.join(base_dir or os.path.dirname(os.path.abspath(__file__)), "outputs", safe_title)
    os.makedirs(outdir, exist_ok=True)
    docx_path = os.path.join(outdir, f"{safe_title}.docx")
    audio_path = os.path.join(outdir, f"{safe_title}.{'wav' if offline_tts else 'mp3'}")

    with _being_made(study, outdir):
        # --- 先保存文字部分：朗读要等在线服务，长视频可能好几分钟 ---
        progress("document", 0, 1, "生成 Word 文档")
        with _study_lock:
            build_document(study, docx_path)
            _save_study(study, outdir)
        progress("ready", 1, 1, "笔记可以看了")

        # --- 朗读 ---
        made_audio = False
        if make_audio:
            progress("audio", 0, 1, "合成朗读")
            try:
                if offline_tts:
                    if not has_module("pyttsx3"):
                        raise RuntimeError("未安装 pyttsx3（pip install pyttsx3）")
                    generate_tts_offline("\n".join(s["en"] for s in sentences), audio_path)
                else:
                    if not has_module("edge_tts"):
                        raise RuntimeError("未安装 edge-tts（pip install edge-tts）")
                    study["voice"] = generate_tts_edge(
                        paragraphs, voice, audio_path, rate=rate, pitch=pitch,
                        progress=lambda c, t: progress("audio", c, t, f"合成朗读 {c}/{t} 段"))
                    if study["voice"] != voice:
                        notices.append(f"所选嗓音这次没有及时响应，朗读改用了 {study['voice']}。")
                made_audio = True
            except Exception as exc:  # noqa: BLE001
                _dbg("audio failed:", exc)
                if os.path.exists(audio_path):
                    os.remove(audio_path)              # 不留下只有一半的音频
                notices.append(f"朗读音频没有生成成功：{exc}")
                progress("audio", 1, 1, f"朗读音频生成失败：{exc}")
            study["audio_file"] = os.path.basename(audio_path) if made_audio else None
            with _study_lock:
                _save_study(study, outdir)
                _refresh_document(study, docx_path)    # 补上音频信息
    progress("done", 1, 1, "完成")

    return {
        "study": study,
        "outdir": outdir,
        "docx_path": docx_path,
        "audio_path": audio_path if made_audio else None,
        "paragraph_count": len(paragraphs),
        "keyword_count": len(entries),
    }
