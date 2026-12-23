#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
models.py
=========

语音识别和离线翻译用到的大文件：在哪里、有没有、怎么下载。

下载可以断点续传；每个文件都核对官方公布的 SHA-256，不完整或被改过的文件不会被使用。
国内连不上 huggingface.co 时自动改走镜像站，因为有校验，换来源不影响安全。
"""

import hashlib
import os
import shutil
import sys
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.environ.get("STUDY_MODELS") or os.path.join(BASE_DIR, "models")
HF_HOSTS = ("https://huggingface.co", "https://hf-mirror.com")

MODELS = {
    "asr": {
        "repo": "Systran/faster-whisper-small.en",
        "revision": "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
        "dir": "whisper-small.en",
        "files": [
            ("config.json", 2657, "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
            ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
            ("model.bin", 483545366, "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
        ],
    },
    "mt": {
        "repo": "tencent/Hy-MT3-1.8B-GGUF",
        "revision": "02969629feae5b30a9c084179517a5de188f8862",
        "dir": "hy-mt3-1.8b",
        "files": [
            ("Hy-MT3-1.8B-Q4_K_M.gguf", 1348432160,
             "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"),
        ],
    },
}

_locks = {name: threading.Lock() for name in MODELS}
_state = {name: {"downloading": False, "percent": 0, "error": ""} for name in MODELS}


class DownloadError(RuntimeError):
    """可以直接展示给用户的下载错误。"""


def _dbg(*args):
    if os.environ.get("STUDY_DEBUG"):
        print("[debug]", *args, file=sys.stderr)


def total_size(name):
    return sum(size for _, size, _ in MODELS[name]["files"])


def folder(name):
    return os.path.join(MODELS_DIR, MODELS[name]["dir"])


def installed(name):
    """文件都在且大小正确。内容在下载完成时已经校验过，这里不重复计算。"""
    return all(os.path.isfile(os.path.join(folder(name), f)) and
               os.path.getsize(os.path.join(folder(name), f)) == size
               for f, size, _ in MODELS[name]["files"])


# --------------------------------------------------------------------------- #
# 下载
# --------------------------------------------------------------------------- #
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(urls, dest, size, sha256, progress=None):
    """把 urls 中任意一个能用的地址下载到 dest；progress(已下载字节数)。"""
    import requests

    progress = progress or (lambda done: None)
    if os.path.isfile(dest) and os.path.getsize(dest) == size:
        return progress(size)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part, last_error = dest + ".part", None

    fails, corrupt = 0, 0
    while fails < 3 * len(urls) and corrupt < 2:
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        if have > size:
            os.remove(part)
            have = 0
        if have < size:
            url = urls[fails % len(urls)]
            try:
                with requests.get(url, stream=True, timeout=(10, 30),
                                  headers={"Range": f"bytes={have}-"} if have else {}) as resp:
                    resp.raise_for_status()
                    resumed = resp.status_code == 206
                    done = have if resumed else 0
                    with open(part, "ab" if resumed else "wb") as fh:
                        for block in resp.iter_content(1 << 18):
                            done += fh.write(block)
                            progress(min(done, size))
            except (requests.RequestException, OSError) as exc:
                if isinstance(exc, OSError) and not isinstance(exc, requests.RequestException):
                    raise DownloadError(f"文件写不进磁盘：{exc}") from exc
                last_error = exc
                _dbg("download failed:", url, exc)
            now = os.path.getsize(part) if os.path.isfile(part) else 0
            if now < size:
                # 有进展就接着传，不算失败；完全没动静才换下一个来源
                fails = 0 if now > have + (1 << 20) else fails + 1
                continue
        if os.path.getsize(part) == size and _sha256(part) == sha256:
            os.replace(part, dest)
            return progress(size)
        os.remove(part)
        corrupt += 1
        last_error = "校验不通过"
    raise DownloadError(f"下载没有完成，请检查网络后重试，会从断开的地方继续。（{str(last_error)[:120]}）")


def ensure(name, progress=None):
    """确保模型可用，缺了就下载；返回所在目录。progress(百分比)。"""
    if installed(name):
        return folder(name)
    progress = progress or (lambda pct: None)
    spec, state, total = MODELS[name], _state[name], total_size(name)

    waiting = not _locks[name].acquire(blocking=False)
    if waiting:                                     # 已有任务在下载同一个模型：等它，并显示它的进度
        while not _locks[name].acquire(timeout=1):
            progress(state["percent"])
    try:
        if installed(name):
            return folder(name)
        state.update(downloading=True, error="")
        os.makedirs(folder(name), exist_ok=True)
        have = sum(os.path.getsize(p) for f, _, _ in spec["files"] for p in
                   (os.path.join(folder(name), f), os.path.join(folder(name), f + ".part")) if os.path.isfile(p))
        if shutil.disk_usage(folder(name)).free < total - have + (200 << 20):
            raise DownloadError(f"磁盘空间不够，需要约 {total / 1e9:.1f} GB。")
        state["percent"] = min(99, int(100 * have / total))
        before = 0
        for f, size, sha in spec["files"]:
            def tick(done, base=before):
                state["percent"] = int(100 * (base + done) / total)
                progress(state["percent"])
            fetch([f"{h}/{spec['repo']}/resolve/{spec['revision']}/{f}" for h in HF_HOSTS],
                  os.path.join(folder(name), f), size, sha, tick)
            before += size
        return folder(name)
    except DownloadError as exc:
        state["error"] = str(exc)
        raise
    finally:
        state["downloading"] = False
        _locks[name].release()


def start_download(name):
    """后台下载，供网页上的按钮使用。"""
    def run():
        try:
            ensure(name)
        except DownloadError:
            pass                                    # 已记在 state["error"]，网页会显示
        except Exception as exc:  # noqa: BLE001
            _state[name]["error"] = f"下载出错：{exc}"

    if not installed(name) and not _state[name]["downloading"]:
        _state[name].update(downloading=True, error="")
        threading.Thread(target=run, daemon=True).start()


def status():
    return {name: {"installed": installed(name), "size": total_size(name), **_state[name]} for name in MODELS}
