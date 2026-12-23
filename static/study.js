"use strict";

const $ = (id) => document.getElementById(id);
const STUDY_ID = document.body.dataset.study;
const API = `/api/study/${STUDY_ID}`;
const audio = $("audio");
let study = null;

const catName = (key) => { const c = study.categories.find((x) => x.key === key); return c ? c[lang] : key; };
const sentenceAt = ([p, s]) => study.paragraphs[p].sentences[s];

/* ------------------------------------------------------------------ *
 * 载入
 * ------------------------------------------------------------------ */
(async function init() {
  applyLang();
  try {
    const resp = await fetch(API);
    if (!resp.ok) throw new Error(resp.status);
    study = await resp.json();
  } catch {
    $("loadError").textContent = t("not_found");
    $("loadError").hidden = false;
    return;
  }
  study.categories.forEach((c) => document.documentElement.style.setProperty(`--hl-${c.key}`, c.color));
  document.title = study.title;
  $("title").textContent = study.title;
  $("overall").value = study.my_notes.overall;
  render();
  langListeners.push(render);
  setView(localStorage.getItem("view") || "both");
  $("sheet").hidden = false;
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  if (study.audio_pending) waitForAudio();
  if (missingCount()) checkFill();
})();

/* 朗读还在后台合成：显示进度，好了再接上，不打断阅读和正在写的笔记 */
async function waitForAudio() {
  try {
    const resp = await fetch(`/api/jobs/${STUDY_ID}`);
    const job = resp.ok ? await resp.json() : null;
    if (job?.status === "running") {
      study.audio_percent = job.stage === "audio" ? job.percent : 0;
      renderActions();
      return setTimeout(waitForAudio, 2000);
    }
    const fresh = await (await fetch(API)).json();
    study.audio_file = fresh.audio_file;
    study.notices = fresh.notices;
    fresh.paragraphs.forEach((p, i) => { study.paragraphs[i].audio = p.audio; });
  } catch { /* 服务停了：点读会改用浏览器自带的语音 */ }
  study.audio_pending = false;
  renderActions();
  renderNotices();
}

/* 还没有译文的句子：说明原因，一键补上，不用重新生成笔记 */
let fill = null;
const missingCount = () => study.paragraphs.reduce((n, p) => n + p.sentences.filter((s) => !s.zh).length, 0);

async function checkFill(engine) {
  try {
    const resp = await fetch(`${API}/translate`, engine ? {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ engine }),
    } : {});
    if (!resp.ok) throw new Error(resp.status);
    const wasRunning = fill?.status === "running" || engine;
    fill = await resp.json();
    if (fill.status === "running") setTimeout(checkFill, 1500);
    else if (wasRunning) {
      const fresh = await (await fetch(API)).json();
      fresh.paragraphs.forEach((p, i) => p.sentences.forEach((s, j) => { study.paragraphs[i].sentences[j].zh = s.zh; }));
      study.translated_by = fresh.translated_by;
      closeCard();                        // 只换中文，不重画整页：不打断正在写的笔记
      $("facts").textContent = t("facts", study);
      document.querySelectorAll("#paragraphs .text > .zh").forEach((n, i) => n.replaceChildren(...chinese(study.paragraphs[i])));
      renderNotes();
    }
  } catch {
    if (fill) fill = { ...fill, status: "error", message: t("err_network") };
  }
  renderFill();
}

function renderFill() {
  const n = missingCount(), box = $("fill");
  box.hidden = !n || !fill;
  if (box.hidden) return;
  if (fill.status === "running") {
    box.replaceChildren(
      el("p", {}, t(fill.phase === "download" ? "fill_download" : "fill_translate", fill.percent)),
      el("div", { class: "progress-track" }, el("div", { class: "progress-fill", style: `width:${fill.percent}%` })));
    return;
  }
  const { supported, installed, size } = fill.offline;
  const google = el("button", { type: "button", class: supported ? "plain" : "primary", onclick: () => checkFill("google") }, t("fill_google"));
  box.replaceChildren(...[
    el("p", {}, t("fill_why", n)),
    fill.message ? el("p", { class: "form-error" }, fill.message) : supported && !installed ? el("p", { class: "hint" }, t("fill_offline_hint")) : null,
    el("div", { class: "fill-actions" },
      supported ? el("button", { type: "button", class: "primary", onclick: () => checkFill("local") },
        installed ? t("fill_now") : t("fill_get", (size / 1e9).toFixed(2))) : null,
      google),
  ].filter(Boolean));
}

