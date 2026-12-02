// CR-023 每頁專屬分享卡：從 stdin 讀 og_cards.py 的清單，用瀏覽器把每張卡截成 1200×630 的 JPG 存到 web/og/
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");   // 用 require 才找得到全域安裝的 playwright
import { readFileSync, mkdirSync } from "node:fs";

const cards = JSON.parse(readFileSync(0, "utf8"));
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const svg = readFileSync(new URL("../../web/favicon.svg", import.meta.url), "utf8");
const page = c => `<!doctype html><html lang="${c.lang === "en" ? "en" : "zh-Hant"}"><head><meta charset="utf-8">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Huninn&display=swap">
<style>
html,body{margin:0;width:1200px;height:630px;overflow:hidden}
body{background:linear-gradient(160deg,#fff7ef 0%,#ffe9ef 60%,#fff4e4 100%);color:#4a3b32;font-family:"Huninn","WenQuanYi Zen Hei",sans-serif;
  display:flex;flex-direction:column;justify-content:center;padding:0 90px;box-sizing:border-box;gap:24px;position:relative}
.logo{display:flex;align-items:center;gap:18px;font-size:32px;color:#7a675a}
.logo svg{width:64px;height:64px}
.icon{font-size:96px;line-height:1;font-family:"Noto Color Emoji"}
h1{margin:0;font-weight:400;font-size:${c.lang === "en" ? 68 : c.title.length > 12 ? 78 : 96}px;line-height:1.15;letter-spacing:.03em;max-width:15em}
p{margin:0;font-size:36px;line-height:1.5;max-width:28em;color:#5b4a3f}
.dots{position:absolute;right:70px;top:70px;display:grid;grid-template-columns:repeat(3,44px);gap:14px}
.dots i{width:44px;height:44px;border-radius:50%;display:block}
.foot{font-size:24px;color:#9a8677}
</style></head><body>
<div class="dots" aria-hidden="true"><i style="background:#f7b7c5"></i><i style="background:#ffd9a0"></i><i style="background:#c5ddb0"></i><i style="background:#b5d8f2"></i><i style="background:#d9cdf2"></i><i style="background:#f7b7c5"></i></div>
<div class="logo">${svg}${c.lang === "en" ? "Advisor Roundtable" : "理專圓桌 Advisor Roundtable"}</div>
<div class="icon">${c.icon}</div>
<h1>${esc(c.title)}</h1>
<p>${esc(c.sub)}</p>
<div class="foot">${c.lang === "en" ? "For education only · not investment advice" : "示範與教育用途・非投資建議"}</div>
</body></html>`;

mkdirSync(new URL("../../web/og/", import.meta.url), { recursive: true });
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 1200, height: 630 } });
for (const c of cards) {
  await p.setContent(page(c), { waitUntil: "networkidle" });
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({ path: new URL(`../../web/og/${c.file}.jpg`, import.meta.url).pathname, type: "jpeg", quality: 86 });
  console.log(`ok  web/og/${c.file}.jpg`);
}
await b.close();
