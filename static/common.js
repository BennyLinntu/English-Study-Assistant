"use strict";

/* 中 / 英界面文案，以及两个页面共用的小工具 */
const I18N = {
  zh: {
    app_name: "英语学习助手",
    headline: "粘贴视频链接，\n得到一份划好重点的双语笔记",
    url_label: "视频链接",
    url_hint: "支持 YouTube、B站、TED 和大多数视频网站。没有字幕的视频会自动听写。",
    generate: "生成笔记",
    options: "选项",
    level_label: "从哪个级别开始标颜色",
    voice_label: "朗读嗓音",
    engine_label: "翻译方式",
    engine_auto: "自动选择",
    engine_local: "只用离线翻译",
    engine_google: "只用 Google 翻译",
    preview_label: "只处理前几段（0 为全部）",
    audio_label: "生成朗读音频",
    keywords_label: "标注单词、短语和句型",
    asr_label: "用语音识别重新听写（字幕没有标点时更准确）",
    recent: "学过的内容",
    recent_meta: (r) => `${r.platform_name}，${clock(r.duration)}，${r.entries} 个知识点${r.has_notes ? "，有笔记" : ""}`,
    err_empty: "请先粘贴一个视频链接。",
    err_network: "连不上本机程序，它可能已经退出。请重新打开程序，然后重试。",
    err_lost: "这个任务已经中断（服务可能重启过），请重新生成。",
    offline_offer: (gb) => `没有字幕译文的视频默认用 Google 翻译。下载离线翻译后，Google 连不上或限流时也能翻译（${gb} GB，只需一次）。`,
    offline_needed: (gb) => `你的网络现在用不了 Google 翻译。请先下载离线翻译（${gb} GB，只需一次），否则没有中文字幕的视频，笔记里不会有中文。`,
    offline_get: "下载离线翻译",
    offline_busy: (n) => `正在下载离线翻译 ${n}%，可以先去生成笔记`,
    offline_ready: "离线翻译已经可以用了。",
    quit: "退出",
    quit_busy: "还有笔记或朗读没生成完，现在退出会中断。确定退出吗？",
    quit_done: "程序已退出，可以关闭这个页面了。",
    update_found: (v) => `有新版本 ${v}，去下载`,
    stage_queued: "排队中",
    stage_source: "读取字幕",
    stage_translate: "翻译",
    stage_keywords: "整理单词和短语",
    stage_document: "生成 Word",
    stage_ready: "完成",
    stage_done: "完成",

    study_notes: "学习笔记",
    vocab: "词汇表",
    my_notes: "我的笔记",
    my_notes_hint: "学到了什么，还有哪里没懂，想把哪句话用起来，都写在这里。会自动保存，也会写进下载的 Word。",
    pens_label: "颜色",
    views_label: "显示方式",
    view_both: "双语",
    view_cover: "遮住中文",
    view_en: "只看英文",
    download_doc: "下载 Word",
    download_audio: "下载朗读 MP3",
    audio_pending: (n) => `朗读正在合成 ${n}%`,
    open_video: "看视频",
    close_video: "关闭视频",
    open_source: "打开原网页",
    facts: (s) => `${s.platform_name}，${clock(s.duration)}，${s.stats.words} 词` +
      (s.translated_by.length ? `，译文来自${s.translated_by.join("和")}` : ""),
    play_from: (t) => `从 ${t} 播放视频`,
    listen: "朗读",
    stop: "停止",
    add_note: "记一笔",
    para_note: (n) => `第 ${n} 段的笔记`,
    not_translated: "这句还没有译文",
    para_untranslated: "这一段还没有译文",
    fill_why: (n) => `有 ${n} 句还没有中文：你的网络连不上 Google 翻译，或被它限流了。`,
    fill_offline_hint: "离线翻译在你自己的电脑上运行，装好后所有视频都能用。",
    fill_get: (gb) => `下载离线翻译并补上中文（${gb} GB，只需一次）`,
    fill_now: "用离线翻译补上中文",
    fill_google: "再试一次 Google 翻译",
    fill_download: (n) => `正在下载离线翻译 ${n}%。可以先看英文，下好后会自动补上中文。`,
    fill_translate: (n) => `正在翻译 ${n}%`,
    reveal: "点一下显示中文",
    speak_word: "读一遍",
    synonyms: "近义词",
    seen: (n) => `全文出现 ${n} 次`,
    example: "原文例句",
    keep: "记到我的笔记",
    kept: "已记下",
    difficulty: "难度",
    coverage: (name, pct) => `掌握${name}词汇，能认识全文 ${pct}% 的词`,
    outline: "内容脉络",
    outline_hint: "自动从全文各部分摘出的代表性原句，读一遍就能回忆起大意。",
    patterns: "句型",
    phrases: "短语用法",
    count: (n) => `${n} 个`,
    nothing_marked: "这份笔记没有标注单词。想要彩色标注，请在首页的选项里勾选后重新生成。",
    saving: "正在保存…",
    saved: "已保存",
    save_failed: "没保存成功，程序可能已经退出。请重新打开程序，不要关闭这个页面，改动会自动补存。",
    not_found: "这份笔记打不开，文件可能已被删除。回到首页重新生成即可。",
  },
  en: {
    app_name: "English Study Assistant",
    headline: "Paste a video link, get bilingual notes with the key points highlighted",
    url_label: "Video link",
    url_hint: "Works with YouTube, Bilibili, TED and most video sites. Videos without subtitles are transcribed for you.",
    generate: "Make notes",
    options: "Options",
    level_label: "Highlight words from this level up",
    voice_label: "Narration voice",
    engine_label: "Translation",
    engine_auto: "Choose automatically",
    engine_local: "Offline translation only",
    engine_google: "Google Translate only",
    preview_label: "Only the first few paragraphs (0 for all)",
    audio_label: "Create narration audio",
    keywords_label: "Highlight words, phrases and patterns",
    asr_label: "Re-transcribe from audio (better when subtitles lack punctuation)",
    recent: "Your notes",
    recent_meta: (r) => `${r.platform_name}, ${clock(r.duration)}, ${r.entries} items${r.has_notes ? ", with your notes" : ""}`,
    err_empty: "Paste a video link first.",
    err_network: "Can't reach the app. It may have quit. Open it again, then retry.",
    err_lost: "This job was interrupted, possibly by a server restart. Please start it again.",
    offline_offer: (gb) => `Videos without translated subtitles use Google Translate. With offline translation installed, it also works when Google is blocked or rate-limited (${gb} GB, one time).`,
    offline_needed: (gb) => `Google Translate doesn't work on your network right now. Download offline translation first (${gb} GB, one time), or videos without Chinese subtitles will have no Chinese.`,
    offline_get: "Get offline translation",
    offline_busy: (n) => `Downloading offline translation ${n}%. You can make notes meanwhile.`,
    offline_ready: "Offline translation is ready.",
    quit: "Quit",
    quit_busy: "Notes or narration are still being made and would be interrupted. Quit anyway?",
    quit_done: "The app has quit. You can close this page.",
    update_found: (v) => `Version ${v} is available. Download it`,
    stage_queued: "Waiting",
    stage_source: "Reading subtitles",
    stage_translate: "Translating",
    stage_keywords: "Finding words and phrases",
    stage_document: "Writing the Word file",
    stage_ready: "Done",
    stage_done: "Done",

    study_notes: "Study notes",
    vocab: "Vocabulary",
    my_notes: "My notes",
    my_notes_hint: "What you learned, what is still unclear, which sentence you want to use. Saved automatically and included in the Word file.",
    pens_label: "Colours",
    views_label: "View",
    view_both: "Bilingual",
    view_cover: "Hide Chinese",
    view_en: "English only",
    download_doc: "Download Word",
    download_audio: "Download MP3",
    audio_pending: (n) => `Recording narration ${n}%`,
    open_video: "Watch video",
    close_video: "Close video",
    open_source: "Open original page",
    facts: (s) => `${s.platform_name}, ${clock(s.duration)}, ${s.stats.words} words`,
    play_from: (t) => `Play video from ${t}`,
    listen: "Listen",
    stop: "Stop",
    add_note: "Add note",
    para_note: (n) => `Note on paragraph ${n}`,
    not_translated: "Not translated yet",
    para_untranslated: "This paragraph is not translated yet",
    fill_why: (n) => `${n} sentences have no Chinese yet: Google Translate can't be reached or is limiting your network.`,
    fill_offline_hint: "Offline translation runs on your own computer and works for every video once installed.",
    fill_get: (gb) => `Get offline translation and fill them in (${gb} GB, one time)`,
    fill_now: "Fill them in with offline translation",
    fill_google: "Try Google again",
    fill_download: (n) => `Downloading offline translation ${n}%. Read the English meanwhile; the Chinese appears when it is ready.`,
    fill_translate: (n) => `Translating ${n}%`,
    reveal: "Click to show the Chinese",
    speak_word: "Say it",
    synonyms: "Synonyms",
    seen: (n) => `Appears ${n} times`,
    example: "In context",
    keep: "Add to my notes",
    kept: "Added",
    difficulty: "Difficulty",
    coverage: (name, pct) => `With ${name} vocabulary you know ${pct}% of the words`,
    outline: "Outline",
    outline_hint: "Representative sentences picked automatically from each part. Read them to recall the whole.",
    patterns: "Sentence patterns",
    phrases: "Phrases in use",
    count: (n) => `${n}`,
    nothing_marked: "Nothing is highlighted in these notes. Turn highlighting on in the options and make them again.",
    saving: "Saving…",
    saved: "Saved",
    save_failed: "Not saved. The app may have quit. Open it again and keep this page open; your changes will be saved automatically.",
    not_found: "These notes can't be opened. The files may have been deleted. Make them again from the home page.",
  },
};