function render() {
  closeCard();
  renderFill();
  $("facts").textContent = t("facts", study);
  renderNotices();
  renderActions();
  renderPens();
  $("paragraphs").replaceChildren(...study.paragraphs.map(renderParagraph));
  renderNotes();
  renderVocab();
}

function renderNotices() {
  $("notices").replaceChildren(...study.notices.map((n) => el("p", {}, n)));
}

function renderActions() {
  const video = study.embed
    ? el("button", { type: "button", class: "plain", onclick: () => openVideo(0) }, t("open_video"))
    : null;
  $("actions").replaceChildren(...[
    el("a", { class: "primary", href: `${API}/doc`, onclick: downloadDoc }, t("download_doc")),
    study.audio_file ? el("a", { class: "plain", href: `${API}/audio?download` }, t("download_audio")) : null,
    video,
    el("a", { class: "plain", href: study.source_url, target: "_blank", rel: "noopener" }, t("open_source")),
    study.audio_pending ? el("span", { class: "pending" }, t("audio_pending", study.audio_percent || 0)) : null,
  ].filter(Boolean));
}

async function downloadDoc(e) {
  if (!dirty) return;                 // 还有没存的笔记：先存好再下载，Word 里才不会缺
  e.preventDefault();
  await saveNotes();
  location.href = `${API}/doc`;
}

/* ------------------------------------------------------------------ *
 * 荧光笔：点一下收起 / 放开某种颜色
 * ------------------------------------------------------------------ */
const penOff = new Set(JSON.parse(localStorage.getItem("penOff") || "[]"));

function renderPens() {
  const counts = {};
  Object.values(study.entries).forEach((e) => { counts[e.category] = (counts[e.category] || 0) + 1; });
  $("pens").replaceChildren(...study.categories.filter((c) => counts[c.key]).map((c) =>
    el("button", {
      type: "button", class: `pen hl-${c.key}`, "aria-pressed": String(!penOff.has(c.key)),
      onclick: (e) => {
        penOff.has(c.key) ? penOff.delete(c.key) : penOff.add(c.key);
        localStorage.setItem("penOff", JSON.stringify([...penOff]));
        e.currentTarget.setAttribute("aria-pressed", String(!penOff.has(c.key)));
        applyPens();
      },
    }, c[lang], el("span", { class: "pen-count" }, String(counts[c.key])))));
  applyPens();
}

function applyPens() {
  study.categories.forEach((c) => $("sheet").classList.toggle(`off-${c.key}`, penOff.has(c.key)));
}

/* ------------------------------------------------------------------ *
 * 正文
 * ------------------------------------------------------------------ */
function markedText(sentence) {
  const out = [];
  let at = 0;
  for (const [a, b, key] of sentence.marks) {
    out.push(sentence.en.slice(at, a));
    out.push(el("mark", { class: `hl hl-${study.entries[key].category}`, "data-key": key }, sentence.en.slice(a, b)));
    at = b;
  }
  out.push(sentence.en.slice(at));
  return out;
}

function translation(sentence) {
  return sentence.zh || el("span", { class: "missing" }, `［${t("not_translated")}］`);
}

/* 一段的中文；整段都没有译文时只说一次 */
function chinese(p) {
  return p.sentences.some((s) => s.zh) ? p.sentences.map(translation) : [el("span", { class: "missing" }, t("para_untranslated"))];
}

function timeLabel(seconds) {
  const label = clock(seconds);
  if (!study.embed || study.embed.kind === "ted") return el("span", { class: "time" }, label);
  return el("button", {
    type: "button", class: "time", title: t("play_from", label), "aria-label": t("play_from", label),
    onclick: () => openVideo(seconds),
  }, label);
}

