<div align="center">

# 🎧📖 English Study Assistant · 英语学习助手

**Paste a YouTube link → get a beautifully formatted English‑learning Word document + natural AI male‑voice narration. One click, ready to download.**

**粘贴一个 YouTube 链接 → 一键生成排版精美的英语学习 Word 文档 ＋ 自然男声 AI 朗读，直接下载。**

<br/>

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![Edge TTS](https://img.shields.io/badge/Voice-Edge%20TTS-0078D4?logo=microsoftedge&logoColor=white)
![No API Key](https://img.shields.io/badge/API%20Key-Not%20Required-2ea44f)
![License](https://img.shields.io/badge/License-MIT-blue)

</div>

---

## ✨ Features · 功能亮点

| | English | 中文 |
|---|---|---|
| 📝 | Fetches English subtitles from any YouTube video | 自动抓取任意 YouTube 视频的英文字幕 |
| 🧩 | Groups them into clean, readable paragraphs | 合并为便于阅读的段落 |
| 🌏 | Paragraph‑by‑paragraph Chinese translation (free Google Translate) | 逐段中文翻译（免费 Google 翻译） |
| 🔑 | Keyword breakdown: meaning · IPA · part of speech · definition · example · synonyms | 关键词讲解：中文意思 · 音标 · 词性 · 英文释义 · 例句 · 近义词 |
| 📄 | Generates a polished Word document with a vocabulary summary | 生成排版精美、含生词总表的 Word 文档 |
| 🔊 | Natural AI **male voice** narration via Edge TTS (adjustable rate & pitch) | 自然 AI **男声**朗读（Edge TTS，语速/音调可调） |
| 🌐 | Bilingual web UI with one‑click 中 / EN switch and live progress bar | 中英双语网页，一键切换语言 + 实时进度条 |
| 🆓 | **No API key required** — free translation, dictionary & voice services | **无需任何 API Key** —— 全部使用免费服务 |

---

## 🔧 How It Works · 处理流程

```mermaid
flowchart LR
    A["🔗 YouTube URL"] --> B["📥 Fetch subtitles<br/>youtube-transcript-api → yt-dlp"]
    B --> C["🧩 Merge into<br/>paragraphs"]
    C --> D["🌏 Translate<br/>(zh-CN)"]
    C --> E["🔑 Enrich keywords<br/>Dictionary API"]
    D --> F["📄 Word document<br/>python-docx"]
    E --> F
    C --> G["🔊 AI narration<br/>Edge TTS (.mp3)"]
    F --> H["⬇️ Download"]
    G --> H
```

---

## 🚀 Quick Start · 快速开始

### 1. Install dependencies · 安装依赖

```bash
pip install -r requirements.txt
```

### 2. Run the web app · 启动网页版

```bash
python app.py
```

Then open **http://127.0.0.1:5000** in your browser, paste a YouTube link, and click **Generate**.

然后浏览器打开 **http://127.0.0.1:5000**，粘贴 YouTube 链接，点击「开始生成」即可。

---

## 💻 Command‑Line Usage · 命令行用法

Prefer the terminal? The CLI shares the same core pipeline as the web app.

更喜欢命令行？CLI 与网页版共用同一套核心处理流程。

```bash
# Generate from a specific video · 指定视频生成
python "get_subtitle&translate.py" --url "https://www.youtube.com/watch?v=kKiLddHMmFI"

# Pick a different male voice · 更换男声
python "get_subtitle&translate.py" --voice en-US-BrianMultilingualNeural

# Fine‑tune speech · 微调语音
python "get_subtitle&translate.py" --rate "-6%" --pitch "+2Hz"

# Word only, no audio · 只生成 Word
python "get_subtitle&translate.py" --no-audio

# List available English male voices · 列出可用英文男声
python "get_subtitle&translate.py" --list-voices
```

<details>
<summary><b>All options · 全部参数</b></summary>

| Option | Description · 说明 |
|---|---|
| `--url` | YouTube link or video id · YouTube 链接或视频 ID |
| `--outdir` | Output directory · 输出目录 |
| `--voice` | Edge TTS male voice name · Edge TTS 男声名称 |
| `--rate` | Speech rate, e.g. `-6%` / `+0%` · 语速调整 |
| `--pitch` | Pitch, e.g. `+2Hz` / `-2Hz` · 音调调整 |
| `--target-lang` | Translation target language · 翻译目标语言 |
| `--max-keywords` | Max keywords per paragraph · 每段最多关键词数 |
| `--max-paragraphs` | Preview only first N paragraphs (0 = all) · 仅预览前 N 段 |
| `--offline-tts` | Use local system voice (Windows SAPI5) · 本机离线男声 |
| `--no-audio` | Skip narration · 不生成朗读音频 |
| `--no-keywords` | Skip keyword breakdown · 不生成关键词讲解 |
| `--debug` | Print debug info · 打印调试信息 |

Run `python "get_subtitle&translate.py" --help` for the full list.

</details>

---

## 🗂️ Project Structure · 项目结构

```
english-study-assistant/
├── app.py                    # Flask web server (routes, background jobs, progress)
├── core.py                   # Shared pipeline: subtitles → translate → keywords → Word + TTS
├── get_subtitle&translate.py # Command-line entry point (shares core.py)
├── requirements.txt          # Python dependencies
├── static/
│   ├── app.js                # Front-end logic + 中/EN i18n
│   └── style.css             # Styles
└── templates/
    └── index.html            # Web UI
```

---

## 🧰 Tech Stack · 技术栈

- **Backend** — [Flask](https://flask.palletsprojects.com/)
- **Subtitles** — [`youtube-transcript-api`](https://pypi.org/project/youtube-transcript-api/) with [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) fallback
- **Translation** — [`deep-translator`](https://pypi.org/project/deep-translator/) (free Google Translate)
- **Dictionary** — [dictionaryapi.dev](https://dictionaryapi.dev/) (free)
- **Documents** — [`python-docx`](https://python-docx.readthedocs.io/)
- **Text‑to‑Speech** — [`edge-tts`](https://pypi.org/project/edge-tts/) online voices · [`pyttsx3`](https://pypi.org/project/pyttsx3/) offline fallback

---

## 📌 Notes · 说明

- All external services used here are **free and require no API key**. Availability may vary by region and over time.
- 本项目所用外部服务均**免费且无需 API Key**，可用性可能因地区与时间而异。
- Subtitles must exist for the target video. Videos without English captions cannot be processed.
- 目标视频必须带有英文字幕；无字幕的视频无法处理。
- Please respect YouTube's Terms of Service and the copyright of the original content. This tool is intended for **personal language learning** only.
- 请遵守 YouTube 服务条款与原内容版权，本工具仅供**个人语言学习**使用。

---

## 📄 License · 许可证

Released under the [MIT License](LICENSE).

---

<div align="center">

Made with ❤️ for English learners · 为英语学习者用心打造

</div>
