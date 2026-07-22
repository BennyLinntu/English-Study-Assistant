"use strict";

/* ------------------------------------------------------------------ *
 * 多语言文案（中 / 英）
 * ------------------------------------------------------------------ */
const I18N = {
  zh: {
    title: "英语学习助手",
    subtitle: "粘贴 YouTube 链接，一键生成英语学习 Word 文档 ＋ 自然男声朗读，直接下载。",
    url_label: "YouTube 视频链接",
    url_placeholder: "https://www.youtube.com/watch?v=...",
    generate: "开始生成",
    advanced: "高级选项",
    voice_label: "朗读嗓音",
    preview_label: "仅预览前 N 段（0 = 全部）",
    audio_label: "生成朗读音频",
    keywords_label: "生成关键词讲解",
    done_title: "生成完成！",
    again: "再来一个",
    retry: "重试",
    tip: "免费服务：Google 翻译 · 免费词典 API · 微软 Edge 在线语音，无需 API Key。",
    download_doc: "下载 Word 文档",
    download_audio: "下载朗读音频 (MP3)",
    working: "正在生成，请稍候…",
    err_empty: "请输入 YouTube 链接",
    err_network: "网络请求失败，请检查后端是否在运行。",
    stats: (p, k) => `共 ${p} 段 · 关键词 ${k} 个`,
    stage_queued: "排队中",
    stage_resolve: "解析视频链接",
    stage_transcript: "抓取字幕",
    stage_paragraphs: "整理段落",
    stage_enrich: "翻译并讲解关键词",
    stage_audio: "合成自然男声朗读",
    stage_document: "生成 Word 文档",
    stage_done: "完成",
  },
  en: {
    title: "English Study Helper",
    subtitle: "Paste a YouTube link to instantly get a study Word document + natural narration, ready to download.",
    url_label: "YouTube video link",
    url_placeholder: "https://www.youtube.com/watch?v=...",
    generate: "Generate",
    advanced: "Advanced options",
    voice_label: "Narration voice",
    preview_label: "Preview first N paragraphs (0 = all)",
    audio_label: "Generate narration audio",
    keywords_label: "Generate keyword notes",
    done_title: "All done!",
    again: "Do another",
    retry: "Retry",
    tip: "Free services: Google Translate · Free Dictionary API · Microsoft Edge TTS. No API key needed.",
    download_doc: "Download Word document",
    download_audio: "Download narration (MP3)",
    working: "Generating, please wait…",
    err_empty: "Please enter a YouTube link",
    err_network: "Network request failed. Is the backend running?",
    stats: (p, k) => `${p} paragraphs · ${k} key words`,
    stage_queued: "Queued",
    stage_resolve: "Resolving video link",
    stage_transcript: "Fetching subtitles",
    stage_paragraphs: "Grouping paragraphs",
    stage_enrich: "Translating & explaining key words",
    stage_audio: "Synthesizing natural narration",
    stage_document: "Building Word document",
    stage_done: "Done",
  },
};

let lang = localStorage.getItem("lang") || "zh";

function t(key) {
  return (I18N[lang] && I18N[lang][key]) || (I18N.zh[key]) || key;
}

function applyLang() {
  document.documentElement.lang = lang === "zh" ? "zh" : "en";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (I18N[lang][key] !== undefined) el.textContent = I18N[lang][key];
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    const key = el.getAttribute("data-i18n-placeholder");
    if (I18N[lang][key] !== undefined) el.placeholder = I18N[lang][key];
  });
  document.querySelectorAll(".lang-switch button").forEach((b) => {
    b.classList.toggle("active", b.dataset.lang === lang);
  });
  // 如果结果/下载已经显示，刷新其文案
  refreshDynamicText();
}

/* ------------------------------------------------------------------ *
 * 元素引用
 * ------------------------------------------------------------------ */
const form = document.getElementById("genForm");
const urlInput = document.getElementById("url");
const genBtn = document.getElementById("genBtn");
const progressArea = document.getElementById("progressArea");
const progressFill = document.getElementById("progressFill");
const percentLabel = document.getElementById("percentLabel");
const stageLabel = document.getElementById("stageLabel");
const progressDetail = document.getElementById("progressDetail");
const resultArea = document.getElementById("resultArea");
const resultTitle = document.getElementById("resultTitle");
const resultStats = document.getElementById("resultStats");
const downloads = document.getElementById("downloads");
const errorArea = document.getElementById("errorArea");
const errorMsg = document.getElementById("errorMsg");

let lastResult = null; // 用于语言切换时刷新按钮文案

