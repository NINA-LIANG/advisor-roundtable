// CR-034 互相監測：事後對帳與自動稽核紀錄。
//
// 每天把「觀察清單＋每位理專當天前三名」的收盤價、六位理專分數、兩套互評提醒記進 data/monitor.json：
//   - rota：新制輪值兩人審查（首頁模板「輪值審查」那一段，和網頁同一份程式）
//   - fixed：舊制固定配對（首頁 REVIEWER／CHECKS，和理專辦公室圓桌對話同一份）
// 過了約一週（7 天後第一個有紀錄的交易日）與約一個月（28 天後）回頭看股價，計算：
//   - 每位審查者的提醒說中率：提醒是在說「被審者的看法可能錯」，股價往被審者看法的反方向走才算說中
//   - 每位理專自己的看法說中率：看好後來漲、不看好後來跌（不好不壞不計）
//   - 對照：所有新出現的看好／不看好裡，股價往反方向走的比例（隨便反對一個看法的說中率）
//   - 外部基準（CR-036）：每個紀錄日、每檔股票的六人共識（看好人數多於不看好＝共識看好，反之共識不看好，一樣多不算），
//     算共識看好那些股票、共識不看好那些股票之後的平均報酬，和同期 0050 的報酬、這段期間股價上漲的比例放在一起比；
//     這裡每個紀錄日都算（不是只算新看法），所以連續幾天的同一檔會重複計入
// 同一則提醒（同制度、審查者、被審者、股票、類型）連續好幾天出現只算第一天；理專看法在分數區間改變時才算新看法。
// 股價用每天的收盤價，沒有還原除權息。這支程式只做監測紀錄，不改任何理專的分數或規則。
//
// 用法：node scripts/monitor_ledger.mjs                    每日更新：記今天、重算對帳
//       node scripts/monitor_ledger.mjs --fill-prices <資料夾>  一次性補價（CR-065）：資料夾放 data-history 的 YYYY-MM-DD.json 與
//         YYYY-MM-DD.universe.json，只補缺的後續收盤價，看法與提醒不動；兩份資料日不同的那天不補
//       node scripts/monitor_ledger.mjs --backfill <資料夾>  一次性補記：資料夾放 YYYY-MM-DD.json（data-history 的 tw.json），從頭重建
import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import vm from "node:vm";
import { makeContext, bucket } from "./advisor_desk.mjs";

const ROOT = new URL("..", import.meta.url);
const read = p => readFileSync(new URL(p, ROOT), "utf8");
const readJSON = (p, d) => existsSync(new URL(p, ROOT)) ? JSON.parse(read(p)) : d;
const cfg = JSON.parse(read("knowledge/action_log.zh.json"));
const OUT = "data/monitor.json";
export const KEEP_DAYS = 260, MSG_DAYS = 30, H = { w: 7, m: 28 }, BENCH = "0050";

const src = read("web/index.template.html");
const shared = src.slice(src.indexOf("// ---------- 台股資料"), src.indexOf("const TABS="));
const rotaSrc = src.slice(src.indexOf("// ---------- 輪值審查（CR-034）"), src.indexOf("// ---------- 輪值審查結束"));
export const ROTA = vm.runInNewContext(shared.replace("/*TW*/", JSON.stringify({ asof: "", dates: [], stocks: [], etfs: [] }))
  .replace("/*PROFILES*/", read("knowledge/advisors.zh.json")).replace("/*SHELF*/", read("knowledge/bookshelf.zh.json"))
  + rotaSrc + ";({rotaPairs,rotaReview,ROTA_LABEL})", {}, { timeout: 30000 });
export const { rotaPairs } = ROTA;

