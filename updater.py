#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
updater.py
==========

桌面版自动更新 yt-dlp。

视频网站经常改版，yt-dlp 旧几个月就可能下载不了音频，而普通用户不会用 pip。
桌面版每天最多检查一次 PyPI，有新版就下载到数据目录（不改动安装目录），
核对 PyPI 公布的 SHA-256 并试着导入成功后才启用；新版有问题时继续用自带的版本。
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

CHECK_EVERY = 24 * 3600
_lock = threading.Lock()


def enabled():
    return bool(os.environ.get("STUDY_DESKTOP"))


def _root():
    return os.path.join(os.environ["STUDY_DATA"], "components")


def _dbg(*args):
    print("[updater]", *args, file=sys.stderr)


def _numbers(version):
    return tuple(int(x) for x in re.findall(r"\d+", version))


def _bundled_version():
    from importlib.metadata import version
    return version("yt-dlp")


def _current():
    """已下载且比自带版本新的那一份：(版本, 目录)；没有则为 None。"""
    try:
        with open(os.path.join(_root(), "yt-dlp.json"), encoding="utf-8") as fh:
            version = json.load(fh)["version"]
        path = os.path.join(_root(), f"yt-dlp-{version}")
        if os.path.isdir(os.path.join(path, "yt_dlp")) and _numbers(version) > _numbers(_bundled_version()):
            return version, path
    except (OSError, ValueError, KeyError):
        pass
    return None


def activate():
    """在导入 yt_dlp 之前调用。"""
    cur = _current()
    if cur and cur[1] not in sys.path:
        sys.path.insert(0, cur[1])


def _pypi(package, version=""):
    import requests

    url = f"https://pypi.org/pypi/{package}/{version + '/' if version else ''}json"
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.json()


def _add_wheel(info, dest):
    from models import fetch

    wheel = next(u for u in info["urls"] if u["filename"].endswith("-none-any.whl"))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "package.whl")
        fetch([wheel["url"]], path, wheel["size"], wheel["digests"]["sha256"])
        with zipfile.ZipFile(path) as z:
            z.extractall(dest)


def update():
    """检查并安装新版；返回新版本号，没有更新则返回 None。"""
    with _lock:
        os.makedirs(_root(), exist_ok=True)
        info = _pypi("yt-dlp")
        latest = info["info"]["version"]
        with open(os.path.join(_root(), "checked"), "w") as fh:
            fh.write(latest)
        cur = _current()
        if _numbers(latest) <= _numbers(cur[0] if cur else _bundled_version()):
            return None

        final = os.path.join(_root(), f"yt-dlp-{latest}")
        staging = final + ".new"
        shutil.rmtree(staging, ignore_errors=True)
        os.makedirs(staging)
        try:
            _add_wheel(info, staging)
            for req in info["info"].get("requires_dist") or []:      # 配套的 YouTube 脚本，版本必须对应
                m = re.match(r"yt-dlp-ejs==([\w.]+)", req)
                if m:
                    _add_wheel(_pypi("yt-dlp-ejs", m.group(1)), staging)
                    break
            subprocess.run([sys.executable, "-I", "-B", "-c",
                            "import os, sys; sys.path.insert(0, sys.argv[1]); import yt_dlp; "
                            "assert os.path.samefile(yt_dlp.__path__[0], os.path.join(sys.argv[1], 'yt_dlp')); "
                            "yt_dlp.YoutubeDL({'quiet': True}).close()",
                            staging], check=True, timeout=120, stdin=subprocess.DEVNULL, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            shutil.rmtree(final, ignore_errors=True)
            os.replace(staging, final)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        with open(os.path.join(_root(), "yt-dlp.json.tmp"), "w", encoding="utf-8") as fh:
            json.dump({"version": latest}, fh)
        os.replace(os.path.join(_root(), "yt-dlp.json.tmp"), os.path.join(_root(), "yt-dlp.json"))
        for name in os.listdir(_root()):                              # 清理更早的版本，正在用的除外
            path = os.path.join(_root(), name)
            if name.startswith("yt-dlp-") and path != final and path not in sys.path:
                shutil.rmtree(path, ignore_errors=True)
        if "yt_dlp" not in sys.modules:
            activate()
        _dbg("yt-dlp updated to", latest)
        return latest


def update_in_background():
    def run():
        try:
            stamp = os.path.join(_root(), "checked")
            if not os.path.isfile(stamp) or time.time() - os.path.getmtime(stamp) > CHECK_EVERY:
                update()
        except Exception as exc:  # noqa: BLE001  更新失败不影响使用
            _dbg("update failed:", exc)

    threading.Thread(target=run, daemon=True).start()


def advice():
    """下载失败时告诉用户怎么办；桌面版顺手检查一次更新。"""
    if not enabled():
        return '多半是 yt-dlp 需要更新：pip install -U "yt-dlp[default]"'
    try:
        if update():
            return "视频组件刚刚自动更新了，请退出程序再重新打开，然后再试一次"
    except Exception as exc:  # noqa: BLE001
        _dbg("update failed:", exc)
    return "可能是这个网站刚改版或限制了下载，过几天视频组件更新后再试"
