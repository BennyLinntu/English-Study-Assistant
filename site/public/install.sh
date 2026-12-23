#!/bin/sh
# 英语学习助手 / English Study 安装脚本（macOS 与 Linux）
#   安装或更新:  curl -fsSL https://englishstudy.roboticsainz.com/install.sh | sh
#   卸载:        curl -fsSL https://englishstudy.roboticsainz.com/install.sh | sh -s -- --uninstall
# 只装在你自己的用户目录或“应用程序”里，不需要 sudo。
set -eu

SITE="${ENGLISH_STUDY_SITE:-https://englishstudy.roboticsainz.com}"
LINUX_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/english-study"
LINUX_BIN="$HOME/.local/bin/english-study"
LINUX_MENU="${XDG_DATA_HOME:-$HOME/.local/share}/applications/english-study.desktop"

say() { printf '%s\n' "$*"; }
die() { printf '错误 / Error: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "缺少命令 $1 / missing command: $1"; }

mac_app() {
  for dir in "/Applications" "$HOME/Applications"; do
    if [ -d "$dir/English Study.app" ]; then printf '%s' "$dir/English Study.app"; return; fi
  done
}

quit_running() {
  if [ "$os" = Darwin ]; then
    old=$(mac_app)
    if [ -n "$old" ] && [ -x "$old/Contents/MacOS/EnglishStudy" ]; then "$old/Contents/MacOS/EnglishStudy" --quit >/dev/null 2>&1 || true; fi
  elif [ -x "$LINUX_HOME/english-study" ]; then
    "$LINUX_HOME/english-study" --quit >/dev/null 2>&1 || true
  fi
}

uninstall() {
  quit_running
  if [ "$os" = Darwin ]; then
    app=$(mac_app); data="$HOME/Library/Application Support/EnglishStudy"
    if [ -n "$app" ]; then rm -rf "$app"; fi
  else
    data="${XDG_DATA_HOME:-$HOME/.local/share}/english-study-data"
    rm -rf "$LINUX_HOME" "$LINUX_BIN" "$LINUX_MENU"
  fi
  rm -rf "$data/models" "$data/components" "$data/logs"
  say "已卸载。你的笔记还保留在 / Uninstalled. Your notes are still in: $data"
}

detect() {
  arch=$(uname -m)
  case "$os" in
    Darwin)
      # 在 Rosetta 终端里 uname 会说自己是 x86_64，要装的仍是 arm64 版
      if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = 1 ]; then arch=arm64; fi
      major=$(sw_vers -productVersion | cut -d. -f1)
      [ "$major" -ge 13 ] || die "需要 macOS 13 或更新的系统 / macOS 13 or later is required"
      name=macos ;;
    Linux)
      glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | cut -d' ' -f2 || true)
      [ -n "$glibc" ] || die "需要 glibc 的 Linux（Ubuntu、Debian、Fedora 等）/ a glibc-based Linux is required"
      minor=$(printf '%s' "$glibc" | cut -d. -f2)
      if [ "${glibc%%.*}" -eq 2 ] && [ "$minor" -lt 34 ]; then die "系统太旧，需要 Ubuntu 22.04、Debian 12 或同期以上 / your system is too old: Ubuntu 22.04, Debian 12 or newer is required"; fi
      name=linux ;;
    *) die "这个脚本用于 macOS 和 Linux。Windows 请到 $SITE 下载安装程序 / On Windows, download the installer from $SITE" ;;
  esac
  case "$arch" in
    arm64|aarch64) target="$name-arm64" ;;
    x86_64|amd64) target="$name-x64" ;;
    *) die "不支持的处理器 / unsupported processor: $arch" ;;
  esac
}

install_mac() {
  mount="$tmp/mount"; mkdir "$mount"
  hdiutil attach "$tmp/package" -nobrowse -readonly -quiet -mountpoint "$mount"
  dir=/Applications
  if [ ! -w "$dir" ]; then dir="$HOME/Applications"; mkdir -p "$dir"; fi
  rm -rf "$dir/.English Study.new"
  ditto "$mount/English Study.app" "$dir/.English Study.new" || { hdiutil detach "$mount" -quiet; die "复制失败 / copy failed"; }
  hdiutil detach "$mount" -quiet || true
  quit_running
  rm -rf "$dir/English Study.app"
  mv "$dir/.English Study.new" "$dir/English Study.app"
  say "已安装到 / Installed to: $dir/English Study.app"
  if [ -z "${ENGLISH_STUDY_NO_OPEN:-}" ]; then open "$dir/English Study.app"; fi
}

install_linux() {
  mkdir -p "$(dirname "$LINUX_HOME")" "$(dirname "$LINUX_BIN")" "$(dirname "$LINUX_MENU")"
  rm -rf "$LINUX_HOME.new"; mkdir "$LINUX_HOME.new"
  tar -xzf "$tmp/package" -C "$LINUX_HOME.new" --strip-components 1
  quit_running
  rm -rf "$LINUX_HOME"
  mv "$LINUX_HOME.new" "$LINUX_HOME"
  ln -sf "$LINUX_HOME/english-study" "$LINUX_BIN"
  cat > "$LINUX_MENU" <<EOF
[Desktop Entry]
Type=Application
Name=English Study
Name[zh_CN]=英语学习助手
Comment=Bilingual notes from any video link
Exec="$LINUX_HOME/english-study"
Icon=$LINUX_HOME/icon.png
Terminal=false
Categories=Education;Languages;
EOF
  say "已安装。从应用菜单打开 English Study，或运行 / Installed. Open it from the app menu, or run: $LINUX_BIN"
  if [ -z "${ENGLISH_STUDY_NO_OPEN:-}" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then "$LINUX_HOME/english-study" || true; fi
}

main() {
  os=$(uname -s)
  if [ "${1:-}" = "--uninstall" ]; then uninstall; return; fi
  need curl
  detect
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  trap 'exit 1' INT TERM

  # latest.txt 每行：平台 文件名 大小 SHA-256
  curl -fsSL "$SITE/latest.txt" -o "$tmp/latest.txt" || die "连不上 / cannot reach $SITE"
  line=$(grep "^$target " "$tmp/latest.txt" || true)
  [ -n "$line" ] || die "没有适合这台电脑的安装包 / no package for $target"
  file=$(printf '%s' "$line" | cut -d' ' -f2)
  size=$(printf '%s' "$line" | cut -d' ' -f3)
  sum=$(printf '%s' "$line" | cut -d' ' -f4)

  say "正在下载 / Downloading $file ($((size / 1000000)) MB)"
  curl -fL --retry 3 --progress-bar "$SITE/download/$file" -o "$tmp/package" || die "下载失败 / download failed"
  if command -v sha256sum >/dev/null 2>&1; then got=$(sha256sum "$tmp/package"); else got=$(shasum -a 256 "$tmp/package"); fi
  [ "${got%% *}" = "$sum" ] || die "文件校验不通过，请重试 / checksum mismatch, please retry"

  if [ "$os" = Darwin ]; then install_mac; else install_linux; fi
}

# 放在最后一行才执行：下载中断时不会只跑一半
main "$@"
