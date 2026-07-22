#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py
======

英语学习工具的网页版：
    * 打开网页，粘贴 YouTube 链接，点击生成；
    * 后台抓字幕 → 翻译 → 关键词讲解 → 生成 Word + 自然男声朗读；
    * 完成后直接下载 2 个文件（.docx 与 .mp3）；
    * 页面右上角可一键中英文切换。

运行：
    python app.py
然后浏览器打开：http://127.0.0.1:5000

核心处理逻辑在 core.py，与命令行版共用。
"""

import os
import threading
import traceback
import uuid

from flask import (Flask, jsonify, render_template, request,
                   send_from_directory, abort)

import core

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_ROOT = os.path.join(BASE_DIR, "outputs")
os.makedirs(OUTPUT_ROOT, exist_ok=True)

app = Flask(__name__)

# --------------------------------------------------------------------------- #
# 任务（后台线程 + 进度）
# --------------------------------------------------------------------------- #
_JOBS = {}
_JOBS_LOCK = threading.Lock()

# 各阶段在总进度条中占据的百分比区间
STAGE_RANGES = {
    "resolve": (0, 5),
    "transcript": (5, 15),
    "paragraphs": (15, 20),
    "enrich": (20, 70),
    "audio": (70, 95),
    "document": (95, 99),
    "done": (100, 100),
}


def _percent(stage, current, total):
    lo, hi = STAGE_RANGES.get(stage, (0, 0))
    if total <= 0:
        frac = 1.0 if current else 0.0
    else:
        frac = min(1.0, current / total)
    return int(round(lo + (hi - lo) * frac))


def _update_job(job_id, **fields):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job:
            job.update(fields)


def _run_job(job_id, url, options):
    def progress(stage, current, total, message=""):
        _update_job(job_id,
                    stage=stage,
                    percent=_percent(stage, current, total),
                    message=message)

    outdir = os.path.join(OUTPUT_ROOT, job_id)
    try:
        _update_job(job_id, status="running", percent=1, message="开始处理")
        result = core.process_video(
            url,
            outdir=outdir,
            voice=options.get("voice") or core.DEFAULT_VOICE,
            rate=options.get("rate") or core.DEFAULT_RATE,
            pitch=options.get("pitch") or core.DEFAULT_PITCH,
            target_lang=options.get("target_lang") or core.DEFAULT_TARGET_LANG,
            max_paragraphs=int(options.get("max_paragraphs") or 0),
            make_audio=options.get("make_audio", True),
            make_keywords=options.get("make_keywords", True),
            progress=progress,
        )

        files = []
        if result.get("docx_path") and os.path.exists(result["docx_path"]):
            files.append({
                "kind": "doc",
                "name": os.path.basename(result["docx_path"]),
            })
        if result.get("audio_path") and os.path.exists(result["audio_path"]):
            files.append({
                "kind": "audio",
                "name": os.path.basename(result["audio_path"]),
            })

        _update_job(
            job_id,
            status="done",
            percent=100,
            stage="done",
            message="完成",
            result={
                "title": result.get("title"),
                "source_url": result.get("source_url"),
                "paragraph_count": result.get("paragraph_count"),
                "keyword_count": result.get("keyword_count"),
                "voice": result.get("voice"),
                "files": files,
            },
        )
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _update_job(job_id, status="error", message=str(exc),
                    error=str(exc))


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template("index.html", default_voice=core.DEFAULT_VOICE)


@app.route("/api/jobs", methods=["POST"])
def create_job():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "empty_url", "message": "请输入 YouTube 链接"}), 400
    if not core.extract_video_id(url):
        return jsonify({"error": "bad_url",
                        "message": "无法识别的 YouTube 链接或视频 ID"}), 400

    options = {
        "voice": data.get("voice"),
        "rate": data.get("rate"),
        "pitch": data.get("pitch"),
        "target_lang": data.get("target_lang"),
        "max_paragraphs": data.get("max_paragraphs"),
        "make_audio": bool(data.get("make_audio", True)),
        "make_keywords": bool(data.get("make_keywords", True)),
    }

    job_id = uuid.uuid4().hex
    with _JOBS_LOCK:
        _JOBS[job_id] = {
            "id": job_id,
            "status": "queued",
            "stage": "queued",
            "percent": 0,
            "message": "排队中",
            "result": None,
            "error": None,
        }

    thread = threading.Thread(target=_run_job, args=(job_id, url, options),
                              daemon=True)
    thread.start()
    return jsonify({"job_id": job_id})


@app.route("/api/jobs/<job_id>")
def job_status(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return jsonify({"error": "not_found"}), 404
        return jsonify(dict(job))


@app.route("/api/download/<job_id>/<kind>")
def download(job_id, kind):
    if kind not in ("doc", "audio"):
        abort(404)
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job or job.get("status") != "done" or not job.get("result"):
        abort(404)

    filename = None
    for f in job["result"].get("files", []):
        if f["kind"] == kind:
            filename = f["name"]
            break
    if not filename:
        abort(404)

    # 仅从该任务自己的输出目录发送，文件名取自服务端记录，避免路径穿越
    directory = os.path.join(OUTPUT_ROOT, job_id)
    return send_from_directory(directory, filename, as_attachment=True)


if __name__ == "__main__":
    miss = core.missing_required()
    if miss:
        print("缺少必要依赖，请先运行： pip install " + " ".join(miss))
    print("英语学习网页版已启动 → http://127.0.0.1:5000  （按 Ctrl+C 停止）")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
