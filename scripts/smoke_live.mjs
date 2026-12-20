// 上線後冒煙測試：網站發佈之後，用真的瀏覽器把每一頁打開一次，確認「使用者實際看到的網站」沒有壞掉。
// CI 檢查的是程式碼；這支檢查的是發佈出去的結果（部署失敗、快取沒更新、某頁 JS 錯誤整頁空白，CI 都看不到）。
//
// 用法：node scripts/smoke_live.mjs [網址] [--asof YYYY-MM-DD]
//   網址預設為正式站；--asof 預設讀 data/tw.json 的 asof（確認線上的資料日期和 main 分支一致）
//   結果寫到 smoke_report.md；有任何一項沒過，結束碼為 1
//
// 每一頁檢查（手機 390px 與電腦 1280px 各一次）：
//   1. 打得開（HTTP 200）  2. 沒有 JS 錯誤  3. 有分頁標題  4. 有免責聲明「非投資建議」  5. 手機寬度沒有橫向跑版
// 首頁另外檢查：6. 線上資料日期和 main 分支一致  7. 六位理專的卡片或 KYC 說明有顯示出來（不是空白）
//
// CR-052 無障礙：電腦寬度時另用 axe-core 檢查 WCAG 2.0／2.1 A、AA（螢幕報讀、對比、標籤等），只列在報告裡、不影響結束碼。
// 需求者目視驗收看不到這類問題（Palmer 與 Oswal），所以交給機器先報告；要不要改、改哪些另開變更單。
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";

// 用 require 載入，雲端與本機的全域安裝（NODE_PATH）都找得到
const req = createRequire(import.meta.url);
const { chromium } = req("playwright");
// axe-core 沒裝時略過無障礙檢查（本機手動跑冒煙測試不一定有裝）
let AXE = null;
try { AXE = readFileSync(req.resolve("axe-core/axe.min.js"), "utf8"); } catch { AXE = null; }
const a11y = [];

const ROOT = new URL("..", import.meta.url);
const args = process.argv.slice(2);
const base = (args.find(a => a.startsWith("http")) || "https://nina-liang.github.io/advisor-roundtable/").replace(/\/?$/, "/");
const i = args.indexOf("--asof");
const asof = i >= 0 ? args[i + 1] : JSON.parse(readFileSync(new URL("data/tw.json", ROOT), "utf8")).asof;

// 頁面清單取自 sitemap.xml，新增頁面時會自動納入
const pages = [...readFileSync(new URL("web/sitemap.xml", ROOT), "utf8").matchAll(/<loc>[^<]*\/([^/<]*)<\/loc>/g)]
  .map(m => m[1] || "index.html");

const rows = [];
const fail = (page, view, what) => rows.push({ page, view, what });

const browser = await chromium.launch();
for (const [view, width] of [["手機", 390], ["電腦", 1280]]) {
  const ctx = await browser.newContext({ viewport: { width, height: 800 } });
  for (const p of pages) {
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    let res;
    try {
      res = await page.goto(base + (p === "index.html" ? "" : p) + `?smoke=${Date.now()}`, { waitUntil: "load", timeout: 60000 });
    } catch (e) {
      fail(p, view, `打不開：${e.message.split("\n")[0]}`);
      await page.close();
      continue;
    }
    if (!res || res.status() !== 200) fail(p, view, `HTTP ${res ? res.status() : "無回應"}`);
    await page.waitForTimeout(1500);
    for (const e of errors) fail(p, view, `JS 錯誤：${e.slice(0, 120)}`);
    if (!(await page.title()).trim()) fail(p, view, "沒有分頁標題");
    const html = await page.content();
    if (!html.includes("非投資建議")) fail(p, view, "找不到免責聲明「非投資建議」");
    if (width === 390) {
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (over > 1) fail(p, view, `橫向跑版（多出 ${over}px）`);
    }
    if (p === "index.html") {
      if (!html.includes(`"asof":"${asof}"`)) {
        const live = (html.match(/"asof":"([\d-]+)"/) || [])[1] || "找不到";
        fail(p, view, `線上資料日期 ${live}，main 分支是 ${asof}（可能還沒發佈或快取未更新）`);
      }
      const cards = await page.evaluate(() => (document.getElementById("cards")?.innerText || "").trim().length);
      if (!cards) fail(p, view, "理專卡片區是空白的");
    }
    if (AXE && width === 1280) {
      try {
        await page.addScriptTag({ content: AXE });
        const v = await page.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }))
          .violations.map(x => ({ id: x.id, impact: x.impact, help: x.help, n: x.nodes.length })));
        a11y.push({ page: p, v });
      } catch (e) {
        a11y.push({ page: p, v: null, err: e.message.split("\n")[0] });
      }
    }
    await page.close();
  }
  await ctx.close();
}
await browser.close();

const total = pages.length * 2;
const bad = new Set(rows.map(r => r.page + r.view)).size;
const lines = [
  `## 上線後冒煙測試 ${rows.length ? "❌ 有問題" : "✅ 全部通過"}`,
  "",
  `網址：${base}　資料日期應為：${asof}　檢查頁數：${pages.length} 頁 × 手機／電腦 = ${total} 次，有問題 ${bad} 次`,
  "",
];
if (rows.length) {
  lines.push("| 頁面 | 寬度 | 問題 |", "|---|---|---|", ...rows.map(r => `| ${r.page} | ${r.view} | ${r.what.replace(/\|/g, "／")} |`));
} else {
  lines.push("每一頁都打得開、沒有 JS 錯誤、有標題與免責聲明、手機不跑版；首頁資料日期正確，理專卡片有顯示。");
}
// CR-052 無障礙報告：只報告，不影響冒煙測試是否通過
lines.push("", "### 無障礙自動檢查（axe-core，WCAG 2.1 A／AA，只報告不擋發佈）", "");
if (!AXE) lines.push("這次沒有安裝 axe-core，略過。");
else {
  const all = a11y.flatMap(r => (r.v || []).map(x => ({ ...x, page: r.page })));
  const byRule = {};
  for (const x of all) (byRule[x.id] ||= { ...x, pages: 0, nodes: 0 }), byRule[x.id].pages++, byRule[x.id].nodes += x.n;
  const order = { critical: 0, serious: 1, moderate: 2, minor: 3 };
  const list = Object.values(byRule).sort((a, b) => (order[a.impact] ?? 9) - (order[b.impact] ?? 9) || b.nodes - a.nodes);
  lines.push(`檢查 ${a11y.length} 頁，發現 ${list.length} 種問題、共 ${all.reduce((t, x) => t + x.n, 0)} 處。`, "");
  if (list.length) lines.push("| 規則 | 嚴重度 | 說明 | 頁數 | 處數 |", "|---|---|---|---|---|",
    ...list.map(x => `| ${x.id} | ${x.impact || ""} | ${x.help.replace(/\|/g, "／")} | ${x.pages} | ${x.nodes} |`));
  const errs = a11y.filter(r => r.err);
  if (errs.length) lines.push("", `有 ${errs.length} 頁檢查沒跑成：${errs.map(r => r.page).join("、")}`);
  writeFileSync("a11y.json", JSON.stringify({ base, asof, pages: a11y }, null, 1));
}
writeFileSync("smoke_report.md", lines.join("\n") + "\n");
console.log(lines.join("\n"));
process.exit(rows.length ? 1 : 0);
