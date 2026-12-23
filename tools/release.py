#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 dist/ 里各平台的安装包整理成下载站需要的文件。

    python tools/release.py              # 生成 site/public 里的安装包分块、清单和版本信息
    python tools/release.py --serve 8000 # 只在本机模拟下载站，测试 install.sh 用

Cloudflare 单个静态文件上限 25 MB，所以安装包切成小块存放，下载时由 site/worker.js 原样拼回一个文件。
"""

import functools
import glob
import hashlib
import http.server
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from version import VERSION  # noqa: E402

DIST, PUBLIC = os.path.join(ROOT, "dist"), os.path.join(ROOT, "site", "public")
CHUNK = 24 * 1024 * 1024
ORDER = ["windows-x64", "macos-arm64", "macos-x64", "linux-x64", "linux-arm64"]


def packages():
    """{平台: 路径}，只认当前版本。"""
    found = {}
    for path in glob.glob(os.path.join(DIST, "**", f"EnglishStudy-{VERSION}-*"), recursive=True):
        m = re.fullmatch(r"EnglishStudy-[\d.]+-([a-z]+-[a-z0-9]+)\.(?:exe|dmg|tar\.gz)", os.path.basename(path))
        if m and os.path.isfile(path):
            found[m.group(1)] = path
    return {k: found[k] for k in ORDER if k in found}


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def latest_txt(found):
    return "".join(f"{k} {os.path.basename(p)} {os.path.getsize(p)} {sha256(p)}\n" for k, p in found.items())


# 只写真正测过的，改动测试范围时同步更新
TESTED = {
    "zh": "每个版本发布前，我们都会在 Windows、苹果芯片 Mac、Intel Mac、Linux x64 和 Linux ARM64 上真实安装并完整用一遍。"
          "显卡加速在 NVIDIA 显卡和 Intel 核显上实测过，苹果芯片只在云端虚拟机上测过，AMD 显卡还没有实测。"
          "显卡用不了时，程序会自动改用处理器。",
    "en": "Before each release we install and use the app on Windows, Apple-chip Mac, Intel Mac, Linux x64 and Linux ARM64. "
          "Graphics acceleration has been tested on NVIDIA and Intel built-in graphics, on Apple chips only in a "
          "virtual machine, and not yet on AMD. "
          "If the graphics card can't be used, the app switches to the processor.",
}


def write_page(files):
    with open(os.path.join(ROOT, "site", "index.template.html"), encoding="utf-8") as fh:
        page = fh.read()
    values = {"version": VERSION, "tested.zh": TESTED["zh"], "tested.en": TESTED["en"],
              "sums": "".join(f"<li>{name}<br />{f['sha256']}</li>" for name, f in files.items())}
    for name, f in files.items():
        values[f["target"] + ".name"] = name
        values[f["target"] + ".mb"] = str(round(f["size"] / 1e6))
    page = re.sub(r"\{\{([\w.-]+)\}\}", lambda m: values[m[1]], page)
    with open(os.path.join(PUBLIC, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)


def publish(found):
    missing = [k for k in ORDER if k not in found]
    if missing:
        raise SystemExit(f"dist/ 里缺少这些平台的安装包：{missing}")
    chunks = os.path.join(PUBLIC, "chunks")
    shutil.rmtree(chunks, ignore_errors=True)
    files = {}
    for target, path in found.items():
        digest, name = sha256(path), os.path.basename(path)
        folder = os.path.join(chunks, digest[:16])
        os.makedirs(folder)
        with open(path, "rb") as fh:
            count = 0
            for block in iter(lambda: fh.read(CHUNK), b""):
                with open(os.path.join(folder, f"{count}.bin"), "wb") as out:
                    out.write(block)
                count += 1
        files[name] = {"target": target, "size": os.path.getsize(path), "sha256": digest, "chunks": count}
    with open(os.path.join(ROOT, "site", "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"version": VERSION, "chunkSize": CHUNK, "files": files}, fh, indent=2)
    with open(os.path.join(PUBLIC, "version.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"version": VERSION, "files": {f["target"]: {"name": n, "size": f["size"], "sha256": f["sha256"]}
                                                 for n, f in files.items()}}, fh, indent=2)
    with open(os.path.join(PUBLIC, "latest.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(latest_txt(found))
    write_page(files)
    print(json.dumps(files, indent=2))


def serve(port, found):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            name = os.path.basename(path)
            return next((p for p in found.values() if os.path.basename(p) == name), os.path.join(PUBLIC, name))

        def do_GET(self):
            if self.path == "/latest.txt":
                body = latest_txt(found).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().do_GET()

    http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler)).serve_forever()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve(int(sys.argv[sys.argv.index("--serve") + 1]), packages())
    else:
        publish(packages())
