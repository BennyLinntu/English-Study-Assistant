"use strict";

/* 中英切换：英文写在 data-en 里，中文是页面原文 */
const nodes = [...document.querySelectorAll("[data-en]")];
nodes.forEach((n) => { n.dataset.zh = n.textContent; });
const title = { zh: document.title, en: "English Study: bilingual notes from any video link" };
let lang = localStorage.getItem("lang") || (navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en");

const words = {
  zh: { yours: "你的系统", copy: "复制", copied: "已复制", get: (os) => `下载 ${os} 版`, mac: "用终端安装，或自己下载", phone: "请在电脑上打开这个页面下载。" },
  en: { yours: "Your system", copy: "Copy", copied: "Copied", get: (os) => `Download for ${os}`, mac: "Install with Terminal, or download it yourself", phone: "Open this page on a computer to download." },
};

/* 猜一下是什么系统，把对应的下载放到最上面；猜不准也能在下面自己选 */
const ua = navigator.userAgent;
const system = /Android|iPhone|iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) ? "phone"
  : /Windows/.test(ua) ? "windows" : /Macintosh/.test(ua) ? "mac" : /Linux|X11/.test(ua) ? "linux" : "";

function show() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  document.title = title[lang];
  nodes.forEach((n) => { n.textContent = n.dataset[lang]; });
  document.querySelectorAll("#lang button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === lang));
  const main = document.getElementById("main"), note = document.getElementById("mainNote"), w = words[lang];
  if (system === "phone") note.textContent = w.phone;
  const box = document.getElementById(system);
  if (box) {
    box.classList.add("yours");
    box.querySelector("h3").dataset.yours = w.yours;
    main.textContent = w.get({ windows: "Windows", mac: "Mac", linux: "Linux" }[system]);
    const file = box.querySelector(".get");
    main.href = system === "windows" ? file.getAttribute("href") : `#${system}`;
    note.textContent = system === "windows" ? [...file.children].map((n) => n.textContent).join(lang === "zh" ? "，" : ", ") : w.mac;
  }
}

document.getElementById("lang").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  lang = b.dataset.lang;
  localStorage.setItem("lang", lang);
  show();
});

document.querySelector(".pens").addEventListener("click", (e) => {
  const b = e.target.closest("[data-pen]");
  if (!b) return;
  const off = document.getElementById("sheet").classList.toggle(`no-${b.dataset.pen}`);
  b.setAttribute("aria-pressed", String(!off));
});

document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
  const code = b.parentElement.querySelector("code");
  try {
    await navigator.clipboard.writeText(code.textContent);
    b.textContent = words[lang].copied;
    setTimeout(() => { b.textContent = words[lang].copy; }, 1600);
  } catch {
    getSelection().selectAllChildren(code);        // 不允许写剪贴板时，至少替用户选中
  }
}));

show();
