#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translator.py
=============

逐句翻译。两个引擎，自动选择：

    local   腾讯 Hy-MT3-1.8B，用 llama.cpp 在本机离线翻译。不限流、有上下文。
            NVIDIA / AMD / Intel 显卡和苹果芯片都能加速，没有可用显卡时用 CPU。
            模型（1.35 GB）在网页上点一下下载，见 models.py。
    google  免费 Google 翻译。整批提交，一个视频只需二三十次请求；
            被限流时立刻停手，不会反复重试。

翻译不出来的句子返回 None，由界面如实标出，不会混进假的“译文”。
"""

import atexit
import os
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import models
from sources import GPU_LOCK

ENGINE_NAMES = {
    "native": "平台自带译文",
    "local": "离线模型 Hy-MT3",
    "google": "Google 翻译",
}
_LANG_ZH = {"zh-cn": "简体中文", "zh-tw": "繁体中文", "ja": "日语", "ko": "韩语", "fr": "法语",
            "de": "德语", "es": "西班牙语", "ru": "俄语", "pt": "葡萄牙语", "it": "意大利语",
            "vi": "越南语", "th": "泰语", "id": "印尼语", "ar": "阿拉伯语"}

GOOGLE_BATCH_CHARS = 3500
GOOGLE_PAUSE_SECONDS = 0.5
GOOGLE_COOLDOWN_SECONDS = 600
_google_blocked_until = 0.0


def _dbg(*args):
    if os.environ.get("STUDY_DEBUG"):
        print("[debug]", *args, file=sys.stderr)


# --------------------------------------------------------------------------- #
# 本地模型：用完即关的 llama-server 子进程
# --------------------------------------------------------------------------- #
ENGINE_DIR = os.environ.get("STUDY_ENGINE") or os.path.join(models.BASE_DIR, "vendor", "llama")
SLOT_TOKENS = 2048                    # 每个并发位置的上下文长度，足够放下三个长句和译文
FAST_ENOUGH = 40                      # 词元/秒。显卡低于这个速度（多半是核显）就和 CPU 比一比
_use_gpu = None                       # None 还没试过；试出结果后记住，直到程序重启


def engine_path():
    exe = os.path.join(ENGINE_DIR, "llama-server" + (".exe" if os.name == "nt" else ""))
    return exe if os.path.isfile(exe) else shutil.which("llama-server")


def local_supported(target_lang="zh-CN"):
    """这台电脑能不能用离线翻译（模型可以还没下载）。"""
    return target_lang.lower() in _LANG_ZH and bool(engine_path())


def local_available(target_lang="zh-CN"):
    return local_supported(target_lang) and models.installed("mt")


class EngineError(RuntimeError):
    pass


_engines = set()
_stopping = False


def stop_engines():
    """程序退出时调用，不留下占内存的子进程。"""
    global _stopping
    _stopping = True
    for engine in list(_engines):
        engine.close()


atexit.register(stop_engines)


class _Engine:
    """一个只监听本机、带随机口令的 llama-server。"""

    def __init__(self, gpu):
        import requests

        if _stopping:
            raise EngineError("程序正在退出")
        self.gpu = gpu
        self.slots = 16 if gpu else 8
        self.speed = 0.0
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        key = secrets.token_hex(16)
        cmd = [engine_path(), "-m", os.path.join(models.folder("mt"), models.MODELS["mt"]["files"][0][0]),
               "--host", "127.0.0.1", "--port", str(port), "--offline",
               "-np", str(self.slots), "-c", str(self.slots * SLOT_TOKENS),
               "--sleep-idle-seconds", "120"]
        cmd += ["-ngl", "all"] if gpu else ["-ngl", "0", "--device", "none"]
        log = os.environ.get("STUDY_LOG_DIR")
        self._log = open(os.path.join(log, "translate-engine.log"), "wb") if log else subprocess.DEVNULL
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=self._log, stderr=subprocess.STDOUT,
            env={**os.environ, "LLAMA_API_KEY": key},          # 不放在命令行里，免得别的程序看到
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _engines.add(self)
        self._url = f"http://127.0.0.1:{port}"
        self._http = requests.Session()
        self._http.trust_env = False                           # 系统代理不该管本机请求
        self._http.headers["Authorization"] = f"Bearer {key}"
        self._http.mount("http://", requests.adapters.HTTPAdapter(pool_maxsize=self.slots))
        try:
            self._wait_ready()
        except BaseException:
            self.close()
            raise

    def _wait_ready(self, seconds=180):
        import requests

        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise EngineError(f"翻译引擎没能启动（代码 {self.proc.returncode}）")
            try:
                if self._http.get(self._url + "/health", timeout=5).status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.3)
        raise EngineError("翻译引擎启动超时")

    def ask(self, prompt, max_tokens):
        import requests

        try:
            resp = self._http.post(self._url + "/v1/chat/completions", timeout=300, json={
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0, "max_tokens": max_tokens})
            resp.raise_for_status()
            data = resp.json()
            self.speed = (data.get("timings") or {}).get("predicted_per_second") or 0.0
            return " ".join((data["choices"][0]["message"]["content"] or "").split())
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            raise EngineError(f"翻译引擎出错：{exc}") from exc

    def close(self):
        _engines.discard(self)
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        if self._log is not subprocess.DEVNULL:
            self._log.close()


def _prompt(sentences, i, lang):
    # 上文帮助消歧（如 “they” 指树叶还是人）。上文若是没标点的半句话，模型容易连它一起翻译，就不给
    before = " ".join(sentences[max(0, i - 2):i])[-300:]
    if before.endswith((".", "!", "?")):
        return (f"【背景信息】\n{before}\n\n请结合背景信息将以下文本翻译为{lang}，"
                f"注意只需要输出翻译后的结果，不要额外解释，也不要翻译背景信息。\n\n"
                f"【待翻译文本】\n{sentences[i]}")
    return f"将以下文本翻译为{lang}，注意只需要输出翻译后的结果，不要额外解释：\n\n{sentences[i]}"


def _checked_engine(gpu):
    """启动并试译一句：驱动有问题时，显卡可能照常运行却输出乱码。"""
    engine = _Engine(gpu)
    try:
        for _ in range(2):                          # 第一遍含预热，第二遍的速度才作数
            text = engine.ask("将以下文本翻译为简体中文，注意只需要输出翻译后的结果，不要额外解释：\n\n"
                              "The weather is nice today, so we went to the park near the river.", 60)
            if "天" not in text:
                raise EngineError(f"试译结果不对：{text[:60]!r}")
        return engine
    except BaseException:
        engine.close()
        raise


def _start_engine(progress, total):
    """显卡能用且够快就用显卡；核显往往还不如 CPU，这时两边各试一次，用快的。"""
    global _use_gpu
    progress(0, total, "加载离线翻译模型" + ("（用 CPU，会慢一些）" if _use_gpu is False else ""))
    if _use_gpu is not None:
        return _checked_engine(_use_gpu)

    speed = 0.0
    try:
        engine = _checked_engine(True)
        speed = engine.speed
        if speed >= FAST_ENOUGH:
            _use_gpu = True
            return engine
        engine.close()
    except (EngineError, OSError) as exc:
        _dbg("gpu engine failed:", exc)
    engine = _checked_engine(False)
    _dbg(f"engine speed: gpu {speed:.0f}, cpu {engine.speed:.0f}")
    _use_gpu = speed > engine.speed
    if _use_gpu:
        engine.close()
        engine = _checked_engine(True)
    return engine


def _translate_local(sentences, target_lang, progress):
    global _use_gpu
    lang, total = _LANG_ZH[target_lang.lower()], len(sentences)
    out = [None] * total
    with GPU_LOCK:
        for attempt in range(2):
            todo = [i for i in range(total) if out[i] is None]
            engine = _start_engine(progress, total)
            broken = None
            try:
                def work(i):
                    # 一句英文的译文不会比它自己长太多；上限防止模型停不下来
                    return i, engine.ask(_prompt(sentences, i, lang), min(500, 40 + len(sentences[i])))

                with ThreadPoolExecutor(engine.slots) as pool:
                    for i, text in pool.map(work, todo):
                        out[i] = text or None
                        progress(total - out.count(None), total, f"翻译 {total - out.count(None)}/{total} 句")
            except EngineError as exc:
                broken = exc
            finally:
                engine.close()
            if not broken:
                break
            _dbg("engine stopped halfway:", broken)
            _use_gpu = False                        # 多半是显存不足或驱动崩溃：剩下的交给 CPU
    return out


# --------------------------------------------------------------------------- #
# Google
# --------------------------------------------------------------------------- #
def _within(seconds, fn, *args):
    """限时执行。deep_translator 自己不设超时，连不上 Google 的网络会一直卡住。"""
    box = queue.Queue()

    def run():
        try:
            box.put((fn(*args), None))
        except BaseException as exc:  # noqa: BLE001
            box.put((None, exc))

    threading.Thread(target=run, daemon=True).start()
    try:
        value, error = box.get(timeout=seconds)
    except queue.Empty:
        raise TimeoutError("没有响应") from None
    if error:
        raise error
    return value


_google = {"works_until": 0.0, "probing": False}


def google_works():
    """现在能不能用 Google 翻译：True / False；还不知道时返回 None，并在后台试一句。"""
    now = time.time()
    if now < _google_blocked_until:
        return False
    if now < _google["works_until"]:
        return True

    def probe():
        global _google_blocked_until
        try:
            ok = bool(_translate_google(["Good morning."], "zh-CN", lambda *a: None)[0])
        except Exception as exc:  # noqa: BLE001
            _dbg("google probe:", exc)
            ok = False
        if ok:
            _google["works_until"] = time.time() + GOOGLE_COOLDOWN_SECONDS
        else:
            _google_blocked_until = max(_google_blocked_until, time.time() + GOOGLE_COOLDOWN_SECONDS)
        _google["probing"] = False

    if not _google["probing"]:
        _google["probing"] = True
        threading.Thread(target=probe, daemon=True).start()
    return None


def retry_google():
    """用户要求马上再试：不管还在不在冷却时间里。"""
    global _google_blocked_until
    _google_blocked_until = 0.0


def _translate_google(sentences, target_lang, progress):
    global _google_blocked_until
    from deep_translator import GoogleTranslator
    from deep_translator.exceptions import TooManyRequests
    from requests.exceptions import ConnectionError as NoConnection, Timeout

    out = [None] * len(sentences)
    if time.time() < _google_blocked_until:
        return out
    client = GoogleTranslator(source="en", target=target_lang)

    batches, cur, chars = [], [], 0
    for i, s in enumerate(sentences):
        if cur and chars + len(s) > GOOGLE_BATCH_CHARS:
            batches.append(cur)
            cur, chars = [], 0
        cur.append(i)
        chars += len(s) + 1
    if cur:
        batches.append(cur)

    done = 0
    while batches:
        ids = batches.pop(0)
        lines = None
        for attempt in range(2):
            try:
                text = _within(25, client.translate, "\n".join(sentences[i] for i in ids))
                lines = [ln.strip() for ln in (text or "").split("\n")]
                break
            except (TooManyRequests, TimeoutError, NoConnection, Timeout) as exc:
                _dbg("google unavailable:", type(exc).__name__)
                _google_blocked_until = time.time() + GOOGLE_COOLDOWN_SECONDS
                return out
            except Exception as exc:  # noqa: BLE001
                _dbg("google retry:", exc)
                time.sleep(1.5 * (attempt + 1))
        if lines and len(lines) == len(ids):
            for i, ln in zip(ids, lines):
                out[i] = ln or None
        elif lines and len(ids) > 1:            # 行数对不上就拆小再试，绝不错位
            mid = len(ids) // 2
            batches[:0] = [ids[:mid], ids[mid:]]
            continue
        done += len(ids)
        progress(done, len(sentences), f"翻译 {done}/{len(sentences)} 句")
        time.sleep(GOOGLE_PAUSE_SECONDS)
    return out


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def translate_sentences(sentences, target_lang="zh-CN", engine="auto", progress=None):
    """返回 (译文列表, 实际用到的引擎集合)；失败的句子为 None。"""
    progress = progress or (lambda cur, total, msg="": None)
    out = [None] * len(sentences)
    if not sentences:
        return out, set()

    order = {"local": ["local"], "google": ["google"]}.get(engine, ["local", "google"])
    used = set()
    for name in order:
        todo = [i for i, t in enumerate(out) if t is None]
        if not todo:
            break
        if name == "local":
            if not local_supported(target_lang):
                continue
            if engine == "local" and not models.installed("mt"):      # 用户点名要用，就替他下载
                models.ensure("mt", lambda pct: progress(0, len(sentences), f"下载离线翻译模型 {pct}%"))
            if not models.installed("mt"):
                continue
        run = _translate_local if name == "local" else _translate_google
        try:
            result = run([sentences[i] for i in todo], target_lang, progress)
        except Exception as exc:  # noqa: BLE001
            _dbg(f"{name} engine failed:", exc)
            continue
        for i, text in zip(todo, result):
            if text:
                out[i] = text
                used.add(name)
    return out, used
