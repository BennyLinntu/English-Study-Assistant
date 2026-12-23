"use strict";

const $ = (id) => document.getElementById(id);
const JOB_KEY = "currentJob";
let recent = [];
let lastJob = null;

/* 记住上次的选择 */
const REMEMBER = ["level", "voice", "engine"];
REMEMBER.forEach((id) => {
  const saved = localStorage.getItem("opt_" + id);
  if (saved && [...$(id).options].some((o) => o.value === saved)) $(id).value = saved;
  $(id).addEventListener("change", () => localStorage.setItem("opt_" + id, $(id).value));
});

$("genForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = $("url").value.trim();
  if (!url) { showError(t("err_empty")); $("url").focus(); return; }
  setBusy(true);
  showProgress({ stage: "queued", percent: 0, message: "" });
  try {
    const resp = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        level: $("level").value,
        voice: $("voice").value,
        engine: $("engine").value,
        max_paragraphs: parseInt($("maxParagraphs").value || "0", 10),
        make_audio: $("makeAudio").checked,
        make_keywords: $("makeKeywords").checked,
        force_asr: $("forceAsr").checked,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) return fail(data.message);
    sessionStorage.setItem(JOB_KEY, data.job_id);
    poll(data.job_id);
  } catch {
    fail(t("err_network"));
  }
});

async function poll(jobId, misses = 0) {
  let job;
  try {
    const resp = await fetch(`/api/jobs/${jobId}`);
    if (resp.status === 404) return fail(t("err_lost"));
    job = await resp.json();
  } catch {
    if (misses >= 5) return fail(t("err_network"));
    return setTimeout(() => poll(jobId, misses + 1), 2000);
  }
  if (job.status === "done" || job.ready) {      // 笔记好了就打开，朗读在后台继续合成
    sessionStorage.removeItem(JOB_KEY);
    showProgress(job);
    location.href = `/study/${jobId}`;
  } else if (job.status === "error") {
    fail(job.message);
  } else {
    showProgress(job);
    setTimeout(() => poll(jobId), 1000);
  }
}

function setBusy(busy) {
  $("genBtn").disabled = busy;
  $("progress").hidden = !busy;
  if (busy) {
    $("formError").hidden = true;
    $("progress").scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
}

function fail(message) {
  sessionStorage.removeItem(JOB_KEY);
  setBusy(false);
  showError(message);
}

function showError(message) {
  $("formError").textContent = message;
  $("formError").hidden = false;
}

function showProgress(job) {
  lastJob = job;
  $("stageLabel").textContent = t("stage_" + job.stage);
  $("percentLabel").textContent = `${job.percent}%`;
  $("progressFill").style.width = `${job.percent}%`;
  $("progressDetail").textContent = lang === "zh" ? job.message || "" : "";   // 明细由后端给出，只有中文
}

function renderRecent() {
  $("recent").hidden = !recent.length;
  $("recentList").replaceChildren(...recent.map((r) => el("li", {},
    el("a", { href: `/study/${r.id}` },
      el("span", { class: "recent-title", lang: "en" }, r.title),
      el("span", { class: "recent-meta" }, t("recent_meta", r))))));
}

/* 离线翻译：没装时说明用途并给出下载按钮，装好后就不再占地方 */
let offline = null, offlineTimer = null, sawDownload = false, googleWorks = null, googleChecks = 0;

function renderOffline() {
  if (!offline) return;
  const { supported, installed, downloading, percent, size, error } = offline;
  $("offline").hidden = !supported || (installed && !sawDownload);
  $("offlineBtn").hidden = installed || downloading;
  $("offlineTrack").hidden = !downloading;
  $("offlineFill").style.width = `${percent}%`;
  $("offlineText").textContent = installed ? t("offline_ready")
    : downloading ? t("offline_busy", percent)
    : error || t(googleWorks === false ? "offline_needed" : "offline_offer", (size / 1e9).toFixed(2));
  const urgent = googleWorks === false && !installed;
  $("offline").classList.toggle("urgent", urgent);
  if (urgent) $("genForm").before($("offline"));            // 会直接影响结果，放到输入框上面
  $("offlineText").classList.toggle("form-error", Boolean(error) && !downloading && !installed);
}

async function checkOffline() {
  clearTimeout(offlineTimer);
  try {
    const info = await (await fetch("/api/models")).json();
    offline = info.mt;
    googleWorks = info.google ?? null;
  } catch { return; }
  if (offline.downloading) { sawDownload = true; offlineTimer = setTimeout(checkOffline, 1500); }
  else if (googleWorks === null && offline.supported && !offline.installed && googleChecks++ < 15) offlineTimer = setTimeout(checkOffline, 2000);
  renderOffline();
}

$("offlineBtn").addEventListener("click", async () => {
  await fetch("/api/models/mt", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
  checkOffline();
});
checkOffline();

/* 桌面版：看看有没有新版本 */
let newVersion = "";
function renderUpdate() {
  $("update").hidden = !newVersion;
  $("update").replaceChildren(el("a", { href: document.body.dataset.site, target: "_blank", rel: "noopener" }, t("update_found", newVersion)));
}
if (document.body.dataset.desktop) {
  fetch(`${document.body.dataset.site}/version.json`, { cache: "no-store" }).then((r) => r.json()).then(({ version }) => {
    const parts = (v) => String(v).split(".").map(Number);
    const [a, b] = [parts(version), parts(document.body.dataset.desktop)];
    const diff = a.map((n, i) => n - (b[i] || 0)).find((n) => n !== 0) || 0;
    if (diff > 0) { newVersion = version; renderUpdate(); }
  }).catch(() => {});
}

langListeners.push(renderOffline, renderUpdate, renderRecent, () => { if (lastJob && !$("progress").hidden) showProgress(lastJob); });
applyLang();

fetch("/api/studies").then((r) => r.json()).then((rows) => { recent = rows; renderRecent(); }).catch(() => {});

/* 生成过程中刷新了页面：接着看进度 */
const running = sessionStorage.getItem(JOB_KEY);
if (running) { setBusy(true); poll(running); }