const r1 = x => Math.round(x * 10) / 10;
const addDays = (d, n) => { const t = new Date(d + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };

// 一天的紀錄：px 收盤、s 六人分數（照 keys 順序）、f 當天「新出現」的提醒 [制度, 審查者, 被審者, 代號, 類型, 文字]
// last：前一個紀錄日全部提醒的鍵（制度|審查者|被審者|代號|類型），連續出現的提醒只記第一天；回傳的 all 是今天全部提醒的鍵
export function dayEntry(tw, last = [], macro = cfg.macro) {
  const ctx = makeContext(tw, macro), keys = ctx.keys, nm = k => ctx.nameOf(k);
  const pool = [...new Set([...cfg.watchlist.filter(c => ctx.byCode[c]), ...keys.flatMap(k => ctx.top(k))])];
  const rota = rotaPairs(tw.asof), { REVIEWER, CHECKS } = ctx.E;
  const px = {}, s = {}, f = [], audit = { d: tw.asof, n: 0, strong: 0, weak: 0, esc: [] };
  for (const c of pool) {
    const R = ctx.R(c), d = ctx.withMacro(ctx.byCode[c]);
    if (!(ctx.price(c) > 0)) continue;
    px[c] = ctx.price(c);
    s[c] = keys.map(k => Number.isFinite(R[k]?.s) ? r1(R[k].s) : null);
    // 新制：輪值兩人
    const rv = ROTA.rotaReview(R, d, rota.pairs, nm);
    rv.forEach(r => r.flags.forEach(x => f.push(["rota", x.by, r.on, c, x.kind, x.msg])));
    // 舊制：固定配對（和首頁改版前相同：專屬檢查，沒有時看方向是否差 2 分以上）
    for (const k of keys) {
      const by = REVIEWER[k];
      if (!Number.isFinite(R[k]?.s) || !Number.isFinite(R[by]?.s)) continue;
      const m = CHECKS[k](R, d);
      // 舊制只拿來對照說中率，網頁不顯示文字，所以不存提醒內容
      if (m) f.push(["fixed", by, k, c, "lens"]);
      else if (Math.abs(R[k].s - R[by].s) >= 2) f.push(["fixed", by, k, c, "dir"]);
    }
    audit.n++;
    const st = rv.filter(r => r.level === "strong").length, wk = rv.filter(r => r.level === "weak").length;
    audit.strong += st; audit.weak += wk;
    if (st || rv.filter(r => r.flags.length).length >= 2) audit.esc.push({ c, n: ctx.stockName(c), k: st });
  }
  const seen = new Set(last), all = f.map(x => x.slice(0, 5).join("|"));
  audit.esc.sort((x, y) => y.k - x.k || x.c.localeCompare(y.c));
  return { d: tw.asof, rota: { week: rota.week, from: rota.from, pairs: rota.pairs }, keys, px, s,
           f: f.filter((x, j) => !seen.has(all[j])), audit, all: [...new Set(all)] };
}

// CR-065：前 PRICE_DAYS 天紀錄過、今天沒進觀察範圍的股票，也記下今天的收盤價（只補價格，不算看法）。
// 原本只記當天的觀察範圍，掉出去的股票就查不到後續股價，整筆不算，看好的平均報酬因此偏掉
export const PRICE_DAYS = 45;
export function fillPrices(days, i, price) {
  const day = days[i], from = addDays(day.d, -PRICE_DAYS);
  let n = 0;
  for (const old of days.slice(0, i)) if (old.d >= from) for (const c in old.s) {
    const p = day.px[c] > 0 ? null : price(c);
    if (p > 0) { day.px[c] = p; n++; }
  }
  return n;
}

// 找 d 之後至少 n 天的第一個紀錄日
function laterDay(days, i, n) {
  const target = addDays(days[i].d, n);
  for (let j = i + 1; j < days.length; j++) if (days[j].d >= target) return days[j];
  return null;
}

export function evaluate(days, keys) {
  const z = () => ({ w: [0, 0], m: [0, 0] });
  const reviewers = Object.fromEntries(keys.map(k => [k, z()])), advisors = Object.fromEntries(keys.map(k => [k, z()]));
  const modes = { fixed: z(), rota: z() }, base = z(), recent = [];
  // 外部基準：[報酬加總, 筆數]；up 是 [上漲筆數, 筆數]
  const zb = () => ({ bull: [0, 0], bear: [0, 0], etf: [0, 0], up: [0, 0] }), bsum = { w: zb(), m: zb() };
  let checked = 0;
  const add = (box, h, hit) => { box[h][1]++; if (hit) box[h][0]++; };
  days.forEach((day, i) => {
    const prev = days[i - 1];
    const later = { w: laterDay(days, i, H.w), m: laterDay(days, i, H.m) };
    const ret = (c, h) => { const L = later[h]; return L && L.px[c] > 0 && day.px[c] > 0 ? L.px[c] / day.px[c] - 1 : null; };
    const ki = Object.fromEntries((day.keys || keys).map((k, j) => [k, j]));
    // 理專看法：分數區間改變（或第一次出現）才算新看法
    for (const c in day.s) keys.forEach(k => {
      const sc = day.s[c][ki[k]], b = Number.isFinite(sc) ? bucket(sc) : 0;
      if (!b) return;
      const pb = prev?.s?.[c] ? bucket(prev.s[c][ki[k]] ?? 0) : null;
      if (pb === b) return;
      for (const h of ["w", "m"]) { const r = ret(c, h); if (r == null || r === 0) continue;
        add(advisors[k], h, Math.sign(r) === b); add(base, h, Math.sign(r) === -b); }
    });
    // 外部基準（CR-036）：共識組的平均報酬、0050 同期報酬、上漲比例
    for (const h of ["w", "m"]) {
      const e = ret(BENCH, h);
      if (e != null) { bsum[h].etf[0] += e; bsum[h].etf[1]++; }
      for (const c in day.s) {
        const r = ret(c, h); if (r == null) continue;
        bsum[h].up[1]++; if (r > 0) bsum[h].up[0]++;
        const bs = keys.map(k => { const sc = day.s[c][ki[k]]; return Number.isFinite(sc) ? bucket(sc) : 0; });
        const cons = Math.sign(bs.filter(b => b > 0).length - bs.filter(b => b < 0).length);
        if (cons) { const g = cons > 0 ? "bull" : "bear"; bsum[h][g][0] += r; bsum[h][g][1]++; }
      }
    }
    // 提醒：說中＝股價往被審者看法的反方向走
    for (const x of day.f) {
      const [mode, by, on, c, kind, msg] = x, sc = day.s[c]?.[ki[on]], b = Number.isFinite(sc) ? bucket(sc) : 0;
      const isNew = true;  // dayEntry 只記新出現的提醒
      const rw = ret(c, "w"), rm = ret(c, "m");
      if (isNew && b) for (const [h, r] of [["w", rw], ["m", rm]]) {
        if (r == null || r === 0) continue;
        const hit = Math.sign(r) === -b;
        add(modes[mode], h, hit);
        if (mode === "rota") { add(reviewers[by], h, hit); if (h === "w") checked++; }
      }
      if (mode === "rota" && isNew && msg) recent.push({ d: day.d, c, mode, by, on, kind, msg,
        w: rw == null ? null : Math.round(rw * 10000) / 10000, m: rm == null ? null : Math.round(rm * 10000) / 10000,
        hit_w: rw == null || !b ? null : Math.sign(rw) === -b });
    }
  });
  recent.sort((a, b) => b.d.localeCompare(a.d));
  // 平均報酬以百分比、四捨五入到小數兩位；[平均, 筆數]，沒有資料時平均是 null
  const avgPct = ([t, n]) => [n ? Math.round(t / n * 10000) / 100 : null, n];
  const bench = Object.fromEntries(["w", "m"].map(h => [h, { bull: avgPct(bsum[h].bull), bear: avgPct(bsum[h].bear),
    etf: avgPct(bsum[h].etf), up: bsum[h].up }]));
  bench.code = BENCH;
  return { scores: { from: days[0]?.d || null, days: days.length, checked, reviewers, advisors, modes, base, bench }, recent: recent.slice(0, 80) };
}

export function build(days, keys, flagsByDay) {
  days = days.slice(-KEEP_DAYS);
  // 舊日子的提醒文字刪掉，只留判斷要用的欄位，檔案才不會一直變大
  const cut = days.length > MSG_DAYS ? days[days.length - MSG_DAYS].d : "";
  days.forEach(d => { delete d.all; if (d.d < cut) d.f = d.f.map(x => x.slice(0, 5)); });
  const { scores, recent } = evaluate(days, keys);
  const cc = readJSON("data/crosscheck.json", null);
  const last = days.at(-1);
  return {
    _note: "CR-034 互相監測的每日稽核紀錄與事後對帳（scripts/monitor_ledger.mjs 產生，請勿手改）。只做監測，不影響理專分數。",
    asof: last?.d || null, watch: cfg.watchlist.length, horizons: H, rota: last?.rota || null,
    data_check: cc && { asof: cc.asof, checked: cc.checked || 0, mismatches: (cc.mismatches || []).length, skipped: cc.skipped || null },
    scores, recent, audit: days.slice(-10).reverse().map(d => d.audit),
    flags_by_day: flagsByDay, days,
  };
}

function main() {
  const i = process.argv.indexOf("--backfill");
  const tw = JSON.parse(read("data/tw.json"));
  let days = [], fb = {};
  const j = process.argv.indexOf("--fill-prices");
  if (j > 0) {
    const dir = process.argv[j + 1], old = readJSON(OUT, null), load = f => JSON.parse(readFileSync(`${dir}/${f}`, "utf8"));
    old.days.forEach((day, k) => {
      if (!existsSync(`${dir}/${day.d}.json`)) return console.log(`warn  ${day.d} 沒有快照，不補`);
      const u = load(`${day.d}.universe.json`), ctx = makeContext(load(`${day.d}.json`), cfg.macro, u);
      console.log(`ok  ${day.d} 補 ${fillPrices(old.days, k, ctx.price)} 檔${u.asof === day.d ? "" : `（全部上市櫃清單是 ${u.asof} 的，只能用成交值名單）`}`);
    });
    writeFileSync(new URL(OUT, ROOT), JSON.stringify(build(old.days, old.days.at(-1).keys, old.flags_by_day)));
    return;
  }
  if (i > 0) {
    const dir = process.argv[i + 1];
    const files = readdirSync(dir).filter(f => /^\d{4}-\d{2}-\d{2}\.json$/.test(f) && f.slice(0, 10) !== tw.asof).sort();
    let last = [];
    for (const f of files) {
      const t = JSON.parse(readFileSync(`${dir}/${f}`, "utf8"));
      if (t.asof !== f.slice(0, 10)) throw new Error(`${f} 的資料日是 ${t.asof}`);
      const e = dayEntry(t, last); last = e.all; fb = { [e.d]: e.all }; days.push({ ...e, b: 1 });
    }
  } else {
    const old = readJSON(OUT, { days: [] });
    days = (old.days || []).filter(d => d.d < tw.asof);
    fb = old.flags_by_day || {};
  }
  // 連續出現的提醒只記第一天：拿今天以前最近一個紀錄日的全部提醒來比（同一天重跑也不會重複）
  const prevDay = Object.keys(fb).filter(d => d < tw.asof).sort().at(-1);
  const e = dayEntry(tw, prevDay ? fb[prevDay] : []);
  days.push(e);
  days.sort((a, b) => a.d.localeCompare(b.d));
  fillPrices(days, days.length - 1, makeContext(tw, cfg.macro, readJSON("data/universe.json", null)).price);
  const out = build(days, e.keys, Object.fromEntries([[prevDay, fb[prevDay]], [e.d, e.all]].filter(([d, v]) => d && v)));
  writeFileSync(new URL(OUT, ROOT), JSON.stringify(out));
  const s = out.scores;
  console.log(`ok  data/monitor.json：${s.days} 天（${s.from}～${out.asof}），今天 ${e.audit.n} 檔、強警示 ${e.audit.strong}、新提醒 ${e.f.length} 則、已驗證提醒 ${s.checked} 則`);
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) main();
