#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对装好的程序做一次完整的真实使用，只用标准库，任何电脑上都能跑。

    python tests/e2e.py <启动程序的命令 ...>
    例：python tests/e2e.py "C:/.../runtime/python.exe" -I -B -X utf8 "C:/.../app/desktop.py"

会真的联网：下载模型、听写一段公有领域的视频、离线翻译、合成朗读、导出 Word。
环境变量 STUDY_DATA 指定数据目录；没有就用临时目录，不碰用户自己的笔记。
"""

import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

COMMAND = sys.argv[1:]
SPEECH = os.environ.get("E2E_SPEECH", "https://archive.org/details/Election_Ads")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)
    if not ok:
        failures.append(name)


def call(path, body=None, method=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data else "GET"),
                                 headers={**({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with opener.open(req, timeout=120) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers


def get(path):
    return json.loads(call(path)[1])


def launch(*args):
    done = subprocess.run([*COMMAND, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    return done.returncode, (done.stdout or "").strip(), (done.stderr or "").strip()


def job(minutes=30, **options):
    status, body, _ = call("/api/jobs", options)
    if status != 200:
        return {"status": "error", "message": body.decode("utf-8", "replace")}, None
    job_id, last, start = json.loads(body)["job_id"], "", time.time()
    while time.time() - start < minutes * 60:
        state = get(f"/api/jobs/{job_id}")
        line = f"{state['stage']} {re.sub(r'[0-9]+', '#', state['message'])}"
        if line != last:
            print(f"     {time.time() - start:5.0f}s {state['stage']} {state['percent']}% {state['message']}", flush=True)
            last = line
        if state["status"] in ("done", "error"):
            return state, job_id
        time.sleep(1)
    return {"status": "error", "message": "超时"}, job_id


def wait_for_exit(base):
    for _ in range(60):
        try:
            opener.open(base + "/api/ping", timeout=2).close()
        except OSError:
            return True
        time.sleep(0.5)
    return False


os.environ.setdefault("STUDY_DATA", tempfile.mkdtemp(prefix="english-study-test-"))
print("data:", os.environ["STUDY_DATA"])

# 常用端口被别的程序占着（对方还允许端口复用）：换个端口照样能用
with socket.socket() as other:
    other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    other.bind(("127.0.0.1", 47613))
    other.listen()
    code, BASE, err = launch("--no-browser")
    check("端口被占用也能启动", code == 0 and not BASE.endswith(":47613"), f"{BASE} {err}")
    launch("--quit")

begin = time.time()
with ThreadPoolExecutor(4) as pool:                 # 用户等不及，连点了四下图标
    results = list(pool.map(lambda _: launch("--no-browser"), range(4)))
code, BASE, err = results[0]
check("连点四次只启动一个", all(r[0] == 0 and r[1] == BASE for r in results), [r[:2] for r in results])
check("启动", code == 0 and BASE.startswith("http://127.0.0.1:"), f"{BASE} {time.time() - begin:.1f}s {err}")
if failures:
    log = os.path.join(os.environ["STUDY_DATA"], "logs", "app.log")
    print(open(log, encoding="utf-8", errors="replace").read() if os.path.isfile(log) else "no log")
    sys.exit(1)

try:
    check("第二次打开不会重复启动", launch("--no-browser")[1] == BASE)
    status, page, _ = call("/")
    check("首页", status == 200 and "生成笔记" in page.decode("utf-8"))
    for name in ("style.css", "common.js", "home.js", "study.js", "favicon.png"):
        check(f"静态文件 {name}", call(f"/static/{name}")[0] == 200)
    check("拒绝外来主机名", call("/", headers={"Host": "evil.example"})[0] == 403)
    check("离线翻译引擎可用", get("/api/models")["mt"]["supported"])
    check("错误链接有提示", call("/api/jobs", {"url": "hello"})[0] == 400)

    # 1. 没有字幕的视频：下载音频 → 听写 → 离线翻译 → 关键词 → Word → 朗读
    state, sid = job(url=SPEECH, engine="local")
    check("听写 + 离线翻译", state["status"] == "done", state["message"])
    if state["status"] == "done":
        study = get(f"/api/study/{sid}")
        sentences = [s for p in study["paragraphs"] for s in p["sentences"]]
        check("由语音识别得到", study["subtitle_kind"] == "asr", f"{len(sentences)} 句")
        check("每句都有中文", all(re.search("[\u4e00-\u9fff]", s["zh"] or "") for s in sentences), study["translated_by"])
        print("     ", sentences[0]["en"], "=>", sentences[0]["zh"])
        check("有彩色标注", bool(study["entries"]) and any(s.get("marks") for s in sentences), f"{len(study['entries'])} 个")
        check("有朗读", bool(study["audio_file"]), f"{study['voice']} {study['notices']}")
        if study["audio_file"]:
            status, data, _ = call(f"/api/study/{sid}/audio", headers={"Range": "bytes=0-999"})
            check("朗读可以拖动播放", status == 206 and len(data) == 1000)
        note = "E2E 总笔记 <b>&"
        status, *_ = call(f"/api/study/{sid}/notes", {"overall": note, "paragraphs": {"0": "E2E 段落笔记"}}, "PUT")
        check("保存笔记", status == 200 and get(f"/api/study/{sid}")["my_notes"]["overall"] == note)
        status, data, _ = call(f"/api/study/{sid}/doc")
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
        check("Word 带颜色和笔记", status == 200 and "E2E 总笔记" in xml and "E2E 段落笔记" in xml and 'w:fill="' in xml)

        # Google 用不了时做出来的笔记没有中文：一键补上，笔记不丢
        path = os.path.join(os.environ["STUDY_DATA"], "outputs", sid, "study.json")
        with open(path, encoding="utf-8") as fh:
            broken = json.load(fh)
        for p in broken["paragraphs"]:
            for s in p["sentences"]:
                s["zh"] = None
        broken["translated_by"] = []
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(broken, fh, ensure_ascii=False)
        call(f"/api/study/{sid}/translate", {"engine": "local"})
        for _ in range(300):
            fill = get(f"/api/study/{sid}/translate")
            if fill["status"] != "running":
                break
            time.sleep(1)
        study = get(f"/api/study/{sid}")
        check("补上缺的译文", fill["status"] == "done" and study["translated_by"] and study["my_notes"]["overall"] == note
              and all(s["zh"] for p in study["paragraphs"] for s in p["sentences"]), fill)
        check("学过的内容", any(r["id"] == sid and r["has_notes"] for r in get("/api/studies")))

    # 2. 自带中英字幕的 TED 演讲
    state, sid = job(url="https://www.ted.com/talks/tim_urban_inside_the_mind_of_a_master_procrastinator",
                     max_paragraphs=2, make_audio=False)
    check("TED", state["status"] == "done", state["message"])

    # 3. YouTube：云端机房常被 YouTube 拒绝，只记录，不算失败（在家用网络上另外测）
    state, sid = job(url="https://www.youtube.com/watch?v=arj7oStGLkU", max_paragraphs=1, make_audio=False)
    print("INFO YouTube 字幕:", state["status"], state["message"][:200])
    state, sid = job(url="https://youtu.be/jNQXAC9IVRw", force_asr=True, make_audio=False)
    print("INFO YouTube 听写:", state["status"], state["message"][:200])
finally:
    check("退出命令", launch("--quit")[0] == 0)
    check("程序已退出", wait_for_exit(BASE))
    listing = subprocess.run(["tasklist"] if os.name == "nt" else ["ps", "-A", "-o", "comm"],
                             capture_output=True, text=True, errors="replace").stdout
    check("没有遗留翻译引擎进程", "llama-server" not in listing)
    log = os.path.join(os.environ["STUDY_DATA"], "logs", "app.log")
    text = open(log, encoding="utf-8", errors="replace").read()
    check("日志里没有异常", "Traceback" not in text)
    print("----- app.log (last 60 lines) -----\n" + "\n".join(text.splitlines()[-60:]))
    log = os.path.join(os.environ["STUDY_DATA"], "logs", "translate-engine.log")
    if os.path.isfile(log):
        print("----- translate-engine.log -----\n" +
              "\n".join(open(log, encoding="utf-8", errors="replace").read().splitlines()[:80]))

print("\n" + (f"{len(failures)} FAILED: {failures}" if failures else "ALL PASSED"))
sys.exit(bool(failures))
