#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py
======

英语学习工具的网页版：
    * 首页粘贴视频链接（YouTube / B站 / TED / 其他），后台生成；
    * 学习页在线阅读：双语对照、关键词彩色标注、点读、随手记笔记；
    * 随时下载 Word（带上你写的笔记）和朗读 MP3。

运行：
    python app.py
然后浏览器打开：http://127.0.0.1:5000

核心处理逻辑在 core.py，与命令行版共用。
"""

import io
import json
import os
import re
import threading
import traceback
import uuid

from flask import (Flask, abort, jsonify, render_template, request, send_file,
                   send_from_directory)

import core
import lexicon
import models
import sources
import translator
import version
from docx_export import build_document

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_ROOT = os.environ.get("STUDY_OUTPUTS") or os.path.join(BASE_DIR, "outputs")
os.makedirs(OUTPUT_ROOT, exist_ok=True)

NOTES_FILE = "notes.json"
MAX_NOTES_CHARS = 200_000

app = Flask(__name__)
app.json.ensure_ascii = False

# 桌面版（desktop.py）启动时填写；从源码运行 python app.py 时保持为空
_desktop = {"instance": "", "quit": None}
_seen = threading.Event()


def enable_desktop(instance, quit_app):
    _desktop.update(instance=instance, quit=quit_app)


def was_active():
    """上次询问之后有没有人在用：有网页请求、有任务在跑，或正在下载模型。"""
    active = _seen.is_set() or _busy() or any(m["downloading"] for m in models.status().values())
    _seen.clear()
    return active


@app.before_request
def only_local_pages():
    """别的网站不能借你的浏览器操作本机服务：主机名必须是本机，写操作必须是 JSON（跨站发不出来）。"""
    if (request.host.rsplit(":", 1)[0] if ":" in request.host else request.host) not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.is_json:
        return jsonify({"error": "bad_request", "message": "请求格式不对。"}), 415
    if request.path != "/api/ping":
        _seen.set()
    return None


@app.context_processor
def page_info():
    return {"desktop": bool(_desktop["quit"]), "version": version.VERSION, "site": version.SITE}

# --------------------------------------------------------------------------- #
# 任务（后台线程 + 进度）
# --------------------------------------------------------------------------- #
_JOBS = {}
_FILLS = {}                    # 补译文的任务，按资料编号
_JOBS_LOCK = threading.Lock()
_NOTES_LOCK = threading.Lock()

# 各阶段在总进度条中占据的百分比区间
STAGE_RANGES = {
    "source": (1, 55),
    "translate": (55, 85),
    "keywords": (85, 95),
    "document": (95, 99),
    "ready": (100, 100),
    "audio": (0, 99),          # 朗读在后台合成，单独计进度，显示在学习页上
    "done": (100, 100),
}


def _percent(stage, current, total):
    lo, hi = STAGE_RANGES.get(stage, (0, 0))
    frac = min(1.0, current / total) if total > 0 else 0.0
    return int(round(lo + (hi - lo) * frac))


def _update_job(job_id, **fields):
    with _JOBS_LOCK:
        _JOBS[job_id].update(fields)


def _busy():
    with _JOBS_LOCK:
        return any(j["status"] in ("queued", "running") for j in (*_JOBS.values(), *_FILLS.values()))


def _run_job(job_id, url, options):
    def progress(stage, current, total, message=""):
        fields = {"ready": True} if stage == "ready" else {}
        _update_job(job_id, stage=stage, percent=_percent(stage, current, total), message=message, **fields)

    try:
        _update_job(job_id, status="running", percent=1)
        core.process_video(url, outdir=os.path.join(OUTPUT_ROOT, job_id), progress=progress, **options)
        _update_job(job_id, status="done", stage="done", percent=100, message="完成")
    except core.SourceError as exc:
        _update_job(job_id, status="error", message=str(exc))
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _update_job(job_id, status="error", message=f"处理时出错：{exc}")


def _run_fill(study_id, folder, engine):
    def progress(current, total, message=""):
        downloading = models.status()["mt"]["downloading"]
        _update_fill(phase="download" if downloading else "translate",
                     percent=models.status()["mt"]["percent"] if downloading else int(100 * current / max(1, total)))

    def _update_fill(**fields):
        with _JOBS_LOCK:
            _FILLS[study_id].update(fields)

    try:
        left = core.fill_translation(folder, engine, progress)
        if left and engine == "google":
            message = "Google 翻译还是连不上，或仍在限制你的网络。下载离线翻译就不受影响。"
        else:
            message = f"还有 {left} 句没能译出来，可以再试一次。" if left else ""
        _update_fill(status="error" if left else "done", message=message)
    except (core.SourceError, models.DownloadError) as exc:
        _update_fill(status="error", message=str(exc))
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _update_fill(status="error", message=f"处理时出错：{exc}")


# --------------------------------------------------------------------------- #
# 已生成的学习资料
# --------------------------------------------------------------------------- #
def _study_dir(study_id):
    """只接受我们自己生成的 32 位十六进制 ID，杜绝路径穿越。"""
    if not re.fullmatch(r"[0-9a-f]{32}", study_id):
        abort(404)
    folder = os.path.join(OUTPUT_ROOT, study_id)
    if not os.path.isfile(os.path.join(folder, core.STUDY_FILE)):
        abort(404)
    return folder


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _load_notes(folder):
    return _read_json(os.path.join(folder, NOTES_FILE)) or {"overall": "", "paragraphs": {}}


_summary_cache = {}


def _list_studies(limit=60):
    found = []
    for entry in os.scandir(OUTPUT_ROOT):
        path = os.path.join(entry.path, core.STUDY_FILE)
        if re.fullmatch(r"[0-9a-f]{32}", entry.name) and os.path.isfile(path):
            found.append((os.path.getmtime(path), entry.name, path))
    rows = []
    for mtime, study_id, path in sorted(found, reverse=True)[:limit]:
        if _summary_cache.get(study_id, (None,))[0] != mtime:
            s = _read_json(path)
            if not s:
                continue
            _summary_cache[study_id] = (mtime, {
                "id": study_id, "title": s["title"], "created": s["created"],
                "platform_name": s["platform_name"], "duration": s["duration"],
                "entries": len(s["entries"]),
            })
        notes = _load_notes(os.path.dirname(path))
        rows.append({**_summary_cache[study_id][1],
                     "has_notes": bool(notes["overall"].strip() or notes["paragraphs"])})
    return rows


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template("index.html", categories=lexicon.CATEGORIES,
                           levels=[c for c in lexicon.CATEGORIES if c["key"] in lexicon.WORD_LEVELS],
                           default_level=core.DEFAULT_LEVEL)


@app.route("/study/<study_id>")
def study_page(study_id):
    _study_dir(study_id)
    return render_template("study.html", study_id=study_id)


@app.route("/api/jobs", methods=["POST"])
def create_job():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "empty_url", "message": "请先粘贴一个视频链接。"}), 400
    if not sources.parse_url(url):
        return jsonify({"error": "bad_url",
                        "message": "没认出这个链接。请粘贴视频播放页的完整地址，例如 YouTube、B站或 TED 的链接。"}), 400
    try:
        max_paragraphs = max(0, int(data.get("max_paragraphs") or 0))
    except (TypeError, ValueError):
        max_paragraphs = 0
    level = data.get("level")
    engine = data.get("engine")
    options = {
        "voice": str(data.get("voice") or core.DEFAULT_VOICE),
        "level": level if level in lexicon.WORD_LEVELS else core.DEFAULT_LEVEL,
        "engine": engine if engine in ("local", "google") else "auto",
        "max_paragraphs": max_paragraphs,
        "make_audio": bool(data.get("make_audio", True)),
        "make_keywords": bool(data.get("make_keywords", True)),
        "force_asr": bool(data.get("force_asr", False)),
    }

    job_id = uuid.uuid4().hex
    with _JOBS_LOCK:
        _JOBS[job_id] = {"id": job_id, "status": "queued", "stage": "queued", "percent": 0,
                         "message": "", "ready": False}
    threading.Thread(target=_run_job, args=(job_id, url, options), daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/jobs/<job_id>")
def job_status(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        return jsonify(dict(job)) if job else (jsonify({"error": "not_found"}), 404)


@app.route("/api/ping")
def ping():
    if "open" in request.args:                    # 开着的网页每分钟报到一次；desktop.py 的探测不算
        _seen.set()
    return jsonify({"app": "english-study", "version": version.VERSION, "instance": _desktop["instance"]})


@app.route("/api/quit", methods=["POST"])
def quit_app():
    if not _desktop["quit"]:
        abort(404)
    if _busy() and not (request.get_json(silent=True) or {}).get("force"):
        return jsonify({"error": "busy"}), 409
    _desktop["quit"]()
    return jsonify({"ok": True})


@app.route("/api/models")
def model_status():
    info = models.status()
    info["mt"]["supported"] = translator.local_supported()
    if info["mt"]["supported"] and not info["mt"]["installed"]:      # 要不要提醒用户先装离线翻译
        info["google"] = translator.google_works()
    return jsonify(info)


@app.route("/api/models/<name>", methods=["POST"])
def download_model(name):
    if name not in models.MODELS:
        abort(404)
    models.start_download(name)
    return jsonify({"ok": True})


@app.route("/api/studies")
def studies():
    return jsonify(_list_studies())


@app.route("/api/study/<study_id>")
def study_data(study_id):
    folder = _study_dir(study_id)
    study = core.load_study(folder)
    if not study:
        abort(404)
    study["my_notes"] = _load_notes(folder)
    with _JOBS_LOCK:
        study["audio_pending"] = _JOBS.get(study_id, {}).get("status") == "running"
    return jsonify(study)


@app.route("/api/study/<study_id>/translate", methods=["GET", "POST"])
def fill_translation(study_id):
    """给没有译文的句子补上中文。POST 开始，GET 查进度。"""
    folder = _study_dir(study_id)
    if request.method == "POST":
        engine = "google" if (request.get_json(silent=True) or {}).get("engine") == "google" else "local"
        if engine == "local" and not translator.local_supported():
            engine = "google"
        if engine == "google":
            translator.retry_google()
        with _JOBS_LOCK:
            if _FILLS.get(study_id, {}).get("status") != "running":
                _FILLS[study_id] = {"status": "running", "phase": "translate", "percent": 0, "message": ""}
                threading.Thread(target=_run_fill, args=(study_id, folder, engine), daemon=True).start()
    mt = models.status()["mt"]
    with _JOBS_LOCK:
        state = dict(_FILLS.get(study_id) or {"status": "idle"})
    return jsonify({**state, "offline": {"supported": translator.local_supported(),
                                         "installed": mt["installed"], "size": mt["size"]}})


@app.route("/api/study/<study_id>/notes", methods=["PUT"])
def save_notes(study_id):
    folder = _study_dir(study_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("paragraphs", {}), dict):
        return jsonify({"error": "bad_request"}), 400
    notes = {
        "overall": str(data.get("overall") or ""),
        "paragraphs": {k: str(v) for k, v in data.get("paragraphs", {}).items()
                       if re.fullmatch(r"\d{1,5}", k) and str(v).strip()},
    }
    if len(notes["overall"]) + sum(map(len, notes["paragraphs"].values())) > MAX_NOTES_CHARS:
        return jsonify({"error": "too_long", "message": "笔记太长了，没有保存。"}), 413
    path = os.path.join(folder, NOTES_FILE)
    with _NOTES_LOCK:
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(notes, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)          # 先写临时文件再替换，断电也不会丢掉旧笔记
    return jsonify({"ok": True})


@app.route("/api/study/<study_id>/doc")
def download_doc(study_id):
    folder = _study_dir(study_id)
    study = core.load_study(folder) or abort(404)
    buf = io.BytesIO()                            # 每次现生成，才能带上最新的笔记
    build_document(study, buf, _load_notes(folder))
    buf.seek(0)
    return send_file(
        buf, as_attachment=True, download_name=core.sanitize_filename(study["title"]) + ".docx",
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.route("/api/study/<study_id>/audio")
def audio(study_id):
    folder = _study_dir(study_id)
    name = (_read_json(os.path.join(folder, core.STUDY_FILE)) or {}).get("audio_file")
    if not name:
        abort(404)
    return send_from_directory(folder, name, as_attachment="download" in request.args)


if __name__ == "__main__":
    miss = core.missing_required()
    if miss:
        print("缺少必要依赖，请先运行： pip install " + " ".join(miss))
    port = int(os.environ.get("PORT") or 5000)
    asr = "可用" if sources.has_module("faster_whisper") else '未安装，pip install faster-whisper "av<19"'
    print(f"语音识别（无字幕视频）：{asr}")
    print(f"离线翻译：{'可用' if translator.local_available() else '未启用，使用 Google 翻译'}")
    print(f"英语学习网页版已启动 → http://127.0.0.1:{port}  （按 Ctrl+C 停止）")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
