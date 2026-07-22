#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
get_subtitle&translate.py
=========================

命令行入口：从 YouTube 抓取【英文字幕】，生成用于英语学习的 Word 文档，
并用更“有人味”的 AI 男声朗读英文原文。核心逻辑都在 core.py 里，
CLI 与网站（app.py）共用同一套改进后的处理流程。

生成的 Word 文档结构（一段一段）：
    1. 英文原文段落
    2. 该段落的中文翻译
    3. 关键英文单词：中文意思 + 音标(IPA) + 词性 + 英文释义 + 例句 + 近义词
    文末：生词总表；最底部：大大的 English Title
另外生成：英文原文的 AI 朗读音频（自然男声，.mp3）。

安装依赖：
    pip install -r requirements.txt

用法示例：
    python "get_subtitle&translate.py"
    python "get_subtitle&translate.py" --url "https://www.youtube.com/watch?v=kKiLddHMmFI"
    python "get_subtitle&translate.py" --url "https://youtu.be/kKiLddHMmFI" --voice en-US-BrianMultilingualNeural
    python "get_subtitle&translate.py" --rate "-6%" --pitch "+2Hz"   # 微调语音
    python "get_subtitle&translate.py" --offline-tts                 # 本机离线男声
    python "get_subtitle&translate.py" --no-audio                    # 只生成 Word

更多参数见 --help。也可以运行 `python app.py` 打开网页版。
"""

import argparse
import sys

import core

# 默认视频链接（可直接修改，或用 --url 覆盖）
DEFAULT_URL = "https://www.youtube.com/watch?v=LZArpRwziE8&t=710s"


def _make_progress():
    """返回一个把 core 进度打印到终端的回调。"""
    state = {"enrich_total": 0}

    def progress(stage, current, total, message=""):
        if stage == "resolve":
            if current >= total:
                print(f"[1/5] 解析视频：{message}")
        elif stage == "transcript":
            if current == 0:
                print("[2/5] 抓取字幕 ...")
            else:
                print(f"      {message}")
        elif stage == "paragraphs":
            if current >= total:
                print(f"[3/5] {message}")
        elif stage == "enrich":
            if state["enrich_total"] == 0:
                print("[3/5] 翻译并生成关键词讲解（联网，请稍候）...")
            state["enrich_total"] = total
            print(f"      段落 {current}/{total} 完成", end="\r", flush=True)
            if current >= total:
                print()
        elif stage == "audio":
            if current == 0:
                print("[4/5] 生成 AI 男声朗读 ...")
            elif total and current < total:
                print(f"      合成语音 {current}/{total} 句", end="\r", flush=True)
            elif current >= total:
                print()
                if "失败" in message:
                    print(f"[提示] {message}")
        elif stage == "document":
            if current == 0:
                print("[5/5] 生成 Word 文档 ...")

    return progress


def main():
    parser = argparse.ArgumentParser(
        description="抓取 YouTube 英文字幕 → 生成英语学习 Word 文档 + AI 男声朗读。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="YouTube 视频链接或 video id")
    parser.add_argument("--outdir", default=None, help="输出目录（默认以视频标题命名）")
    parser.add_argument("--voice", default=core.DEFAULT_VOICE, help="Edge TTS 男声名称")
    parser.add_argument("--rate", default=core.DEFAULT_RATE, help="语速调整，如 -6% / +0%")
    parser.add_argument("--pitch", default=core.DEFAULT_PITCH, help="音调调整，如 +2Hz / -2Hz")
    parser.add_argument("--target-lang", default=core.DEFAULT_TARGET_LANG, help="翻译目标语言")
    parser.add_argument("--max-keywords", type=int, default=core.MAX_KEYWORDS_PER_PARA,
                        help="每段最多讲解的关键词数量")
    parser.add_argument("--max-paragraphs", type=int, default=0,
                        help="只处理前 N 段（0 表示全部，用于快速预览）")
    parser.add_argument("--offline-tts", action="store_true",
                        help="使用本机离线 TTS（pyttsx3）代替 Edge 在线 TTS")
    parser.add_argument("--no-audio", action="store_true", help="不生成朗读音频")
    parser.add_argument("--no-keywords", action="store_true", help="不生成关键词讲解")
    parser.add_argument("--list-voices", action="store_true", help="列出可用英文男声后退出")
    parser.add_argument("--debug", action="store_true", help="打印调试信息")
    args = parser.parse_args()

    core.set_debug(args.debug)

    if args.list_voices:
        if not core.has_module("edge_tts"):
            print("请先安装 edge-tts： pip install edge-tts")
            sys.exit(1)
        for v in core.list_male_voices():
            print(f"  {v['ShortName']:<32} {v.get('Locale',''):<8} {v.get('Gender','')}")
        return

    miss = core.missing_required()
    if miss:
        print("缺少必要依赖，请先运行：")
        print("    pip install " + " ".join(miss))
        sys.exit(1)

    try:
        result = core.process_video(
            args.url,
            outdir=args.outdir,
            target_lang=args.target_lang,
            voice=args.voice,
            rate=args.rate,
            pitch=args.pitch,
            max_keywords=args.max_keywords,
            max_paragraphs=args.max_paragraphs,
            make_audio=not args.no_audio,
            make_keywords=not args.no_keywords,
            offline_tts=args.offline_tts,
            progress=_make_progress(),
        )
    except (ValueError, RuntimeError) as exc:
        print(f"\n错误：{exc}")
        sys.exit(1)

    print("\n完成！")
    print(f"  标题：{result['title']}")
    print(f"  段落：{result['paragraph_count']} 段  ·  关键词：{result['keyword_count']} 个")
    print(f"  Word 文档：{result['docx_path']}")
    if result.get("audio_path"):
        used = f"（嗓音：{result['voice']}）" if result.get("voice") else ""
        print(f"  朗读音频：{result['audio_path']} {used}")
    else:
        print("  朗读音频：未生成")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(130)