function renderParagraph(p, i) {
  const note = study.my_notes.paragraphs[i] || "";
  const noteBox = el("textarea", {
    class: "para-note", rows: "2", "aria-label": t("para_note", i + 1), hidden: !note,
    oninput: (e) => { study.my_notes.paragraphs[i] = e.target.value; fit(e.target); touchNotes(); },
  });
  noteBox.value = note;
  if (note) requestAnimationFrame(() => fit(noteBox));

  const listen = el("button", { type: "button", class: "tool", "data-listen": i, onclick: () => togglePlay(i) }, t("listen"));
  const addNote = el("button", {
    type: "button", class: "tool",
    onclick: () => { noteBox.hidden = false; fit(noteBox); noteBox.focus(); },
  }, t("add_note"));

  return el("article", { class: "para", id: `p${i}` },
    el("div", { class: "gutter" }, timeLabel(p.start)),
    el("div", { class: "text" },
      el("p", { class: "en", lang: "en" }, p.sentences.map((s, j) => [j ? " " : "", ...markedText(s)]).flat()),
      el("p", { class: "zh", lang: study.target_lang }, chinese(p)),
      el("div", { class: "para-tools" }, listen, addNote),
      noteBox),
    el("div", { class: "margin" }, p.keywords.map((k) => marginNote(k))));
}

function marginNote(key) {
  const e = study.entries[key];
  return el("button", { type: "button", class: `gloss cat-${e.category}`, "data-key": key },
    el("span", { class: `hl hl-${e.category}`, lang: "en" }, e.key),
    e.phonetic ? el("span", { class: "ipa" }, e.phonetic) : null,
    el("span", { class: "gloss-zh" }, e.zh));
}

function fit(box) {
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + 2}px`;
}

/* 显示方式；「遮住中文」时点哪段显示哪段 */
function setView(view) {
  if (!["both", "cover", "en"].includes(view)) view = "both";
  localStorage.setItem("view", view);
  $("sheet").dataset.view = view;
  document.querySelectorAll(".zh.shown").forEach((n) => n.classList.remove("shown"));
  document.querySelectorAll("#views button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === view)));
}
$("views").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-view]");
  if (b) setView(b.dataset.view);
});
$("paragraphs").addEventListener("click", (e) => {
  const zh = e.target.closest(".zh");
  if (zh && $("sheet").dataset.view === "cover") zh.classList.toggle("shown");
});

/* ------------------------------------------------------------------ *
 * 学习笔记与词汇表
 * ------------------------------------------------------------------ */
function quote(ref) {
  const s = sentenceAt(ref);
  return el("div", { class: "quote" },
    el("a", { class: "time", href: `#p${ref[0]}` }, clock(s.start)),
    el("div", {}, el("p", { class: "en", lang: "en" }, markedText(s)), el("p", { class: "zh" }, translation(s))));
}

function renderNotes() {
  const entries = Object.values(study.entries);
  const body = [
    el("h3", {}, t("difficulty")),
    el("ul", { class: "coverage" }, study.stats.coverage.map((c) =>
      el("li", {},
        el("span", { class: `meter hl-${c.level}`, style: `--pct:${c.percent}%`, "aria-hidden": "true" }),
        el("span", {}, t("coverage", catName(c.level), c.percent))))),
  ];
  if (study.outline.length) {
    body.push(el("h3", {}, t("outline")), el("p", { class: "hint" }, t("outline_hint")), ...study.outline.map(quote));
  }
  for (const [cat, title] of [["pattern", "patterns"], ["phrase", "phrases"]]) {
    const rows = entries.filter((e) => e.category === cat && e.example);
    if (!rows.length) continue;
    body.push(el("h3", {}, t(title)), ...rows.map((e) =>
      el("div", { class: `usage cat-${cat}` },
        el("p", { class: "usage-head" }, el("span", { class: `hl hl-${cat}`, lang: "en" }, e.key), el("span", {}, e.zh)),
        ...(e.examples || [e.example]).slice(0, 2).map(quote))));
  }
  $("notesBody").replaceChildren(...body);
}

