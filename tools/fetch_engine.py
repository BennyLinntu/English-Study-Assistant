#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载离线翻译引擎 llama.cpp 的官方预编译版到 vendor/llama/。

    python tools/fetch_engine.py

安装包里已经带了引擎；只有从源码运行、又想用离线翻译时才需要执行。
同一份程序支持 NVIDIA / AMD / Intel 显卡（Vulkan）和苹果芯片（Metal），没有可用显卡时用 CPU。
"""

import os
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import models  # noqa: E402

TAG = "b13638"
URL = "https://github.com/ggml-org/llama.cpp/releases/download/"
ASSETS = {
    ("Windows", "x64"): (f"llama-{TAG}-bin-win-vulkan-x64.zip", 31158109,
                         "3fcf65cb3fcf67e4d8f5aef195891af0b5f789bd2da34deddda16f36cd773b05"),
    ("Linux", "x64"): (f"llama-{TAG}-bin-ubuntu-vulkan-x64.tar.gz", 29499624,
                       "e5cccb60b9e434a8a45cd838684c584ea2aa761d6d855e194241283645d9095d"),
    ("Linux", "arm64"): (f"llama-{TAG}-bin-ubuntu-vulkan-arm64.tar.gz", 24925654,
                         "eee926fc11d1ca41446ff7be91ed1aabf872b8d7d5ab72085a4e0c582c5c8b55"),
    ("Darwin", "arm64"): (f"llama-{TAG}-bin-macos-arm64.tar.gz", 17904633,
                          "39eb218b6bc096a6697427407d19c45969eb9e2f7eb4e1d1bb767f7807746c0a"),
}


def this_machine():
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[platform.machine().lower()]
    return platform.system(), arch


def _unneeded(_, names):
    """压缩包里有几十个工具，只留 llama-server 和它用到的库。"""
    keep = re.compile(r"llama-server|(lib)?(ggml|llama|mtmd|omp|llama-common|llama-server-impl)[-.]|LICENSE", re.I)
    drop = re.compile(r"ggml-rpc|llama-(?!server|common)|^llama(\.exe)?$", re.I)
    return [n for n in names if not keep.match(n) or drop.search(n)]


def install(dest, target=None):
    target = target or this_machine()
    if target not in ASSETS:
        raise SystemExit("这种电脑没有现成的引擎，需要自己编译 llama.cpp，把 llama-server 放进 vendor/llama/。")
    name, size, sha = ASSETS[target]
    with tempfile.TemporaryDirectory() as tmp:
        archive = os.path.join(tmp, name)
        models.fetch([URL + f"{TAG}/{name}"], archive, size, sha)
        out = os.path.join(tmp, "out")
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                z.extractall(out)
        else:
            with tarfile.open(archive) as t:
                t.extractall(out, filter="data")
        exe = "llama-server.exe" if target[0] == "Windows" else "llama-server"
        src = next(root for root, _, files in os.walk(out) if exe in files)
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(src, dest, symlinks=True, ignore=_unneeded)
    return os.path.join(dest, exe)


if __name__ == "__main__":
    print("已安装：", install(os.path.join(ROOT, "vendor", "llama")))