let lang = localStorage.getItem("lang") === "en" ? "en" : "zh";
const langListeners = [];

function t(key, ...args) {
  const v = I18N[lang][key] ?? I18N.zh[key] ?? key;
  return typeof v === "function" ? v(...args) : v;
}

function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  const two = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

/* el("p", {class: "x", onclick: fn}, "文字", node, ...)：全部走 textContent，字幕内容不会被当成 HTML */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "i18n") { node.dataset.i18n = v; node.textContent = t(v); }
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== ""));
  return node;
}

function applyLang() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
  document.querySelectorAll("[data-i18n-label]").forEach((n) => n.setAttribute("aria-label", t(n.dataset.i18nLabel)));
  document.querySelectorAll("option[data-zh]").forEach((n) => { n.textContent = n.dataset[lang]; });
  document.querySelectorAll("#langSwitch button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === lang));
  langListeners.forEach((fn) => fn());
}

document.getElementById("langSwitch").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-lang]");
  if (!btn) return;
  lang = btn.dataset.lang;
  localStorage.setItem("lang", lang);
  applyLang();
});

/* 桌面版：页面开着就每分钟报到一次，全部关掉几小时后程序自动退出 */
if (document.body.dataset.desktop) {
  setInterval(() => fetch("/api/ping?open").catch(() => {}), 60000);
  document.getElementById("quitBtn").addEventListener("click", async () => {
    const quit = (force) => fetch("/api/quit", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ force }),
    });
    try {
      if (typeof saveNotes === "function") await saveNotes();          // 学习页：先把没存的笔记存好
      const resp = await quit(false);
      if (resp.status === 409) {
        if (!confirm(t("quit_busy"))) return;
        await quit(true);
      }
    } catch { /* 已经退出了 */ }
    document.body.replaceChildren(el("p", { class: "load-error", role: "status" }, t("quit_done")));
  });
}