function renderVocab() {
  const all = Object.entries(study.entries).filter(([, e]) => e.category !== "pattern");
  const groups = study.categories.map((c) => {
    const rows = all.filter(([, e]) => e.category === c.key).sort((a, b) => a[1].key.localeCompare(b[1].key));
    if (!rows.length) return null;
    return el("div", { class: `vocab-group cat-${c.key}` },
      el("h3", {}, el("span", { class: `hl hl-${c.key}` }, c[lang]), el("small", {}, t("count", rows.length))),
      el("div", { class: "vocab-list" }, rows.map(([key]) => marginNote(key))));
  }).filter(Boolean);
  $("vocabBody").replaceChildren(...(groups.length ? groups : [el("p", { class: "hint" }, t("nothing_marked"))]));
}

/* ------------------------------------------------------------------ *
 * 单词卡片
 * ------------------------------------------------------------------ */
const card = $("wordCard");
let cardAnchor = null;

$("sheet").addEventListener("click", (e) => {
  const hit = e.target.closest("[data-key]");
  if (hit) { e.stopPropagation(); cardAnchor === hit ? closeCard() : openCard(hit.dataset.key, hit); }
});
document.addEventListener("click", (e) => { if (!card.hidden && !card.contains(e.target)) closeCard(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !card.hidden) { const a = cardAnchor; closeCard(); a?.focus?.(); } });
window.addEventListener("resize", closeCard);

function closeCard() { card.hidden = true; cardAnchor = null; }

function openCard(key, anchor) {
  const e = study.entries[key];
  const isPattern = e.category === "pattern";
  const example = e.example && sentenceAt(e.example);
  const keep = el("button", { type: "button", class: "plain", onclick: () => { keepEntry(e, example); keep.textContent = t("kept"); keep.disabled = true; } }, t("keep"));
  card.replaceChildren(...[
    el("p", { class: "card-head" },
      el("span", { class: `hl hl-${e.category}`, lang: "en" }, e.key),
      e.phonetic ? el("span", { class: "ipa" }, e.phonetic) : null,
      el("span", { class: "card-cat" }, catName(e.category))),
    el("p", { class: "card-zh" }, e.zh),
    e.en ? el("p", { class: "card-en", lang: "en" }, e.en) : null,
    e.synonyms.length ? el("p", { class: "card-syn" }, `${t("synonyms")}  `, el("span", { lang: "en" }, e.synonyms.join(", "))) : null,
    example ? el("div", { class: "card-example" }, el("p", { class: "en", lang: "en" }, markedText(example)), el("p", { class: "zh" }, translation(example))) : null,
    e.count > 1 ? el("p", { class: "hint" }, t("seen", e.count)) : null,
    el("div", { class: "card-actions" },
      isPattern ? null : el("button", { type: "button", class: "plain", onclick: () => speak(e.key) }, t("speak_word")),
      keep),
  ].filter(Boolean));
  card.hidden = false;
  cardAnchor = anchor;

  const r = anchor.getClientRects()[0], w = card.offsetWidth, h = card.offsetHeight;
  const left = Math.min(Math.max(12, r.left), document.documentElement.clientWidth - w - 12);
  const below = r.bottom + 8, above = r.top - h - 8;
  card.style.left = `${left + scrollX}px`;
  card.style.top = `${(below + h > innerHeight && above > 0 ? above : below) + scrollY}px`;
}

function keepEntry(e, example) {
  const line = `${e.key}  ${e.zh}` + (example ? `\n${example.en}` : "");
  const box = $("overall");
  box.value = (box.value.trimEnd() ? box.value.trimEnd() + "\n\n" : "") + line + "\n";
  study.my_notes.overall = box.value;
  touchNotes();
}

/* ------------------------------------------------------------------ *
 * 朗读：优先播放生成好的 MP3 片段，没有就用浏览器自带语音
 * ------------------------------------------------------------------ */
let playing = null;       // {index, end}

function speak(text) {
  stopPlay();
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "en-US";
  u.rate = 0.9;
  speechSynthesis.speak(u);
  return u;
}

