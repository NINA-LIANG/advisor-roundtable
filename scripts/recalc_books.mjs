// CR-056 更正六人帳戶過去的淨值：持股當天沒進「成交值超過 1 億」名單時，舊程式拿買進成本當市價。
//
// 只更正「市值」：每天的現金與持股由交易紀錄推回，交易紀錄一筆都不改；更正後的淨值寫回
//   data/advisor_books.json（nav、持股的最近收盤價 px、corrected 說明）與 data/desk.json（意見報表的帳戶概況）。
// data/archive 是當天的存檔，寫過就不改，保留原樣。
// 每天先用舊算法重算一次，和已公布的淨值不同就停下來，避免更正到別的東西；重複執行結果相同。
//
// 用法：node scripts/recalc_books.mjs <快照資料夾>
//   快照資料夾放 YYYY-MM-DD/tw.json 與 universe.json（從 data-history 分支解壓）
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { START_CASH } from "./advisor_desk.mjs";

const ROOT = new URL("..", import.meta.url);
const r2 = x => Math.round(x * 100) / 100;
// 2026-12-01 的上市櫃清單快照停在前一天（11-30），改用證交所每日收盤行情（MI_INDEX，2026-12-22 查），
// 同一份公告的其他 245 檔和當天 tw.json 完全相同
const EXTRA = { "2026-12-01": { 1416: 15.95, 1722: 36.25, 2323: 11.8, 2374: 48.15, 2491: 31.4, 4915: 45.35 } };

export function recalc(books, load, extra = EXTRA) {
  const out = JSON.parse(JSON.stringify(books)), done = books.corrected?.to || "", changes = [];
  for (const k in books.nav) {
    let cash = START_CASH;
    const pos = {}, trades = books.trades[k] || [];
    out.nav[k] = books.nav[k].map(([d, pub]) => {
      for (const t of trades.filter(t => t.d === d)) {
        const amt = r2(t.sh * t.p);
        if (t.side === "賣") { cash = r2(cash + amt - t.fee - t.tax); delete pos[t.c]; }
        else { cash = r2(cash - amt - t.fee); pos[t.c] = { sh: t.sh, cost: r2((amt + t.fee) / t.sh) }; }
      }
      const { tw, universe } = load(d), P = Object.fromEntries([...tw.stocks, ...tw.etfs].map(s => [s.c, s.p]));
      if (tw.asof !== d) throw new Error(`${d} 的快照資料日是 ${tw.asof}`);
      const U = universe?.asof === d ? Object.fromEntries([...universe.stock, ...universe.etf].map(r => [r[0], r[4]])) : {};
      const value = f => r2(cash + Object.entries(pos).reduce((s, [c, x]) => s + x.sh * f(c, x), 0));
      if (d > done && Math.abs(value((c, x) => P[c] ?? x.cost) - pub) > 0.05) throw new Error(`${k} ${d} 舊算法對不上已公布的淨值 ${pub}`);
      for (const c in pos) {
        const p = P[c] ?? extra[d]?.[c] ?? U[c];
        if (!(p > 0)) throw new Error(`${k} ${d} 找不到 ${c} 的收盤價`);
        pos[c].px = p;
      }
      const right = value((c, x) => x.px);
      if (Math.abs(right - pub) > 0.005) changes.push({ k, d, from: pub, to: right });
      return [d, right];
    });
    if (Math.abs(cash - books.state[k].cash) > 0.05) throw new Error(`${k} 現金對不上`);
    for (const c in books.state[k].pos) out.state[k].pos[c].px = pos[c].px;
  }
  const days = new Set(changes.map(x => x.d));
  const old = books.corrected;
  out.corrected = changes.length || !old
    ? { cr: "CR-056", from: old?.from || [...days].sort()[0], to: books.asof, changed: (old?.changed || 0) + changes.length } : old;
  return { books: out, changes };
}

export function fixDesk(desk, books) {
  for (const day of desk.days) for (const [k, a] of Object.entries(day.report.accounts)) {
    const nav = books.nav[k].find(x => x[0] === day.asof)?.[1];
    if (nav === undefined || nav === a.nav) continue;
    a.cash_pct = Math.round(cashOn(books.trades[k], day.asof) / nav * 1000) / 10;
    a.nav = nav;
  }
  return desk;
}
const cashOn = (trades, d) => trades.filter(t => t.d <= d).reduce((s, t) => {
  const amt = r2(t.sh * t.p);
  return r2(t.side === "賣" ? s + amt - t.fee - t.tax : s - amt - t.fee);
}, START_CASH);

function main() {
  const dir = process.argv[2];
  if (!dir) { console.error("用法：node scripts/recalc_books.mjs <快照資料夾>"); process.exit(2); }
  const J = p => existsSync(p) ? JSON.parse(readFileSync(p, "utf8")) : null, cache = {};
  const load = d => cache[d] ||= { tw: J(`${dir}/${d}/tw.json`), universe: J(`${dir}/${d}/universe.json`) };
  const bp = new URL("data/advisor_books.json", ROOT), dp = new URL("data/desk.json", ROOT);
  const { books, changes } = recalc(J(bp), load);
  writeFileSync(bp, JSON.stringify(books));
  writeFileSync(dp, JSON.stringify(fixDesk(J(dp), books)));
  for (const c of changes) console.log(`${c.k}\t${c.d}\t${c.from}\t→ ${c.to}`);
  console.log(`ok  更正 ${changes.length} 筆淨值`);
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) main();
