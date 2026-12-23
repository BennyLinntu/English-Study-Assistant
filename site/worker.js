/* 下载站。静态页面由 Cloudflare 直接提供；这里只处理 /download/<文件名>：
   把 24 MB 一块的安装包依次接起来，对用户来说就是一个普通文件，支持断点续传。 */
import manifest from "./manifest.json";

const TYPES = { exe: "application/vnd.microsoft.portable-executable", dmg: "application/x-apple-diskimage", gz: "application/gzip" };

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/download/")) return env.ASSETS.fetch(request);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
    }

    const name = url.pathname.slice("/download/".length);      // 文件名只有字母、数字、点和横线，不需要解码
    const file = Object.hasOwn(manifest.files, name) ? manifest.files[name] : null;
    if (!file) {
      // 旧版本的链接：带用户去下载页拿新版
      return name.startsWith("EnglishStudy-") ? Response.redirect(new URL("/#download", url), 302) : new Response("Not found", { status: 404 });
    }

    const etag = `"${file.sha256}"`;
    const headers = new Headers({
      "Content-Type": TYPES[name.split(".").pop()] || "application/octet-stream",
      "Content-Disposition": `attachment; filename="${name}"`,
      "Accept-Ranges": "bytes",
      "Cache-Control": "public, max-age=86400, no-transform",
      "X-Content-Type-Options": "nosniff",
      ETag: etag,
    });
    if (request.headers.get("If-None-Match") === etag) return new Response(null, { status: 304, headers });

    let start = 0, end = file.size - 1, status = 200;
    const ifRange = request.headers.get("If-Range");
    const range = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get("Range") || "");
    if (range && (range[1] || range[2]) && (!ifRange || ifRange === etag)) {
      if (range[1]) {
        start = Number(range[1]);
        if (range[2]) end = Math.min(end, Number(range[2]));
      } else {
        start = Math.max(0, file.size - Number(range[2]));
      }
      if (start > end) {
        headers.set("Content-Range", `bytes */${file.size}`);
        return new Response(null, { status: 416, headers });
      }
      status = 206;
      headers.set("Content-Range", `bytes ${start}-${end}/${file.size}`);
    }
    headers.set("Content-Length", String(end - start + 1));
    if (request.method === "HEAD") return new Response(null, { status, headers });

    const { readable, writable } = new FixedLengthStream(end - start + 1);
    ctx.waitUntil(send(env, url, file, start, end, writable));
    return new Response(readable, { status, headers });
  },
};

async function send(env, url, file, start, end, writable) {
  const size = manifest.chunkSize;
  try {
    for (let i = Math.floor(start / size); i * size <= end; i++) {
      const part = await env.ASSETS.fetch(new URL(`/chunks/${file.sha256.slice(0, 16)}/${i}.bin`, url));
      if (!part.ok) throw new Error(`chunk ${i}: ${part.status}`);
      const from = Math.max(0, start - i * size), to = Math.min(size, end + 1 - i * size);
      const whole = from === 0 && to === Math.min(size, file.size - i * size);
      await (whole ? part.body : part.body.pipeThrough(slice(from, to))).pipeTo(writable, { preventClose: true });
    }
    await writable.close();
  } catch (error) {
    console.error("download stopped:", error.message);
    await writable.abort(error).catch(() => {});
  }
}

/* 只留下 [from, to) 之间的字节，用于断点续传的首尾两块 */
function slice(from, to) {
  let at = 0;
  return new TransformStream({
    transform(bytes, controller) {
      const a = Math.max(0, from - at), b = Math.min(bytes.length, to - at);
      at += bytes.length;
      if (b > a) controller.enqueue(bytes.subarray(a, b));
    },
  });
}
