<div align="center">

# 🎧📖 English Study Assistant · 英语学习助手

**Paste a video link (YouTube, Bilibili, TED and more) → bilingual study notes with colour‑coded vocabulary, your own notes at the end, a Word document and AI narration.**

**粘贴一个视频链接（YouTube、B站、TED 等）→ 双语学习笔记：重点按级别标颜色，文末写自己的笔记，可下载 Word 和 AI 男声朗读。**

<br/>

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![Edge TTS](https://img.shields.io/badge/Voice-Edge%20TTS-0078D4?logo=microsoftedge&logoColor=white)
![No API Key](https://img.shields.io/badge/API%20Key-Not%20Required-2ea44f)
![License](https://img.shields.io/badge/License-MIT-blue)

</div>

---

## ✨ Features · 功能亮点

| | English | 中文 |
|---|---|---|
| 🔗 | YouTube, Bilibili, TED, and other sites supported by yt‑dlp | 支持 YouTube、B站、TED，以及 yt‑dlp 支持的其他网站 |
| 👂 | No subtitles? The audio is transcribed locally (optional install) | 没有字幕也行：本机语音识别听写（可选安装） |
| 🌏 | Sentence‑by‑sentence translation: the site's own Chinese subtitles first, then the offline model, then Google | 逐句翻译：优先用网站自带的中文字幕，其次离线模型，最后 Google 翻译 |
| 🎨 | Words, phrases and sentence patterns highlighted in colour by level | 单词、短语、句型按级别标颜色 |
| 🧠 | Automatic study notes: difficulty, outline, patterns | 自动学习笔记：难度、内容脉络、句型 |
| ✍️ | Your own notes under any paragraph and at the end, saved automatically and included in the Word file | 每段和文末都能写自己的笔记，自动保存，并写进 Word |
| ▶️ | Click a timestamp to play the video there; listen paragraph by paragraph; hide the Chinese to test yourself | 点时间看视频对应位置、逐段点读、遮住中文自测 |
| 📄 | Word document with the same colours, vocabulary table and ruled lines for handwriting | Word 文档同样带颜色，附词汇总表和手写横线 |
| 🔊 | Natural AI male narration via Edge TTS | Edge TTS 自然男声朗读 |
| 🆓 | **No API key required** | **无需任何 API Key** |

### Colours · 颜色

| Colour · 颜色 | Meaning · 含义 |
|---|---|
| 🟩 Green · 绿 | CET‑4 · 四级 |
| 🟦 Blue · 蓝 | CET‑6 / postgraduate exam · 六级/考研 |
| 🟪 Purple · 紫 | IELTS / TOEFL · 雅思/托福 |
| 🩷 Pink · 粉 | GRE |
| ⬜ Grey · 灰 | Beyond the exam lists · 考试大纲以外的拓展词 |
| 🟨 Yellow · 黄 | Phrases · 短语 |
| 🟧 Orange · 橙 | Sentence patterns · 句型 |

---

## 🔧 How It Works · 处理流程

```mermaid
flowchart LR
    A["🔗 Video link"] --> B{"English<br/>subtitles?"}
    B -- yes --> C["🧩 Sentences and<br/>paragraphs"]
    B -- no --> W["👂 Transcribe<br/>faster-whisper"] --> C
    C --> D["🌏 Translate<br/>site's own → offline → Google"]
    D --> E["🎨 Words, phrases, patterns<br/>built-in ECDICT"]
    E --> F["🧠 Study notes"]
    F --> G["🌐 Web reader + my notes"]
    F --> H["📄 Word document"]
    C --> I["🔊 Narration<br/>Edge TTS"]
    I --> G
```

---

## 💾 Desktop App · 桌面版

**https://englishstudy.roboticsainz.com** has ready‑made packages for Windows 10/11, macOS 13+ (Apple chip and Intel) and Linux (x64 and ARM64). Nothing else needs to be installed.
**https://englishstudy.roboticsainz.com** 提供 Windows 10/11、macOS 13 以上（苹果芯片和 Intel）、Linux（x64 和 ARM64）的安装包，不用再装别的东西。

On macOS and Linux · macOS 和 Linux 也可以用命令安装：

```bash
curl -fsSL https://englishstudy.roboticsainz.com/install.sh | sh
```

---

## 🚀 Run from Source · 从源码运行

### 1. Install dependencies · 安装依赖

```bash
pip install -r requirements.txt
```

### 2. Run the web app · 启动网页版

```bash
python app.py
```

Open **http://127.0.0.1:5000**, paste a link and click **Make notes**. The notes open as soon as the text is ready; narration keeps rendering in the background.

浏览器打开 **http://127.0.0.1:5000**，粘贴链接，点「生成笔记」。文字一好就会打开笔记，朗读在后台继续合成。

### 3. Optional extras · 可选组件

**Speech recognition · 语音识别**: needed for videos without subtitles. Most Bilibili videos need it, because Bilibili hides subtitles from visitors who are not logged in. The model (about 484 MB) downloads on first use.
没有字幕的视频需要它。B站不登录就看不到字幕，所以大多数 B站视频都要用到。首次使用会下载约 484 MB 的模型。

```bash
pip install faster-whisper "av<19"
```

**Offline translation · 离线翻译**: no rate limits, and it takes the preceding sentences into account. Runs on NVIDIA, AMD and Intel graphics (Vulkan), Apple chips (Metal) or the processor alone. Get the engine, then click **Download** on the home page to fetch the 1.35 GB model.
不会被限流，翻译时还会参考上文。NVIDIA、AMD、Intel 显卡（Vulkan）和苹果芯片（Metal）都能加速，没有显卡就用处理器。先下载引擎，再在网页首页点「下载」获取 1.35 GB 的模型。

```bash
python tools/fetch_engine.py
```

**Login cookies · 登录 Cookie**: to read subtitles that need a login, export your browser cookies in Netscape format to `cookies.txt` in the project folder. Never share this file; it is git‑ignored.
想读取登录后才有的字幕，把浏览器 Cookie 以 Netscape 格式导出为项目目录下的 `cookies.txt`。这个文件等同于你的登录状态，不要发给别人（已加入 .gitignore）。

---

## 💻 Command‑Line Usage · 命令行用法

Prefer the terminal? The CLI shares the same core pipeline as the web app.

更喜欢命令行？CLI 与网页版共用同一套核心处理流程。

```bash
# Generate from a specific video · 指定视频生成
python "get_subtitle&translate.py" --url "https://www.youtube.com/watch?v=kKiLddHMmFI"

# Bilibili, only mark words from CET-6 up · B站视频，只标六级以上的词
python "get_subtitle&translate.py" --url "https://www.bilibili.com/video/BV1sJ411U7hd" --level cet6

# Ignore subtitles and transcribe the audio · 不用字幕，直接听写
python "get_subtitle&translate.py" --url "..." --asr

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
| `--url` | Video link, YouTube id or BV id · 视频链接、YouTube ID 或 BV 号 |
| `--outdir` | Output directory (default `outputs/<title>`) · 输出目录 |
| `--level` | Lowest level to highlight: `cet4` `cet6` `ielts` `gre` `ext` · 从哪个级别开始标注 |
| `--engine` | `auto` `local` `google` · 翻译引擎 |
| `--asr` | Transcribe even if subtitles exist · 忽略字幕，重新听写 |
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
├── app.py                    # Web server: jobs, reader page, notes, downloads
├── core.py                   # Pipeline shared by web and CLI, plus narration
├── sources.py                # Link → English text (subtitles or transcription)
├── textproc.py               # Captions → sentences and paragraphs
├── translator.py             # Offline model / Google translation
├── models.py                 # Downloads the speech and translation models
├── lexicon.py                # Vocabulary, phrases, patterns, colours, study notes
├── docx_export.py            # Word document
├── get_subtitle&translate.py # Command-line entry point
├── data/ecdict_lite.tsv.gz   # Built-in dictionary (trimmed ECDICT)
├── desktop.py, updater.py    # Desktop app: start, quit, keep yt-dlp current
├── packaging/                # Locked dependencies, installer script, icons
├── tools/                    # Build packages, fetch the engine, prepare a release
├── site/                     # Download site (Cloudflare Worker)
├── tests/e2e.py              # End-to-end test of an installed package
├── static/                   # common.js (中/EN text), home.js, study.js, style.css
└── templates/                # index.html, study.html
```

Notes made on the web are stored in `outputs/<id>/`; `notes.json` holds what you wrote.
网页生成的资料保存在 `outputs/<id>/`，你写的笔记在其中的 `notes.json`。

---

## 🧰 Tech Stack · 技术栈

- **Backend** — [Flask](https://flask.palletsprojects.com/)
- **Video sources** — [`youtube-transcript-api`](https://pypi.org/project/youtube-transcript-api/), [`yt-dlp`](https://github.com/yt-dlp/yt-dlp), Bilibili and TED web pages
- **Speech recognition** — [`faster-whisper`](https://github.com/SYSTRAN/faster-whisper) (optional)
- **Translation** — [Hy‑MT3‑1.8B](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) on [llama.cpp](https://github.com/ggml-org/llama.cpp) (optional) · [`deep-translator`](https://pypi.org/project/deep-translator/) (free Google Translate)
- **Dictionary** — [ECDICT](https://github.com/skywind3000/ECDICT) (MIT, built in) · synonyms from [dictionaryapi.dev](https://dictionaryapi.dev/)
- **Documents** — [`python-docx`](https://python-docx.readthedocs.io/)
- **Text‑to‑Speech** — [`edge-tts`](https://pypi.org/project/edge-tts/) online voices · [`pyttsx3`](https://pypi.org/project/pyttsx3/) offline fallback

---

## 📌 Notes · 说明

- All external services used here are **free and require no API key**. Availability may vary by region and over time.
- 本项目所用外部服务均**免费且无需 API Key**，可用性可能因地区与时间而异。
- Video sites change often. If a link that used to work fails, update yt‑dlp first: `pip install -U "yt-dlp[default]"`. YouTube audio downloads also need [Node.js](https://nodejs.org/) or [Deno](https://deno.com/).
- 视频网站经常改版。以前能用的链接突然不行了，先升级 yt‑dlp：`pip install -U "yt-dlp[default]"`。下载 YouTube 音频还需要装有 Node.js 或 Deno。
- Transcribed text can contain mistakes, especially names. Sentences that could not be translated are labelled as such.
- 听写的文字可能有错，尤其是人名。没能翻译的句子会如实标出。
- Please respect each site's Terms of Service and the copyright of the original content. This tool is intended for **personal language learning** only.
- 请遵守各网站的服务条款与原内容版权，本工具仅供**个人语言学习**使用。

---

## 📄 License · 许可证

Released under the [MIT License](LICENSE).

---

<div align="center">

Made with ❤️ for English learners · 为英语学习者用心打造

</div>
