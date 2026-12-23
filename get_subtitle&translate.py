#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
get_subtitle&translate.py
=========================

命令行入口：粘贴一个视频链接（YouTube / B站 / TED / 其他），生成英语学习资料。
核心逻辑都在 core.py 里，命令行与网站（app.py）共用同一套流程。

生成的 Word 文档：
    1. 逐段双语对照，关键词、短语、句型按级别标颜色，段后附讲解
    2. 词汇总表
    3. 学习笔记（难度、内容脉络、句型）
    4. 我的笔记（留白，自己写）
另外生成：英文原文的 AI 朗读音频（自然男声，.mp3）。

安装依赖：
    pip install -r requirements.txt

用法示例：
    python "get_subtitle&translate.py" --url "https://www.youtube.com/watch?v=kKiLddHMmFI"
    python "get_subtitle&translate.py" --url "https://www.bilibili.com/video/BV1sJ411U7hd"
    python "get_subtitle&translate.py" --url "..." --level cet6      # 只标六级以上的词
    python "get_subtitle&translate.py" --url "..." --asr             # 不用字幕，直接听写
    python "get_subtitle&translate.py" --url "..." --no-audio        # 只生成 Word

更多参数见 --help。想边看边记笔记，运行 `python app.py` 打开网页版。
"""

import argparse
import sys

import core
import lexicon

# 默认视频链接（可直接修改，或用 --url 覆盖）
DEFAULT_URL = "https://www.youtube.com/watch?v=LZArpRwziE8&t=710s"

STEPS = {"source": "[1/5] 获取英文", "translate": "[2/5] 翻译", "keywords": "[3/5] 整理关键词",
         "document": "[4/5] 生成 Word", "audio": "[5/5] 合成朗读"}


def _make_progress():
    """返回一个把 core 进度打印到终端的回调：每一步一个标题，细节逐条列在下面。"""
    state = {"stage": None, "message": ""}

    def progress(stage, current, total, message=""):
        if stage not in STEPS:
            return
        if stage != state["stage"]:
            print(STEPS[stage], flush=True)
            state.update(stage=stage, message="")
        if message and message != state["message"]:
            # “3/20”这种计数只在终端里原地刷新，写进日志文件时略过
            counting = "/" in message and current < total
            if counting and not sys.stdout.isatty():
                return
            print(f"\r      {message:<60}", end="" if counting else "\n", flush=True)
            state["message"] = message

    return progress


def main():
    parser = argparse.ArgumentParser(
        description="视频链接（YouTube / B站 / TED 等）→ 彩色标注的双语学习 Word 文档 + AI 男声朗读。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="视频链接，或 YouTube video id / B站 BV 号")
    parser.add_argument("--outdir", default=None, help="输出目录（默认 outputs/视频标题）")
    parser.add_argument("--voice", default=core.DEFAULT_VOICE, help="Edge TTS 男声名称")
    parser.add_argument("--rate", default=core.DEFAULT_RATE, help="语速调整，如 -6%% / +0%%")
    parser.add_argument("--pitch", default=core.DEFAULT_PITCH, help="音调调整，如 +2Hz / -2Hz")
    parser.add_argument("--target-lang", default=core.DEFAULT_TARGET_LANG, help="翻译目标语言")
    parser.add_argument("--level", choices=lexicon.WORD_LEVELS, default=core.DEFAULT_LEVEL,
                        help="从哪个级别的单词开始标注")
    parser.add_argument("--engine", choices=("auto", "local", "google"), default="auto",
                        help="翻译引擎：auto 优先用离线模型，没有就用 Google；local 只用离线模型（没有会自动下载）")
    parser.add_argument("--asr", action="store_true", help="忽略字幕，用语音识别重新听写")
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
            level=args.level,
            engine=args.engine,
            force_asr=args.asr,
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

    study = result["study"]
    print("\n完成！")
    print(f"  标题：{study['title']}")
    print(f"  段落：{result['paragraph_count']} 段，关键词：{result['keyword_count']} 个")
    if study["translated_by"]:
        print(f"  译文：{'、'.join(study['translated_by'])}")
    print(f"  Word 文档：{result['docx_path']}")
    if result.get("audio_path"):
        used = f"（嗓音：{study['voice']}）" if study["voice"] else ""
        print(f"  朗读音频：{result['audio_path']} {used}")
    else:
        print("  朗读音频：未生成")
    for notice in study["notices"]:
        print(f"  注意：{notice}")
    missing = core.untranslated(study)
    if missing:
        print(f"  注意：有 {missing} 句还没有译文，多半是连不上 Google 翻译或被限流。可以加 --engine local 用离线翻译。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(130)
