#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""制作当前系统的安装包，结果在 dist/。需要先装好 uv。

    python tools/build_app.py           # Windows: Setup.exe（需要 Inno Setup 6）  macOS: .dmg  Linux: .tar.gz
    python tools/build_app.py --stage   # 只组装 build/stage，不打包，便于调试
    python tools/build_app.py --lock    # 按 packaging/requirements.in 重新锁定五个平台的依赖

安装包自带 Python、全部依赖、deno 和离线翻译引擎，用户的电脑上什么都不用先装。
"""

import glob
import os
import platform
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
import fetch_engine  # noqa: E402
from version import VERSION  # noqa: E402

PYTHON = "3.12.15"
PACKAGING = os.path.join(ROOT, "packaging")
BUILD, DIST = os.path.join(ROOT, "build"), os.path.join(ROOT, "dist")
STAGE = os.path.join(BUILD, "stage")
MACOS_MIN = "13.0"
PLATFORMS = {
    "windows-x64": "x86_64-pc-windows-msvc",
    "macos-arm64": "aarch64-apple-darwin",
    "macos-x64": "x86_64-apple-darwin",
    "linux-x64": "x86_64-manylinux_2_28",
    "linux-arm64": "aarch64-manylinux_2_28",
}
APP_FILES = ["app.py", "core.py", "desktop.py", "docx_export.py", "get_subtitle&translate.py", "lexicon.py",
             "models.py", "sources.py", "textproc.py", "translator.py", "updater.py", "version.py", "LICENSE",
             "static", "templates", "data"]
SYSTEM = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}[platform.system()]
TARGET = f"{SYSTEM}-{fetch_engine.this_machine()[1]}"
WINDOWS = SYSTEM == "windows"


def run(*cmd, **kw):
    print("+", *cmd, flush=True)
    subprocess.run(cmd, check=True, **kw)


def lock():
    for name, triple in PLATFORMS.items():
        run("uv", "pip", "compile", "-q", "--no-cache", "--upgrade", "--generate-hashes", "--no-annotate", "--no-header",
            "--python-version", "3.12", "--python-platform", triple, "--only-binary", ":all:",
            os.path.join(PACKAGING, "requirements.in"), "-o", os.path.join(PACKAGING, f"lock-{name}.txt"),
            env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": MACOS_MIN})


# --------------------------------------------------------------------------- #
# 组装
# --------------------------------------------------------------------------- #
def python_exe(runtime):
    return os.path.join(runtime, "python.exe") if WINDOWS else os.path.join(runtime, "bin", "python3")


def make_runtime(dest):
    pythons = os.path.join(BUILD, "python")
    run("uv", "python", "install", PYTHON, "--install-dir", pythons, "--no-bin", *(["--no-registry"] if WINDOWS else []))
    src = next(p for p in glob.glob(os.path.join(pythons, f"cpython-{PYTHON}-*")) if not os.path.islink(p))
    shutil.copytree(src, dest, symlinks=True)
    for marker in glob.glob(os.path.join(dest, "**", "EXTERNALLY-MANAGED"), recursive=True):
        os.remove(marker)
    run("uv", "pip", "install", "--python", python_exe(dest), "--require-hashes", "--only-binary", ":all:",
        "--python-platform", PLATFORMS[TARGET], "--link-mode", "copy", "--no-cache",
        "-r", os.path.join(PACKAGING, f"lock-{TARGET}.txt"), env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": MACOS_MIN})
    # 运行时用不到的部分
    lib = os.path.join(dest, "Lib") if WINDOWS else os.path.join(dest, "lib", "python3.12")
    for name in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data",
                 "site-packages/pip", "config-3.12-darwin"):
        shutil.rmtree(os.path.join(lib, name), ignore_errors=True)
    for path in (["tcl", "include", "libs"] if WINDOWS else ["include", "share", "lib/pkgconfig"]):
        shutil.rmtree(os.path.join(dest, path), ignore_errors=True)
    unused = (["DLLs/tcl*", "DLLs/tk*", "DLLs/_tkinter*"] if WINDOWS else
              ["lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread[0-9]*", "lib/libtcl*", "lib/libtk*",
               "lib/python3.12/lib-dynload/_tkinter*"])
    for pattern in unused:
        for path in glob.glob(os.path.join(dest, pattern)):
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
    scripts = os.path.join(dest, "Scripts" if WINDOWS else "bin")      # 各种命令行小工具，只有 deno 用得上
    for name in os.listdir(scripts):
        if not name.startswith(("python", "deno")):
            os.remove(os.path.join(scripts, name))


def add_msvc_runtime(*folders):
    """onnxruntime 和翻译引擎依赖 VC++ 运行库，全新的 Windows 上没有；随程序放一份（微软允许这样分发）。"""
    wanted = ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll")
    vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    source = ""
    if os.path.isfile(vswhere):
        base = subprocess.run([vswhere, "-latest", "-products", "*", "-property", "installationPath"],
                              capture_output=True, text=True).stdout.strip()
        found = sorted(glob.glob(os.path.join(base, "VC", "Redist", "MSVC", "*", "x64", "Microsoft.VC*.CRT")))
        source = found[-1] if base and found else ""
    source = source or os.path.join(os.environ["SystemRoot"], "System32")
    print("VC++ runtime from", source)
    for folder in folders:
        for name in wanted:
            shutil.copy2(os.path.join(source, name), os.path.join(folder, name))


# Windows 10 自带的库；安装包里的程序只能依赖这些，或自己带的文件
WINDOWS_DLLS = set("""cabinet msi wintrust imagehlp advapi32 avicap32 avrt bcrypt bcryptprimitives cfgmgr32 combase comctl32 comdlg32 crypt32 cryptbase
cryptui d3d11 d3d12 dbghelp dnsapi dxcore dxgi fwpuclnt gdi32 imm32 iphlpapi kernel32 mf mfplat mfreadwrite msvcrt ncrypt
netapi32 normaliz ntdll ole32 oleacc oleaut32 pdh powrprof propsys psapi rpcrt4 secur32 setupapi shell32 shlwapi ucrtbase
user32 userenv usp10 uxtheme version vfw32 winmm winspool.drv ws2_32 wsock32 wldap32 wtsapi32 sechost mswsock rstrtmgr
winhttp wininet urlmon bthprops.cpl opengl32 dwmapi dwrite d2d1 windowscodecs xinput9_1_0 icmp dcomp d3dcompiler_47""".split())
OPTIONAL_DLLS = {"vulkan-1"}                       # 随显卡驱动安装；没有时翻译引擎自动改用 CPU


def _imports(path):
    """读出一个 exe/dll 在加载时必须找到的库（PE 导入表，不含延迟加载）。"""
    with open(path, "rb") as fh:
        data = fh.read()
    u16, u32 = (lambda o: struct.unpack_from("<H", data, o)[0]), (lambda o: struct.unpack_from("<I", data, o)[0])
    if data[:2] != b"MZ":
        return []
    pe = u32(0x3C)
    opt = pe + 24
    table = u32(opt + (112 if u16(opt) == 0x20B else 96) + 8)
    first = opt + u16(pe + 20)
    sections = [struct.unpack_from("<IIII", data, first + 40 * i + 8) for i in range(u16(pe + 6))]

    def at(rva):
        return next(rva - va + raw for size, va, rawsize, raw in sections if va <= rva < va + max(size, rawsize))

    names, pos = [], at(table) if table else None
    while pos is not None and u32(pos + 12):
        start = at(u32(pos + 12))
        names.append(data[start:data.index(b"\0", start)].decode("ascii").lower())
        pos += 20
    return names


def check_windows_dlls():
    files = [os.path.join(r, f) for r, _, fs in os.walk(STAGE) for f in fs if f.lower().endswith((".exe", ".dll", ".pyd"))]
    bundled = {os.path.basename(f).lower() for f in files}
    missing = {}
    for path in files:
        for name in _imports(path):
            base = name.removesuffix(".dll")
            if name not in bundled and base not in WINDOWS_DLLS | OPTIONAL_DLLS and not name.startswith(("api-ms-win-", "ext-ms-")):
                missing.setdefault(name, []).append(os.path.relpath(path, STAGE))
    if missing:
        raise SystemExit("全新的 Windows 上会缺少这些库：" + "; ".join(f"{k} <- {v[:3]}" for k, v in missing.items()))
    print(f"checked {len(files)} Windows binaries, nothing missing")


def write_licenses(runtime, dest):
    code = ("from importlib.metadata import distributions as d\n"
            "for x in sorted(d(), key=lambda x: x.metadata['Name'].lower()):\n"
            "    m = x.metadata; lic = m.get('License-Expression') or (m.get('License') or '').split('\\n')[0][:80]\n"
            "    lic = lic or '; '.join(c.split(' :: ')[-1] for c in m.get_all('Classifier') or [] if c.startswith('License'))\n"
            "    print(f\"{m['Name']} {x.version}: {lic or 'see package metadata'}  https://pypi.org/project/{m['Name']}/{x.version}/\")")
    listing = subprocess.run([python_exe(runtime), "-I", "-B", "-X", "utf8", "-c", code], check=True, capture_output=True,
                             text=True, encoding="utf-8").stdout
    with open(dest, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("English Study Assistant is released under the MIT License (see LICENSE).\n"
                 "Source code: https://github.com/BennyLinntu/English-Study-Assistant\n\n"
                 "This package also contains the unmodified software below, each under its own licence.\n"
                 "Full licence texts are in runtime/ next to each package. Sources are at the linked pages.\n\n"
                 f"Python {PYTHON} (python-build-standalone): PSF-2.0  https://github.com/astral-sh/python-build-standalone\n"
                 f"llama.cpp {fetch_engine.TAG}: MIT  https://github.com/ggml-org/llama.cpp\n"
                 + ("GCC libgomp: GPL-3.0 with GCC Runtime Library Exception  https://gcc.gnu.org/\n"
                    "OpenSSL: Apache-2.0  https://www.openssl.org/\n" if TARGET == "linux-x64" else "") +
                 "ECDICT (trimmed): MIT  https://github.com/skywind3000/ECDICT\n"
                 "FFmpeg libraries (inside av): LGPL/GPL  https://github.com/PyAV-Org/pyav-ffmpeg\n\n" + listing)


def stage():
    shutil.rmtree(STAGE, ignore_errors=True)
    runtime, app = os.path.join(STAGE, "runtime"), os.path.join(STAGE, "app")
    make_runtime(runtime)
    os.makedirs(app)
    for name in APP_FILES:
        src = os.path.join(ROOT, name)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(app, name))
        else:
            shutil.copy2(src, app)
    engine = os.path.join(app, "vendor", "llama")
    if SYSTEM == "macos" or TARGET == "linux-arm64":
        build_engine_from_source(engine)
    else:
        fetch_engine.install(engine)
    if TARGET == "linux-x64":
        add_linux_libraries(engine)
    if WINDOWS:
        add_msvc_runtime(runtime, engine)
        check_windows_dlls()
    write_licenses(runtime, os.path.join(app, "THIRD-PARTY.txt"))
    # 预先编译好；安装目录之后不再写入任何文件（macOS 的签名也要求这样）
    subprocess.run([python_exe(runtime), "-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
                    os.path.join(runtime, "Lib" if WINDOWS else "lib"), app])
    run(python_exe(runtime), "-I", "-B", "-X", "utf8", "-c",
        "import ssl, sqlite3, ctranslate2, onnxruntime, av, faster_whisper, yt_dlp, yt_dlp_ejs, curl_cffi, edge_tts, "
        "flask, docx, deep_translator, youtube_transcript_api, lxml.etree; print('all modules import')")
    size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(STAGE) for f in fs
               if not os.path.islink(os.path.join(r, f)))
    print(f"stage: {size / 1e6:.0f} MB")


def add_linux_libraries(dest):
    """引擎依赖这几个系统库，精简的发行版不一定装了，随包带上（不带 libstdc++，会和显卡驱动冲突）。"""
    listing = subprocess.run(["/sbin/ldconfig", "-p"], check=True, capture_output=True, text=True).stdout
    for name in ("libgomp.so.1", "libssl.so.3", "libcrypto.so.3"):
        path = next(line.split("=> ")[1] for line in listing.splitlines() if line.strip().startswith(name + " "))
        shutil.copy2(os.path.realpath(path), os.path.join(dest, name))


def build_engine_from_source(dest):
    """没有合用的官方版本时自己编译：Intel Mac 没有；M 系列和 Linux ARM 的只支持很新的系统。"""
    src, out = os.path.join(BUILD, "llama.cpp"), os.path.join(BUILD, "llama-build")
    if not os.path.isdir(src):
        run("git", "clone", "--depth", "1", "--branch", fetch_engine.TAG, "https://github.com/ggml-org/llama.cpp", src)
    if SYSTEM == "linux":
        return _build_engine_linux_arm(src, out, dest)
    arm = TARGET.endswith("arm64")
    run("cmake", "-S", src, "-B", out, "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=OFF", "-DGGML_NATIVE=OFF",
        f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MACOS_MIN}", f"-DGGML_METAL={'ON' if arm else 'OFF'}",
        "-DGGML_METAL_EMBED_LIBRARY=ON", "-DGGML_OPENMP=OFF", "-DLLAMA_OPENSSL=OFF", "-DLLAMA_BUILD_TESTS=OFF",
        "-DLLAMA_BUILD_EXAMPLES=OFF", *([] if arm else ["-DGGML_AVX2=ON", "-DGGML_FMA=ON", "-DGGML_F16C=ON", "-DGGML_BMI2=ON"]))
    run("cmake", "--build", out, "--config", "Release", "-j", str(os.cpu_count() or 4), "--target", "llama-server")
    os.makedirs(dest)
    shutil.copy2(os.path.join(out, "bin", "llama-server"), dest)
    shutil.copy2(os.path.join(src, "LICENSE"), dest)
    run("strip", "-x", os.path.join(dest, "llama-server"))


def _build_engine_linux_arm(src, out, dest):
    """只用 CPU；树莓派到服务器各档指令集各编一份，运行时自动挑。

    必须用 GCC 12：GCC 11 会把带 i8mm 的两档编错，译出来是乱码（在 Neoverse N2 上逐档实测过）。
    """
    cmake = os.path.join(src, "ggml", "src", "CMakeLists.txt")
    with open(cmake, encoding="utf-8") as fh:
        text = fh.read()
    with open(cmake, "w", encoding="utf-8") as fh:      # SME 要 GCC 14，Ubuntu 22.04 上没有
        fh.write(re.sub(r"(?m)^\s*ggml_add_cpu_backend_variant\(armv9.*\n", "", text))
    run("cmake", "-S", src, "-B", out, "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=ON", "-DGGML_NATIVE=OFF",
        "-DGGML_BACKEND_DL=ON", "-DGGML_CPU_ALL_VARIANTS=ON", "-DGGML_OPENMP=OFF", "-DLLAMA_OPENSSL=OFF",
        "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF",
        "-DCMAKE_C_COMPILER=gcc-12", "-DCMAKE_CXX_COMPILER=g++-12",
        "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON", "-DCMAKE_INSTALL_RPATH=$ORIGIN")
    run("cmake", "--build", out, "-j", str(os.cpu_count() or 4), "--target", "llama-server")
    shutil.copytree(os.path.join(out, "bin"), dest, symlinks=True, ignore=fetch_engine._unneeded)
    files = [os.path.join(dest, f) for f in os.listdir(dest) if not os.path.islink(os.path.join(dest, f))]
    run("strip", "--strip-unneeded", *files)
    if not any("ggml-cpu-armv8" in f for f in files):
        raise SystemExit("没有编出 CPU 后端")
    shutil.copy2(os.path.join(src, "LICENSE"), dest)


# --------------------------------------------------------------------------- #
# 打包
# --------------------------------------------------------------------------- #
def package():
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, f"EnglishStudy-{VERSION}-{TARGET}")
    return {"windows": package_windows, "macos": package_macos, "linux": package_linux}[SYSTEM](out)


def package_windows(out):
    iscc = shutil.which("iscc") or next((p for p in (
        os.path.join(os.environ.get(v, ""), "Inno Setup 6", "ISCC.exe")
        for v in ("ProgramFiles(x86)", "ProgramFiles")) if os.path.isfile(p)), None)
    if not iscc:
        raise SystemExit("没有找到 Inno Setup 6：https://jrsoftware.org/isdl.php")
    run(iscc, "/Qp", f"/DVersion={VERSION}", f"/DStage={STAGE}", f"/O{DIST}", f"/F{os.path.basename(out)}",
        os.path.join(PACKAGING, "windows.iss"))
    return out + ".exe"


def package_macos(out):
    image = os.path.join(BUILD, "dmg")
    shutil.rmtree(image, ignore_errors=True)
    contents = os.path.join(image, "English Study.app", "Contents")
    os.makedirs(os.path.join(contents, "MacOS"))
    shutil.copytree(STAGE, os.path.join(contents, "Resources"), symlinks=True)
    shutil.copy2(os.path.join(PACKAGING, "icon.icns"), os.path.join(contents, "Resources"))
    run("clang", "-O2", f"-mmacosx-version-min={MACOS_MIN}", os.path.join(PACKAGING, "launcher.c"),
        "-o", os.path.join(contents, "MacOS", "EnglishStudy"))
    with open(os.path.join(contents, "Info.plist"), "wb") as fh:
        plistlib.dump({
            "CFBundleIdentifier": "com.roboticsainz.englishstudy", "CFBundleName": "English Study",
            "CFBundleDisplayName": "English Study", "CFBundleExecutable": "EnglishStudy", "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": MACOS_MIN, "LSUIElement": True, "NSHighResolutionCapable": True}, fh)
    app = os.path.dirname(contents)
    run("codesign", "--force", "--deep", "--sign", "-", app)      # 没有开发者证书，只做本地签名
    run("codesign", "--verify", "--deep", "--strict", app)
    os.symlink("/Applications", os.path.join(image, "Applications"))
    if os.path.exists(out + ".dmg"):
        os.remove(out + ".dmg")
    run("hdiutil", "create", "-volname", "English Study", "-srcfolder", image, "-fs", "HFS+", "-format", "UDZO",
        "-imagekey", "zlib-level=9", out + ".dmg")
    return out + ".dmg"


def package_linux(out):
    launcher = os.path.join(STAGE, "english-study")
    with open(launcher, "w", newline="\n") as fh:
        fh.write('#!/bin/sh\nhere=$(dirname "$(readlink -f "$0")")\n'
                 'exec "$here/runtime/bin/python3" -I -B -X utf8 "$here/app/desktop.py" "$@"\n')
    os.chmod(launcher, 0o755)
    shutil.copy2(os.path.join(PACKAGING, "icon.png"), STAGE)

    def anonymous(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info

    with tarfile.open(out + ".tar.gz", "w:gz", compresslevel=9) as tar:
        tar.add(STAGE, "english-study", filter=anonymous)
    return out + ".tar.gz"


if __name__ == "__main__":
    if "--lock" in sys.argv:
        lock()
    else:
        stage()
        if "--stage" not in sys.argv:
            path = package()
            print(path, f"{os.path.getsize(path) / 1e6:.0f} MB")
