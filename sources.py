#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources.py
==========

把一个链接变成「英文字幕 + 可能存在的中文字幕」。

支持：
    * YouTube       人工/自动英文字幕，人工中文字幕
    * Bilibili      CC/AI 字幕（多数需要登录 cookies），没有就听音频
    * TED           官方英文文稿 + 志愿者中文译文
    * 其他视频网站   yt-dlp 能识别的都可以（Vimeo、Dailymotion、X ...）

任何平台拿不到英文字幕时，都会下载音频并用 faster-whisper 在本机听写。

对外主入口：load_source(url, ...) -> dict
"""

import html
import http.cookiejar
import importlib.util
import json
import os
import re
import sys
import tempfile
import threading
import urllib.parse

import models
import updater

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 可选：浏览器导出的 cookies.txt（Netscape 格式），用于读取登录后才有的 B站字幕
COOKIES_FILE = os.environ.get("STUDY_COOKIES") or os.path.join(BASE_DIR, "cookies.txt")

ASR_MODEL = os.environ.get("STUDY_ASR_MODEL", "")          # 留空用 models.py 里的 small.en；也可以填自己的模型目录

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TIMEOUT = 20

EN_CODES = ("en", "en-US", "en-GB", "en-CA", "en-AU", "en-IN", "en-orig", "ai-en")
ZH_CODES = {
    "zh-cn": ("zh-CN", "zh-Hans", "zh-SG", "zh", "ai-zh"),
    "zh-tw": ("zh-TW", "zh-Hant", "zh-HK"),
}

PLATFORM_NAMES = {
    "youtube": "YouTube",
    "bilibili": "哔哩哔哩",
    "ted": "TED",
    "web": "网页视频",
}


class SourceError(RuntimeError):
    """可以直接展示给用户的错误。"""


def _dbg(*args):
    if os.environ.get("STUDY_DEBUG"):
        print("[debug]", *args, file=sys.stderr)


def has_module(name):
    return importlib.util.find_spec(name) is not None


# --------------------------------------------------------------------------- #
# 解析链接
# --------------------------------------------------------------------------- #
def parse_url(text):
    """识别用户粘贴的内容，返回 {platform, id, url, part} 或 None。

    允许整段分享文字（如「【标题】 https://b23.tv/xxx」）以及单独的视频 ID。
    """
    text = (text or "").strip()
    if not text:
        return None
    if re.fullmatch(r"BV[0-9A-Za-z]{10}", text) or re.fullmatch(r"av\d+", text, re.I):
        return {"platform": "bilibili", "id": text, "part": 1,
                "url": f"https://www.bilibili.com/video/{text}"}
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", text):
        return {"platform": "youtube", "id": text, "part": 1,
                "url": f"https://www.youtube.com/watch?v={text}"}

    m = re.search(r"https?://[^\s<>\"'，。！？、】）]+", text)
    if m:
        url = m.group(0)
    elif re.match(r"[\w-]+(\.[\w-]+)+/", text):
        url = "https://" + text.split()[0]
    else:
        return None

    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    query = urllib.parse.parse_qs(parsed.query)

    def on(domain):
        return host == domain or host.endswith("." + domain)

    if on("youtu.be") or on("youtube.com") or on("youtube-nocookie.com"):
        vid = None
        if on("youtu.be"):
            vid = parsed.path.lstrip("/").split("/")[0]
        elif query.get("v"):
            vid = query["v"][0]
        else:
            hit = re.search(r"/(?:embed|shorts|v|live)/([0-9A-Za-z_-]{11})", parsed.path)
            vid = hit.group(1) if hit else None
        if not vid or not re.fullmatch(r"[0-9A-Za-z_-]{11}", vid):
            return None
        return {"platform": "youtube", "id": vid, "part": 1,
                "url": f"https://www.youtube.com/watch?v={vid}"}

    if on("b23.tv"):
        return {"platform": "bilibili", "id": None, "part": 1, "url": url}
    if on("bilibili.com"):
        hit = re.search(r"(BV[0-9A-Za-z]{10}|av\d+)", parsed.path + "?" + parsed.query, re.I)
        if hit:
            part = query.get("p", ["1"])[0]
            part = int(part) if part.isdigit() and int(part) > 0 else 1
            return {"platform": "bilibili", "id": hit.group(1), "part": part,
                    "url": f"https://www.bilibili.com/video/{hit.group(1)}"
                           + (f"?p={part}" if part > 1 else "")}
        return {"platform": "web", "id": None, "part": 1, "url": url}   # 番剧、课程等交给 yt-dlp

    if on("ted.com"):
        hit = re.search(r"/talks/([a-z0-9_]+)", parsed.path)
        if hit:
            return {"platform": "ted", "id": hit.group(1), "part": 1,
                    "url": f"https://www.ted.com/talks/{hit.group(1)}"}

    if not host or "." not in host:
        return None
    return {"platform": "web", "id": None, "part": 1, "url": url}


# --------------------------------------------------------------------------- #
# 网络小工具
# --------------------------------------------------------------------------- #
def _session(referer=None):
    import requests

    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    if referer:
        s.headers["Referer"] = referer
    if os.path.isfile(COOKIES_FILE):
        jar = http.cookiejar.MozillaCookieJar(COOKIES_FILE)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
            s.cookies.update(jar)
        except (OSError, http.cookiejar.LoadError) as exc:
            _dbg("cookies.txt 读取失败:", exc)
    return s


def _ydl(**extra):
    import yt_dlp

    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "noplaylist": True, "playlist_items": "1",
        "socket_timeout": TIMEOUT, "retries": 5,
        # YouTube 需要 JS 运行时。桌面版自带 deno；从源码运行时用系统里的 deno 或 Node
        "js_runtimes": {"deno": {"path": os.environ.get("STUDY_DENO") or None}, "node": {}},
        **extra,
    }
    if os.path.isfile(COOKIES_FILE):
        opts["cookiefile"] = COOKIES_FILE
    return yt_dlp.YoutubeDL(opts)


def _pick(tracks, codes):
    """按 codes 的优先级，从 {语言代码: 轨道} 中挑一个。"""
    lowered = {k.lower(): v for k, v in tracks.items()}
    for code in codes:
        if code.lower() in lowered:
            return lowered[code.lower()]
    return None


def _native_codes(target_lang):
    return ZH_CODES.get(target_lang.lower(), (target_lang,))


# --------------------------------------------------------------------------- #
# 字幕文件解析
# --------------------------------------------------------------------------- #
def _parse_json3(text):
    segs = []
    for ev in json.loads(text).get("events", []):
        line = "".join(s.get("utf8", "") for s in ev.get("segs") or []).strip()
        if line:
            segs.append({"text": line, "start": ev.get("tStartMs", 0) / 1000,
                         "duration": ev.get("dDurationMs", 0) / 1000})
    return segs


def _clock(value):
    parts = value.replace(",", ".").split(":")
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + float(p)
    return seconds


def parse_vtt_or_srt(text):
    """解析 WebVTT / SRT，去掉样式标签和滚动字幕的重复行。"""
    stamp = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})")
    segs, last_line = [], None
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        m = stamp.search(block)
        if not m:
            continue
        body = block[m.end():].split("\n")[1:]
        lines = []
        for ln in body:
            ln = html.unescape(re.sub(r"<[^>]+>", "", ln)).strip()
            if ln and ln != last_line:
                lines.append(ln)
                last_line = ln
        if lines:
            start, end = _clock(m.group(1)), _clock(m.group(2))
            segs.append({"text": " ".join(lines), "start": start, "duration": max(0.0, end - start)})
    return segs


def _download_track(ydl, formats):
    """formats 是 yt-dlp 的 [{ext, url|data}, ...]。"""
    by_ext = {f.get("ext"): f for f in formats or []}
    for ext in ("json3", "vtt", "srt"):
        f = by_ext.get(ext)
        if not f:
            continue
        text = f.get("data")
        if not text:
            text = ydl.urlopen(f["url"]).read().decode("utf-8", "replace")
        segs = _parse_json3(text) if ext == "json3" else parse_vtt_or_srt(text)
        if segs:
            return segs
    return []


# --------------------------------------------------------------------------- #
# 各平台
# --------------------------------------------------------------------------- #
def _new_source(ref, title="", duration=0):
    return {
        "platform": ref["platform"],
        "platform_name": PLATFORM_NAMES[ref["platform"]],
        "id": ref["id"],
        "source_url": ref["url"],
        "title": title,
        "duration": duration or 0,
        "segments": [],
        "native": [],            # 平台自带的目标语言字幕
        "subtitle_kind": None,   # manual | auto | asr
        "embed": None,           # {kind, ...} 供网页播放器使用
        "notices": [],
    }


def _load_with_ytdlp(ref, src, target_lang):
    """通用方案：让 yt-dlp 列出字幕并下载。就地补全 src。"""
    if not has_module("yt_dlp"):
        return
    with _ydl(skip_download=True) as ydl:
        info = ydl.extract_info(ref["url"], download=False)
        if info.get("entries"):
            info = next((e for e in info["entries"] if e), info)
        src["title"] = src["title"] or (info.get("title") or "").strip()
        src["duration"] = src["duration"] or info.get("duration") or 0
        manual = info.get("subtitles") or {}
        auto = info.get("automatic_captions") or {}
        for kind, tracks in (("manual", manual), ("auto", auto)):
            if src["segments"]:
                break
            chosen = _pick(tracks, EN_CODES)
            if chosen:
                src["segments"] = _download_track(ydl, chosen)
                src["subtitle_kind"] = kind
        if not src["native"]:
            chosen = _pick(manual, _native_codes(target_lang))
            if chosen:
                src["native"] = _download_track(ydl, chosen)


def _load_youtube(ref, target_lang):
    src = _new_source(ref)
    src["embed"] = {"kind": "youtube", "id": ref["id"]}
    try:
        resp = _session().get("https://www.youtube.com/oembed", timeout=TIMEOUT,
                              params={"url": ref["url"], "format": "json"})
        if resp.ok:
            src["title"] = (resp.json().get("title") or "").strip()
    except Exception as exc:  # noqa: BLE001
        _dbg("oembed failed:", exc)

    def raw(track):
        return [{"text": s.text, "start": s.start, "duration": s.duration} for s in track.fetch()]

    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        tracks = list(YouTubeTranscriptApi().list(ref["id"]))
        manual = {t.language_code: t for t in tracks if not t.is_generated}
        auto = {t.language_code: t for t in tracks if t.is_generated}
        chosen = _pick(manual, EN_CODES)
        kind = "manual"
        if not chosen:
            chosen, kind = _pick(auto, EN_CODES), "auto"
        if chosen:
            src["segments"], src["subtitle_kind"] = raw(chosen), kind
            native = _pick(manual, _native_codes(target_lang))
            if native:
                try:
                    src["native"] = raw(native)
                except Exception as exc:  # noqa: BLE001
                    _dbg("native subtitle failed:", exc)
    except Exception as exc:  # noqa: BLE001
        _dbg("youtube-transcript-api failed:", exc)

    if not src["segments"]:
        try:
            _load_with_ytdlp(ref, src, target_lang)
        except Exception as exc:  # noqa: BLE001
            _dbg("yt-dlp failed:", exc)
            if "not a bot" in str(exc):
                raise SourceError("YouTube 暂时拒绝了你现在的网络，常见于 VPN、公司或学校网络。"
                                  "请换一个网络或 VPN 线路，或过一会儿再试。") from exc
            if re.search("private video|video (is )?unavailable|been removed|members-only|confirm your age|not available in your country",
                         str(exc), re.I):
                raise SourceError("YouTube 打不开这个视频：可能是私享、已删除、仅会员可看，或有年龄、地区限制。") from exc
    return src


def _bili_api(session, path, **params):
    resp = session.get(f"https://api.bilibili.com{path}", params=params, timeout=TIMEOUT)
    if resp.status_code == 412:
        raise SourceError("B站暂时限制了访问（短时间内请求太多）。请过几分钟再试。")
    return resp.json()


def _load_bilibili(ref, target_lang):
    s = _session("https://www.bilibili.com/")
    try:
        s.get("https://www.bilibili.com/", timeout=TIMEOUT)     # 和浏览器一样先建立会话，否则接口会返回 412
    except Exception as exc:  # noqa: BLE001
        raise SourceError("连接 B站失败，请检查网络后重试。") from exc
    if not ref["id"]:                      # b23.tv 短链接：先看它跳到哪里
        try:
            landed = s.get(ref["url"], timeout=TIMEOUT).url
        except Exception as exc:  # noqa: BLE001
            raise SourceError("这个 B站短链接打不开，请检查链接或直接粘贴完整的视频地址。") from exc
        ref = parse_url(landed)
        if not ref or ref["platform"] != "bilibili" or not ref["id"]:
            raise SourceError("这个 B站短链接指向的不是视频。")

    vid = ref["id"]
    params = {"aid": vid[2:]} if vid.lower().startswith("av") else {"bvid": vid}
    try:
        info = _bili_api(s, "/x/web-interface/view", **params)
    except SourceError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SourceError("连接 B站失败，请检查网络后重试。") from exc
    if info.get("code") != 0:
        raise SourceError(f"B站打不开这个视频，可能已删除、需要登录或链接有误。（B站提示：{info.get('message') or info.get('code')}）")
    info = info["data"]

    pages = info.get("pages") or []
    if not 1 <= ref["part"] <= max(1, len(pages)):
        raise SourceError(f"这个 B站视频只有 {len(pages)} 个分P，没有第 {ref['part']} P。")
    page = pages[ref["part"] - 1] if pages else {"cid": info["cid"], "duration": info.get("duration")}
    title = info.get("title", "").strip()
    if len(pages) > 1:
        title = f"{title} P{ref['part']} {page.get('part', '')}".strip()

    src = _new_source(ref, title, page.get("duration"))
    src["embed"] = {"kind": "bilibili", "id": info["bvid"], "part": ref["part"]}

    try:
        player = _bili_api(s, "/x/player/wbi/v2", aid=info["aid"], cid=page["cid"]).get("data") or {}
        listed = {t["lan"]: t for t in (player.get("subtitle") or {}).get("subtitles") or []
                  if t.get("subtitle_url")}

        def raw(track):
            url = urllib.parse.urljoin("https://www.bilibili.com/", track["subtitle_url"])
            body = s.get(url, timeout=TIMEOUT).json().get("body") or []
            return [{"text": c["content"], "start": c["from"], "duration": c["to"] - c["from"]}
                    for c in body]

        chosen = _pick(listed, EN_CODES)
        if chosen:
            src["segments"] = raw(chosen)
            src["subtitle_kind"] = "auto" if chosen["lan"].startswith("ai-") else "manual"
        native = _pick(listed, _native_codes(target_lang))
        if native:
            src["native"] = raw(native)
        if not src["segments"] and player.get("need_login_subtitle"):
            src["notices"].append("这个 B站视频的字幕要登录才能看，本次改用语音识别。")
    except Exception as exc:  # noqa: BLE001
        _dbg("bilibili subtitle failed:", exc)
    return src


def _load_ted(ref, target_lang):
    s = _session()

    def page(lang):
        resp = s.get(f"{ref['url']}/transcript", params={"language": lang}, timeout=TIMEOUT)
        resp.raise_for_status()
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.S)
        return json.loads(m.group(1))["props"]["pageProps"] if m else {}

    def cues(props, lang):
        tr = (props.get("transcriptData") or {}).get("translation") or {}
        if (tr.get("language") or {}).get("internalLanguageCode") != lang:
            return []
        flat = [c for p in tr.get("paragraphs") or [] for c in p.get("cues") or []]
        out = []
        for i, c in enumerate(flat):
            nxt = flat[i + 1]["time"] if i + 1 < len(flat) else c["time"] + 3000
            out.append({"text": c["text"], "start": c["time"] / 1000,
                        "duration": max(0, nxt - c["time"]) / 1000})
        return out

    src = _new_source(ref)
    src["embed"] = {"kind": "ted", "id": ref["id"]}
    try:
        props = page("en")
        video = props.get("videoData") or {}
        src["title"] = (video.get("title") or "").strip()
        src["duration"] = video.get("duration") or 0
        src["segments"], src["subtitle_kind"] = cues(props, "en"), "manual"
        if target_lang.lower() in ZH_CODES:
            src["native"] = cues(page(target_lang.lower()), target_lang.lower())
    except Exception as exc:  # noqa: BLE001
        _dbg("ted failed:", exc)
    return src


def _load_web(ref, target_lang):
    if not has_module("yt_dlp"):
        raise SourceError("读取这个网站需要 yt-dlp，请先运行：pip install yt-dlp")
    src = _new_source(ref)
    host = (urllib.parse.urlparse(ref["url"]).hostname or "").removeprefix("www.")
    src["platform_name"] = host or src["platform_name"]
    try:
        _load_with_ytdlp(ref, src, target_lang)
    except Exception as exc:  # noqa: BLE001
        _dbg("yt-dlp failed:", exc)
        raise SourceError(f"没能在 {host} 的这个页面里找到可用的视频。"
                          f"请确认链接是单个视频的播放页，且不需要登录或付费。链接没问题的话，{updater.advice()}。") from exc
    return src


# --------------------------------------------------------------------------- #
# 语音识别（没有字幕时的后备方案）
# --------------------------------------------------------------------------- #
# 模型和显存都是独占资源，多个任务排队使用
GPU_LOCK = threading.Lock()


def _download_audio(url, folder, progress):
    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                pct = int(100 * d.get("downloaded_bytes", 0) / total)
                progress(pct * 0.2, 100, f"下载音频 {pct}%")

    # 听写用不到高音质；分块请求可以避开部分 CDN 对整文件下载的限制
    with _ydl(format="bestaudio[abr<=100]/bestaudio/best", http_chunk_size=4 << 20,
              outtmpl=os.path.join(folder, "audio.%(ext)s"), progress_hooks=[hook]) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("entries"):
            info = info["entries"][0]
        return ydl.prepare_filename(info), info


def _cuda_ready():
    """听写要用显卡，除了 NVIDIA 驱动还需要 CUDA 运行库。

    只装了驱动的电脑很常见，这时直接加载会在听写途中失败，个别版本甚至整个程序退出，所以先确认。
    """
    import ctypes

    names = {"win32": ("cublas64_12.dll",), "linux": ("libcublas.so.12",)}.get(sys.platform, ())
    try:
        for name in names:
            ctypes.CDLL(name, winmode=0) if sys.platform == "win32" else ctypes.CDLL(name)
        import ctranslate2
        return bool(names) and ctranslate2.get_cuda_device_count() > 0
    except Exception as exc:  # noqa: BLE001
        _dbg("cuda not ready:", exc)
        return False


def _cpu_model(path):
    from faster_whisper import WhisperModel

    return WhisperModel(path, device="cpu", compute_type="int8",
                        cpu_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))


def _whisper_model(path):
    from faster_whisper import WhisperModel

    if _cuda_ready():
        try:
            return WhisperModel(path, device="cuda", compute_type="float16"), "cuda"
        except Exception as exc:  # noqa: BLE001
            _dbg("whisper cuda unavailable:", exc)
    return _cpu_model(path), "cpu"


def _transcribe(url, progress, max_words=0):
    """下载音频并听写，返回 (segments, info)。"""
    for mod, pip in (("yt_dlp", "yt-dlp"), ("faster_whisper", "faster-whisper")):
        if not has_module(mod):
            raise SourceError(f"语音识别还没安装相应组件，请先运行：pip install {pip}")
    try:
        model_path = ASR_MODEL or models.ensure(
            "asr", lambda pct: progress(0, 100, f"首次听写要下载语音识别模型（约 490 MB，只需一次）{pct}%"))
    except models.DownloadError as exc:
        raise SourceError(f"语音识别模型没有下载成功。{exc}") from exc
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            path, info = _download_audio(url, tmp, progress)
        except Exception as exc:  # noqa: BLE001
            detail = re.sub(r"\x1b\[[\d;]*m", "", str(exc).splitlines()[0]).removeprefix("ERROR: ")[:160]
            hint = f"网站拒绝了下载，{updater.advice()}。" if "403" in detail else "请稍后重试。"
            raise SourceError(f"没能下载这个视频的音频，无法听写。{hint}（{detail}）") from exc

        with GPU_LOCK:
            progress(20, 100, "加载语音识别模型")
            model, device = _whisper_model(model_path)

            def run(m):
                stream, meta = m.transcribe(path, language="en", vad_filter=True, beam_size=5)
                total = meta.duration or info.get("duration") or 0
                segs, words, logprobs = [], 0, []
                for s in stream:
                    segs.append({"text": s.text.strip(), "start": s.start, "duration": s.end - s.start})
                    logprobs.append(s.avg_logprob)
                    words += len(s.text.split())
                    if total:
                        progress(20 + 80 * min(1, s.end / total), 100,
                                 f"听写 {int(s.end // 60)}/{int(total // 60) or 1} 分钟")
                    if max_words and words >= max_words:
                        break
                return segs, logprobs

            try:
                segs, logprobs = run(model)
            except RuntimeError as exc:
                if device != "cuda":
                    raise
                _dbg("whisper cuda failed, retry on cpu:", exc)   # 例如缺少 cuDNN
                model = None
                segs, logprobs = run(_cpu_model(model_path))
            finally:
                model = None

    if not segs:
        raise SourceError("没有在这个视频里听到人声。")
    return segs, info, sum(logprobs) / len(logprobs)


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
_LOADERS = {
    "youtube": _load_youtube,
    "bilibili": _load_bilibili,
    "ted": _load_ted,
    "web": _load_web,
}

# 平均对数概率低于它，说明模型在「硬听」：多半不是英语，或噪音太大
ASR_MIN_LOGPROB = -0.75


def _finish(src):
    if not src["duration"]:
        last = src["segments"][-1]
        src["duration"] = last["start"] + last["duration"]
    src["title"] = src["title"] or f"{src['platform_name']} 视频"
    return src


def load_source(url, target_lang="zh-CN", force_asr=False, max_words=0, progress=None):
    """读取链接，返回 _new_source() 描述的 dict，segments 保证非空。"""
    progress = progress or (lambda cur, total, msg="": None)
    ref = parse_url(url)
    if not ref:
        raise SourceError("没认出这个链接。请粘贴视频播放页的完整地址，"
                          "例如 YouTube、B站或 TED 的链接。")

    progress(0, 100, f"读取 {PLATFORM_NAMES[ref['platform']]} 视频信息")
    src = _LOADERS[ref["platform"]](ref, target_lang)

    if force_asr or not src["segments"]:
        why = "" if force_asr else "没有英文字幕，"
        progress(0, 100, f"{why}改用语音识别")
        try:
            segs, info, confidence = _transcribe(src["source_url"], progress, max_words)
        except SourceError as exc:
            if not src["segments"]:
                raise SourceError(f"这个视频没有英文字幕，只能听写，但没有成功：{exc}") from exc
            src["notices"].append(f"没能重新听写，仍然使用网站自带的字幕。{exc}")
            return _finish(src)
        src["segments"], src["subtitle_kind"] = segs, "asr"
        src["title"] = src["title"] or (info.get("title") or "").strip()
        src["duration"] = src["duration"] or info.get("duration") or 0
        src["notices"].append("英文由语音识别听写，人名和生僻词可能有误。")
        if confidence < ASR_MIN_LOGPROB:
            src["notices"].append("识别把握很低：这个视频可能不是英语，或背景声太大，请谨慎参考。")

    return _finish(src)