/* ------------------------------------------------------------------ *
 * 语言切换按钮
 * ------------------------------------------------------------------ */
document.getElementById("langSwitch").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-lang]");
  if (!btn) return;
  lang = btn.dataset.lang;
  localStorage.setItem("lang", lang);
  applyLang();
});

/* ------------------------------------------------------------------ *
 * 表单提交 → 创建任务 → 轮询进度
 * ------------------------------------------------------------------ */
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = urlInput.value.trim();
  if (!url) {
    showError(t("err_empty"));
    return;
  }

  hide(resultArea);
  hide(errorArea);
  show(progressArea);
  setProgress("queued", 0, "");
  genBtn.disabled = true;

  const payload = {
    url,
    voice: document.getElementById("voice").value,
    make_audio: document.getElementById("makeAudio").checked,
    make_keywords: document.getElementById("makeKeywords").checked,
    max_paragraphs: parseInt(document.getElementById("maxParagraphs").value || "0", 10),
  };

  let jobId;
  try {
    const resp = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.message || "bad request");
    }
    jobId = data.job_id;
  } catch (err) {
    genBtn.disabled = false;
    hide(progressArea);
    showError(err.message || t("err_network"));
    return;
  }

  pollJob(jobId);
});

async function pollJob(jobId) {
  let job;
  try {
    const resp = await fetch(`/api/jobs/${jobId}`);
    if (!resp.ok) throw new Error("status " + resp.status);
    job = await resp.json();
  } catch (err) {
    genBtn.disabled = false;
    hide(progressArea);
    showError(t("err_network"));
    return;
  }

  setProgress(job.stage, job.percent || 0, job.message || "");

  if (job.status === "done") {
    genBtn.disabled = false;
    hide(progressArea);
    showResult(job.result, jobId);
    return;
  }
  if (job.status === "error") {
    genBtn.disabled = false;
    hide(progressArea);
    showError(job.message || job.error || "unknown error");
    return;
  }
  setTimeout(() => pollJob(jobId), 1200);
}

/* ------------------------------------------------------------------ *
 * 视图辅助
 * ------------------------------------------------------------------ */
function setProgress(stage, percent, detail) {
  const key = "stage_" + (stage || "queued");
  stageLabel.textContent = I18N[lang][key] || t("working");
  percentLabel.textContent = `${percent}%`;
  progressFill.style.width = `${percent}%`;
  // detail 是后端中文描述（如标题、句数），仅在中文界面展示，避免中英混杂
  progressDetail.textContent = lang === "zh" ? (detail || "") : "";
}

function showResult(result, jobId) {
  lastResult = { result, jobId };
  resultTitle.textContent = result.title || "";
  resultStats.textContent = t("stats")(result.paragraph_count, result.keyword_count);
  renderDownloads(result, jobId);
  show(resultArea);
}

function renderDownloads(result, jobId) {
  downloads.innerHTML = "";
  (result.files || []).forEach((f) => {
    const a = document.createElement("a");
    a.className = "dl-btn " + (f.kind === "doc" ? "dl-doc" : "dl-audio");
    a.href = `/api/download/${jobId}/${f.kind}`;
    a.setAttribute("download", "");
    a.dataset.kind = f.kind;
    const ico = document.createElement("span");
    ico.className = "ico";
    ico.textContent = f.kind === "doc" ? "📄" : "🔊";
    const label = document.createElement("span");
    label.className = "dl-label";
    label.textContent = f.kind === "doc" ? t("download_doc") : t("download_audio");
    a.appendChild(ico);
    a.appendChild(label);
    downloads.appendChild(a);
  });
}

function refreshDynamicText() {
  if (lastResult) {
    resultStats.textContent = t("stats")(
      lastResult.result.paragraph_count,
      lastResult.result.keyword_count
    );
    downloads.querySelectorAll(".dl-btn").forEach((a) => {
      const label = a.querySelector(".dl-label");
      if (label) {
        label.textContent = a.dataset.kind === "doc" ? t("download_doc") : t("download_audio");
      }
    });
  }
}

function showError(msg) {
  errorMsg.textContent = msg;
  show(errorArea);
}

function show(el) { el.hidden = false; }
function hide(el) { el.hidden = true; }

document.getElementById("againBtn").addEventListener("click", resetForm);
document.getElementById("retryBtn").addEventListener("click", resetForm);
function resetForm() {
  hide(resultArea);
  hide(errorArea);
  lastResult = null;
  urlInput.focus();
}

/* 初始化 */
applyLang();
