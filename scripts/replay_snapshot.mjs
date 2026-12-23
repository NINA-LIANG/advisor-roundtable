// 重跑首頁匯出的快照（CR-057）：用快照裡的輸入值與假設，拿目前這版規則再算一次，確認分數相同。
// 用法：node scripts/replay_snapshot.mjs 快照.json
// 結束碼：0 分數全部相同；1 有分數不同（快照被改過）；3 規則版本不同，要先切換到匯出當時的版本再比
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { ENGINE_SHA } from "./advisor_engine.mjs";

const read = f => readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
if (!process.argv[2]) { console.error("用法：node scripts/replay_snapshot.mjs 快照.json"); process.exit(2) }
const snap = JSON.parse(readFileSync(process.argv[2], "utf8"));
if (snap.schema !== "advisor-snapshot/1") { console.error(`✗ 不認得的快照格式：${snap.schema}`); process.exit(2) }
if (snap.versions.engine_sha !== ENGINE_SHA) {
  console.error(`✗ 規則版本不同：快照 ${snap.versions.engine_sha}，目前 ${ENGINE_SHA}。\n  請用 git log -- web/index.template.html 找到 ${snap.asof} 當時的版本，切換過去再重跑。`);
  process.exit(3);
}
const src = read("web/index.template.html"), cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b, src.indexOf(a)));
const st = snap.inputs, etf = st.i === "ETF";
const tw = { asof: snap.asof, dates: snap.dates, stocks: etf ? [] : [st], etfs: etf ? [st] : [],
             ind_pe: snap.bench.ind_pe ? { [st.i]: snap.bench.ind_pe } : {}, mkt_pe: snap.bench.mkt_pe };
// view 與 runA（欄位裁切、槓桿型 ETF 上限）也從首頁切出來，不另寫一份
const code = cut("// ---------- 台股資料", "const TABS=").replace("/*TW*/", () => JSON.stringify(tw))
  .replace("/*PROFILES*/", () => read("knowledge/advisors.zh.json")).replace("/*SHELF*/", () => read("knowledge/bookshelf.zh.json"))
  + cut("const view=(a,d)=>", "let uni=") + ";Object.fromEntries(ADVISORS.map(a=>[a.key,runA(a,D).s]))";
const { light, rate, pmi } = snap.macro;
const now = vm.runInNewContext(code, { D: { ...st, light, rate, pmi } }, { timeout: 10000 });
let bad = 0;
for (const a of snap.advisors) {
  const same = now[a.advisor] === a.conclusion.score;
  bad += !same;
  console.log(`${same ? "ok  " : "FAIL"} ${a.name}　快照 ${a.conclusion.score}，重算 ${now[a.advisor]}`);
}
if (snap.advisors.length !== Object.keys(now).length) bad++;
console.log(bad ? `✗ ${st.c} ${st.n}（${snap.asof}）有 ${bad} 項不同` : `ok  ${st.c} ${st.n}（${snap.asof}）六位理專的分數都相同`);
process.exit(bad ? 1 : 0);