function togglePlay(i) {
  if (playing?.index === i) return stopPlay();
  stopPlay();
  const p = study.paragraphs[i];
  if (study.audio_file && p.audio) {
    if (!audio.src) audio.src = `${API}/audio`;
    playing = { index: i, end: p.audio[1] };
    audio.currentTime = p.audio[0];
    audio.play().catch(stopPlay);
  } else {
    const u = speak(p.sentences.map((s) => s.en).join(" "));
    playing = { index: i, end: Infinity };
    u.onend = () => { if (playing?.index === i) stopPlay(); };
  }
  markPlaying();
}

function stopPlay() {
  audio.pause();
  if (playing) speechSynthesis.cancel();
  playing = null;
  markPlaying();
}

function markPlaying() {
  document.querySelectorAll("[data-listen]").forEach((b) => {
    const on = playing && Number(b.dataset.listen) === playing.index;
    b.textContent = t(on ? "stop" : "listen");
    b.closest(".para").classList.toggle("playing", Boolean(on));
  });
}

audio.addEventListener("timeupdate", () => { if (playing && audio.currentTime >= playing.end) stopPlay(); });
audio.addEventListener("ended", stopPlay);

/* ------------------------------------------------------------------ *
 * 视频小窗：点了才加载，不点不会连接视频网站
 * ------------------------------------------------------------------ */
function openVideo(seconds) {
  stopPlay();
  const at = Math.floor(seconds), e = study.embed, id = encodeURIComponent(e.id);
  const frame = $("dockFrame").querySelector("iframe");
  if (frame && e.kind === "youtube") {
    frame.contentWindow.postMessage(JSON.stringify({ event: "command", func: "seekTo", args: [at, true] }), "https://www.youtube-nocookie.com");
    frame.contentWindow.postMessage(JSON.stringify({ event: "command", func: "playVideo", args: [] }), "https://www.youtube-nocookie.com");
    return;
  }
  const src = {
    youtube: `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&enablejsapi=1&start=${at}`,
    bilibili: `https://player.bilibili.com/player.html?bvid=${id}&p=${e.part || 1}&t=${at}&autoplay=1&danmaku=0`,
    ted: `https://embed.ted.com/talks/${id}`,
  }[e.kind];
  $("dockFrame").replaceChildren(el("iframe", {
    src, title: study.title, allow: "autoplay; fullscreen; encrypted-media; picture-in-picture",
    allowfullscreen: true, referrerpolicy: "strict-origin-when-cross-origin",
  }));
  $("dock").hidden = false;
}
$("dockClose").addEventListener("click", () => { $("dockFrame").replaceChildren(); $("dock").hidden = true; });

/* ------------------------------------------------------------------ *
 * 笔记自动保存
 * ------------------------------------------------------------------ */
let dirty = false, timer = null, saving = null;

$("overall").addEventListener("input", (e) => { study.my_notes.overall = e.target.value; touchNotes(); });

function touchNotes() {
  dirty = true;
  $("saveState").textContent = t("saving");
  clearTimeout(timer);
  timer = setTimeout(saveNotes, 700);
}

async function saveNotes() {
  clearTimeout(timer);
  if (saving) await saving;           // 前一次还没写完就排在后面，避免旧内容盖掉新内容
  if (!dirty) return;
  dirty = false;
  const body = JSON.stringify(study.my_notes);
  saving = fetch(`${API}/notes`, {
    method: "PUT",
    keepalive: new Blob([body]).size < 60000,     // 浏览器不允许更大的 keepalive 请求
    headers: { "Content-Type": "application/json" },
    body,
  }).then(async (r) => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).message || "");
    if (!dirty) $("saveState").textContent = t("saved");
  }).catch((err) => {
    dirty = true;
    $("saveState").textContent = err.message && !(err instanceof TypeError) ? err.message : t("save_failed");
    timer = setTimeout(saveNotes, 5000);
  });
  await saving;
  saving = null;
}

window.addEventListener("pagehide", () => { if (dirty) saveNotes(); });
