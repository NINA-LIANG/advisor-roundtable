// 從 web/workbench.html 取出引擎，跑頁面內建的驗收案例，並用隨機輸入找出稽核沒擋住的報告。
// 用法：node tests/workbench_run.mjs；輸出 JSON 給 tests/test_workbench.py。
import fs from "node:fs";
import vm from "node:vm";
const html = fs.readFileSync(new URL("../web/workbench.html", import.meta.url), "utf8");
const pick = id => html.match(new RegExp(`<script[^>]*id="${id}"[^>]*>([\\s\\S]*?)</script>`))[1];
vm.runInThisContext(pick("engine"), { filename: "workbench-engine.js" });
const crisis = JSON.parse(pick("crisis-data"));
const cases = (await WB.runCases(crisis)).map(({ id, ok, note }) => ({ id, ok, note }));

let seed = 20261223;
const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const bad = [];
let done = 0;
for (let i = 0; i < 300; i++) {
  const inputs = {};
  for (const p of WB.P) if (!p.id.startsWith("w_") && rnd() < 0.5) inputs[p.id] = p.type === "select" ? p.options[Math.floor(rnd() * p.options.length)] : String(+(p.min + rnd() * (p.max - p.min)).toFixed(2));
  const r = await WB.run({ inputs, question: "", crisis, regChecked: {}, mode: "rule" });
  if (r.status === "invalid") continue;
  done++;
  const text = r.status === "ok" ? WB.toMarkdown(r.report) : "";
  if (r.status !== "ok" || /undefined|NaN|Infinity|\{\{/.test(text)) bad.push({ i, status: r.status, inputs });
}
console.log(JSON.stringify({ cases, random: { done, bad: bad.slice(0, 3) }, defaults: Object.fromEntries(WB.P.map(p => [p.id, p.def ?? p.value ?? null])), kyc: WB.PMAP.kyc.options, regs: Object.values(WB.REGS).map(r => ({ url: r.url, status: r.status ?? null, year: r.year })), disclaimer: WB.DISCLAIMER }));
