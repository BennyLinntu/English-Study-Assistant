#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
desktop.py
==========

桌面版入口（Windows / macOS / Linux 共用）：

    desktop.py            打开程序。已经在运行就直接打开网页，否则先在后台启动
    desktop.py --quit     退出正在运行的程序（安装、卸载时用）
    desktop.py --serve    后台服务本身，由上面的命令启动

服务只监听本机 127.0.0.1。你的笔记和模型放在系统的应用数据目录里，卸载程序不会删除。
"""

import contextlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PREFERRED_PORT = 47613                # 固定端口，网页里记住的选项才不会丢
IDLE_HOURS = 3                        # 网页全部关掉这么久以后自动退出


def data_dir():
    if os.environ.get("STUDY_DATA"):
        return os.path.abspath(os.environ["STUDY_DATA"])
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local"), "EnglishStudy")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "EnglishStudy")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"), "english-study-data")


DATA = data_dir()
SERVER_FILE = os.path.join(DATA, "server.json")
LOG_FILE = os.path.join(DATA, "logs", "app.log")
# 系统代理不该管本机请求
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# --------------------------------------------------------------------------- #
# 找到正在运行的程序
# --------------------------------------------------------------------------- #
def running():
    """返回正在运行的服务地址；没有则为 None。"""
    try:
        with open(SERVER_FILE, encoding="utf-8") as fh:
            info = json.load(fh)
        base = f"http://127.0.0.1:{int(info['port'])}"
        with _local.open(base + "/api/ping", timeout=3) as resp:
            if json.load(resp).get("instance") == info["instance"]:
                return base
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def quit_running():
    base = running()
    if not base:
        return True
    try:
        _local.open(urllib.request.Request(base + "/api/quit", data=b'{"force": true}', method="POST",
                                           headers={"Content-Type": "application/json"}), timeout=5).close()
    except (OSError, urllib.error.URLError):
        pass
    for _ in range(50):
        if not running():
            return True
        time.sleep(0.2)
    return False


# --------------------------------------------------------------------------- #
# 打开程序
# --------------------------------------------------------------------------- #
def show_error(message):
    print(message, file=sys.stderr)
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "英语学习助手", 0x10)
        elif sys.platform == "darwin":
            subprocess.run(["osascript", "-e", "on run argv", "-e",
                            'display alert "英语学习助手" message (item 1 of argv)', "-e", "end run", message], timeout=600)
        else:
            subprocess.run(["zenity", "--error", "--text", message], timeout=600)
    except (OSError, subprocess.SubprocessError):
        pass


@contextlib.contextmanager
def _one_at_a_time(timeout=100):
    """第一次启动较慢，用户常会多点几下图标：后来的等前一个启动好，不重复启动。进程一结束，锁自动释放。"""
    with open(os.path.join(DATA, "start.lock"), "a+b") as fh:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, PermissionError):
                time.sleep(0.2)
            except OSError:                         # 个别网络磁盘不支持文件锁
                break
        yield


def start_server():
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    options = {"creationflags": 0x00000208} if sys.platform == "win32" else {"start_new_session": True}
    #                            DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    with open(LOG_FILE, "wb") as log:
        return subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", os.path.abspath(__file__), "--serve"],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=DATA, **options)


def _start_and_wait():
    with _one_at_a_time():
        base = running()
        if base:
            return base
        proc = start_server()
        deadline = time.monotonic() + 90            # 第一次启动时杀毒软件会逐个扫描文件，可能较慢
        while not base and time.monotonic() < deadline:
            time.sleep(0.2)
            base = running()
            if not base and proc.poll() is not None:
                break
        return base


def open_app(show=True):
    base = running()
    if not base:
        try:
            base = _start_and_wait()
        except OSError as exc:
            show_error(f"程序没能启动：{exc}")
            return 1
        if not base:
            show_error(f"程序没能启动。请把这个日志文件发给开发者：\n{LOG_FILE}")
            return 1
    if show:
        webbrowser.open(base + "/")
    print(base)
    return 0


# --------------------------------------------------------------------------- #
# 后台服务
# --------------------------------------------------------------------------- #
def _deno():
    name = "deno.exe" if sys.platform == "win32" else "deno"
    for folder in (os.path.dirname(sys.executable), os.path.join(os.path.dirname(sys.executable), "Scripts")):
        if os.path.isfile(os.path.join(folder, name)):
            return os.path.join(folder, name)
    return ""


def serve():
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    os.environ.update({
        "STUDY_DESKTOP": "1",
        "STUDY_DATA": DATA,
        "STUDY_OUTPUTS": os.path.join(DATA, "outputs"),
        "STUDY_MODELS": os.path.join(DATA, "models"),
        "STUDY_COOKIES": os.path.join(DATA, "cookies.txt"),
        "STUDY_LOG_DIR": os.path.join(DATA, "logs"),
        "STUDY_DENO": _deno(),
        "STUDY_DEBUG": "1",                         # 写进日志文件，方便排查
    })
    import updater
    updater.activate()

    from werkzeug.serving import ThreadedWSGIServer, WSGIRequestHandler, make_server

    import app as web
    import translator

    class Quiet(WSGIRequestHandler):
        def log_request(self, *args):               # 每秒都有进度查询，不写进日志
            pass

    instance = secrets.token_hex(8)
    stop = threading.Event()
    web.enable_desktop(instance, stop.set)

    if sys.platform == "win32":                     # Windows 的端口复用会让两个程序占住同一个端口，请求不知道进了谁那里
        ThreadedWSGIServer.allow_reuse_address = False
    server = None
    for port in (PREFERRED_PORT, 0):                # 端口被别的程序占用时，由系统分配一个
        try:
            server = make_server("127.0.0.1", port, web.app, threaded=True, request_handler=Quiet)
            break
        except (OSError, SystemExit):
            continue
    if not server:
        raise RuntimeError("没有可用的端口")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    with open(SERVER_FILE + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"port": server.server_port, "instance": instance, "pid": os.getpid()}, fh)
    os.replace(SERVER_FILE + ".tmp", SERVER_FILE)
    updater.update_in_background()

    # 按“醒着的时间”计，电脑休眠不算；还有任务在跑或下载时不退出
    idle, step = 0, 30
    while not stop.wait(step):
        idle = 0 if web.was_active() else idle + step
        if idle >= IDLE_HOURS * 3600:
            break
    time.sleep(0.3)                                 # 让“已退出”的回应先发出去
    translator.stop_engines()
    try:
        os.remove(SERVER_FILE)
    except OSError:
        pass
    os._exit(0)                                     # 不等后台线程；文件都是整体替换写入的，不会写坏


def main():
    args = sys.argv[1:]
    if "--serve" in args:
        try:
            serve()
        except BaseException:
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)
    if "--quit" in args:
        return 0 if quit_running() else 1
    os.makedirs(DATA, exist_ok=True)
    return open_app(show="--no-browser" not in args)


if __name__ == "__main__":
    sys.exit(main())
