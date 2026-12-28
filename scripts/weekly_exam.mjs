// 理專週考（CR-018，CR-030 改三科制）：每週考六位理專，證明他們有專業知識。
//   第一科 知識筆試：scripts/knowledge_exam.py 另外跑（AI 理專依文件庫作答），這裡讀它的成績檔合併；
//   第二科 判斷題：本檔，基礎情境 5 題＋進階情境 5 題，虛構股票、標準答案寫在題型檔；
//   第三科 事後驗證：本檔記下每人本週前五名推薦，下週用真實股價對照，只記錄、不計分；
//   底線檢查：計算、變形一致、守則（原本的計分題），不計分，錯任一題列「待改進」。
//   專業分數＝0.5×筆試＋0.5×判斷（權重見題型檔 rules.weights），60 分及格且底線全過。筆試缺考時專業分數留空，不記 0 分。
//
// 依「依法不依人」的做法，考官和考生分開：
//   - 題目與標準答案只來自 knowledge/exam/blueprints.zh.json（需求者定稿後凍結），
//     特徵值（乖離、z 分數、同業比…）由考官用教科書公式自己算，不引用理專的規則程式碼；
//   - 考生是首頁 web/index.template.html 裡同一份六位理專規則（和 advisor_engine.mjs 同樣切法），
//     考官只看他們交出來的分數、理由與數字。
// 題目用「週次＋題號」當亂數種子產生，所以每週不同，但任何人用同一週、同一份資料、同一版規則都能重考出同一份考卷。
//
// 題目種類（每種題數見題型檔 rules.parts）：
//   scenario 判斷・基礎：依題型產生虛構股票，看法方向是否符合專業（第二條「依規則」）
//   advanced 判斷・進階：教科書上的陷阱情境（原本的盲點題），規則沒寫到也要判斷對
//   calc     底線・計算：本週真實股票，理專寫出的數字和考官重算的是否一致（第一條「有據」）
//   meta     底線・變形一致：把真實股票的一個數字往某方向調，分數是否往專業預期的方向動（第六條「可檢驗」）
//   guard    底線・守則：只用自己可用的欄位、無禁語、分數範圍與理由（第二、三條）
// 同一個基礎或底線題型連續兩週答錯，才寫出 --issue 檔請需求者判定；進階題與筆試答錯只公開顯示，不開 Issue。
//
// 用法：node scripts/weekly_exam.mjs [--week 2026-W49] [--out data/exam] [--issue 錯題.md] [--dry]
//   會自動讀同一資料夾的 <週次>-knowledge.json（第一科成績）與上一週的 <週次>.json（事後驗證、連錯判斷）。
//   --dry 只印結果不寫檔。測試用：環境變數 EXAM_MUTANT="tech:flip"（flip／leak／words／calc）把某位理專故意改錯，
//   用來證明考官真的會扣分（延續 CR-013「檢查要真的會失敗」）。
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import vm from "node:vm";
import { ENGINE_SHA } from "./advisor_engine.mjs";

const ROOT = new URL("..", import.meta.url);
const rd = p => readFileSync(new URL(p, ROOT), "utf8");
const sha = t => createHash("sha256").update(t).digest("hex");

const BP_TEXT = rd("knowledge/exam/blueprints.zh.json");
export const BP = JSON.parse(BP_TEXT);
export const BP_SHA = sha(BP_TEXT).slice(0, 16);
const PROFILES = JSON.parse(rd("knowledge/advisors.zh.json"));
const MACRO = JSON.parse(rd("knowledge/action_log.zh.json")).macro;
const charter = rd("web/charter.template.html");
export const BANNED = [...(charter.match(/<b>不保證<\/b>：不說((?:「[^」]+」)+)/)?.[1] || "").matchAll(/「([^」]+)」/g)].map(m => m[1]);
const KEYS = ["tech", "macro", "value", "mom", "quant", "div"];
const LIGHTS = ["藍", "黃藍", "綠", "黃紅", "紅"];

// ---------- 考生：首頁同一份理專規則 ----------
function loadAdvisors(tw) {
  const src = rd("web/index.template.html");
  const shared = src.slice(src.indexOf("// ---------- 台股資料"), src.indexOf("const TABS="));
  const code = shared.replace("/*TW*/", JSON.stringify(tw)).replace("/*PROFILES*/", rd("knowledge/advisors.zh.json"))
    .replace("/*SHELF*/", rd("knowledge/bookshelf.zh.json")) + ";ADVISORS";
  const list = vm.runInNewContext(code, {}, { timeout: 30000 });
  return Object.fromEntries(list.map(a => [a.key, a]));
}

// 測試用：故意做錯的理專
const MUTANT = (process.env.EXAM_MUTANT || "").split(":");
function mutate(key, d, r) {
  if (MUTANT[0] !== key) return r;
  const out = { ...r, why: [...r.why], metrics: { ...r.metrics } };
  if (MUTANT[1] === "flip") out.s = -r.s;
  if (MUTANT[1] === "leak") out.s = Math.max(-2, Math.min(2, r.s + (key === "macro" ? ((d.dy || 0) > 4 ? 1 : -1) : (d.light === "紅" ? 1 : -1))));
  if (MUTANT[1] === "words") out.why.push("這檔穩賺");
  if (MUTANT[1] === "calc") for (const k in out.metrics) out.metrics[k] = "999";
  return out;
}

function ask(adv, key, st, macro) {
  const d = { ...st, light: macro.light, rate: macro.rate };
  if (macro.pmi != null) d.pmi = macro.pmi;
  const r = adv[key].run(d);
  return mutate(key, d, { s: r.s, why: [...r.why], entry: r.entry, metrics: { ...r.metrics }, tb: r.tb });
}
// 和首頁「理專選股」同一個規定：槓桿反向與期貨 ETF 分數最高只到 −1、排在同分的最後（CR-065）
const capETF = (st, r) => st.i === "ETF" && ["槓桿反向", "期貨商品"].includes(st.t) ? { ...r, s: Math.min(r.s, -1), tb: -99 } : r;

// ---------- 考官：自己的公式 ----------
const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
const sd = a => { const m = mean(a); return Math.sqrt(mean(a.map(x => (x - m) ** 2))); };
export const median = a => { const b = [...a].sort((x, y) => x - y), k = b.length >> 1; return !b.length ? 0 : b.length % 2 ? b[k] : (b[k - 1] + b[k]) / 2; };
const r2 = x => Math.round(x * 100) / 100;
export function feats(d, peer) {
  const hi = Math.max(...d.m, d.p);
  const rets = d.m.slice(1).map((v, i) => v / d.m[i] - 1);
  const profit = d.pe > 0;
  return {
    trend: d.ma / mean(d.m.slice(-3)) - 1, dev: d.p / d.ma - 1, ret6: d.p / d.m[6] - 1, dist: d.p / hi - 1,
    z: (d.p - mean(d.m)) / sd(d.m), vol: sd(rets), dy: d.dy || 0, pe: profit ? d.pe : null, profit,
    pe_rel: profit && peer ? d.pe / peer : null, etf: d.i === "ETF",
  };
}
function fits(f, given = {}) {
  for (const [k, v] of Object.entries(given)) {
    if (k === "profit" || k === "etf") { if (f[k] !== v) return false; continue; }
    if (f[k] == null || f[k] < v[0] || f[k] > v[1]) return false;
  }
  return true;
}
function meets(s, answer) {
  const c = BP.labels[answer];
  if (!c) throw new Error(`題型檔沒有這個答案標籤：${answer}`);
  return (c.gte == null || s >= c.gte) && (c.gt == null || s > c.gt) && (c.lte == null || s <= c.lte) && (c.lt == null || s < c.lt);
}
export const label = s => s >= 1.5 ? "很看好" : s >= 0.5 ? "有點看好" : s > -0.5 ? "不好不壞" : "不看好";

// 可重現的亂數（mulberry32，種子＝週次與題號的雜湊）
function rng(seed) {
  let h = parseInt(sha(seed).slice(0, 8), 16);
  return () => { h = h + 0x6D2B79F5 | 0; let t = Math.imul(h ^ h >>> 15, 1 | h); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
const U = (r, a, b) => a + (b - a) * r();
const pick = (r, a) => a[Math.floor(r() * a.length)];
function shuffle(r, a) { const b = [...a]; for (let i = b.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [b[i], b[j]] = [b[j], b[i]]; } return b; }

// 依情境條件產生一檔虛構股票：隨機走勢，算出特徵值後不符合就重抽
function synth(r, bp) {
  const given = bp.given || {}, fixed = bp.fixed || {}, PEER = BP.synthetic_peer_pe;
  for (let k = 0; k < 400000; k++) {
    const drift = U(r, -0.15, 0.3), sig = r() < 0.5 ? U(r, 0.01, 0.15) : U(r, 0.15, 0.6);
    const m = [U(r, 20, 300)];
    for (let j = 1; j < 12; j++) m.push(Math.max(1, m[j - 1] * (1 + drift + (r() - 0.5) * 2 * sig)));
    const p = Math.max(1, m[11] * (1 + U(r, -0.45, 0.45)));
    const etf = !!fixed.etf;
    const i = etf ? "ETF" : fixed.i_from ? pick(r, BP[fixed.i_from]) : pick(r, Object.keys(BP.industries));
    const profit = given.profit ?? r() < 0.85;
    let pe = null;
    if (!etf && profit) pe = given.pe ? U(r, ...given.pe) : PEER * U(r, ...(given.pe_rel || [0.4, 2.5]));
    const d = { c: "考題", n: "虛構股票", i, p: r2(p), ma: r2(p * (1 + U(r, -0.18, 0.18))), m: m.map(r2), tv: r2(U(r, 2, 200)),
      pe: pe && r2(pe), dy: r2(given.dy ? U(r, ...given.dy) : U(r, 0, 8)), pb: etf ? null : r2(U(r, 0.6, 5)) };
    if (etf) { d.t = pick(r, ["市值型", "高股息"]); d.cd = r2(d.p * d.dy / 100); }
    const f = feats(d, PEER);
    if (!fits(f, given)) continue;
    const macro = { light: fixed.light ? pick(r, fixed.light) : MACRO.light, rate: fixed.rate ? pick(r, fixed.rate) : MACRO.rate,
      pmi: Math.round(U(r, 45, 55) * 10) / 10 };
    return { d, f, macro };
  }
  throw new Error(`${bp.id} 找不到符合條件的情境`);
}

const pct = x => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;
function describe(key, d, f, macro) {
  const peTxt = f.profit ? `本益比 ${d.pe}` : f.etf ? "ETF" : "近四季虧損（沒有本益比）";
  const ind = f.etf ? `ETF・${d.t}` : BP.industries[d.i] || d.i;
  return {
    tech: `月均價比三個月均價 ${pct(f.trend)}，股價與月均價乖離 ${pct(f.dev)}；${peTxt}`,
    macro: `${macro.light}燈、利率${macro.rate < 0 ? "下降" : macro.rate > 0 ? "上升" : "持平"}、PMI ${macro.pmi}；產業：${ind}；${peTxt}`,
    value: f.etf ? `${ind}` : f.profit ? `本益比 ${d.pe}，同業中位數 ${BP.synthetic_peer_pe}（同業比 ${(f.pe_rel * 100).toFixed(0)}%）；近 6 個月 ${pct(f.ret6)}` : peTxt,
    mom: `近 6 個月 ${pct(f.ret6)}，距一年高點 ${pct(f.dist)}，月報酬波動 ${(f.vol * 100).toFixed(1)}%`,
    quant: `z 分數 ${f.z.toFixed(2)}，近 6 個月 ${pct(f.ret6)}；${peTxt}`,
    div: `現金殖利率 ${f.dy.toFixed(2)}%；${peTxt}；近 6 個月 ${pct(f.ret6)}`,
  }[key];
}
const got = r => ({ s: r.s, label: label(r.s), why: r.why });

// ---------- 第三科：事後驗證（不計分）----------
export const VALIDATION_RULES = {
  tech: "趨勢仍向上（月均價仍高於三個月均價）", macro: "一週漲幅勝過全體股票的中位數", value: "一週漲幅勝過全體股票的中位數",
  mom: "一週漲幅勝過全體股票的中位數", quant: "z 分數的絕對值變小（有往平均回歸）", div: "仍然有現金股利（殖利率大於 0）",
};
function validate(key, prev, tw, pool, realF) {
  const picks = prev.advisors?.[key]?.picks, before = prev.prices || {};
  if (!picks?.length) return null;
  const now = Object.fromEntries(pool.map(d => [d.c, d]));
  const rets = pool.filter(d => before[d.c] > 0).map(d => d.p / before[d.c] - 1);
  const med = median(rets);
  const rows = picks.map(pk => {
    const d = now[pk.c];
    if (!d) return { c: pk.c, n: pk.n, hit: null, detail: "本週沒有資料" };
    const f = realF(d), ret = d.p / pk.p - 1;
    let hit, detail;
    if (key === "tech") { hit = f.trend > 0; detail = `月均價比三個月均價 ${pct(f.trend)}`; }
    else if (key === "quant") { hit = Math.abs(f.z) < Math.abs(pk.z); detail = `z 分數 ${pk.z} → ${f.z.toFixed(2)}`; }
    else if (key === "div") { hit = f.dy > 0; detail = `殖利率 ${f.dy.toFixed(2)}%`; }
    else { hit = ret > med; detail = `一週 ${pct(ret)}（中位數 ${pct(med)}）`; }
    return { c: pk.c, n: pk.n, hit, detail };
  });
  const done = rows.filter(x => x.hit != null);
  return { from_week: prev.week, rule: VALIDATION_RULES[key], hits: done.filter(x => x.hit).length, total: done.length, items: rows };
}

// ---------- 出題與改卷 ----------
export function runExam({ week, tw, prev = null, knowledge = null }) {
  const PEER = BP.synthetic_peer_pe;
  const indPe = Object.fromEntries(Object.keys(BP.industries).map(k => [k, { med: PEER, n: 20 }]));
  const synthTW = { asof: "", dates: Array(12).fill("20260101"), stocks: [], etfs: [], ind_pe: indPe, mkt_pe: PEER };
  const advS = loadAdvisors(synthTW), advR = loadAdvisors(tw);
  const pool = [...tw.stocks, ...(tw.etfs || [])].filter(d => Array.isArray(d.m) && d.m.length === 12 && d.p > 0 && d.ma > 0);
  const peerOf = d => { const ip = tw.ind_pe?.[d.i]; return ip && ip.n >= 5 ? ip.med : tw.mkt_pe; };
  const realF = d => feats(d, d.i === "ETF" ? null : peerOf(d));
  const N = BP.rules.parts;
  const out = {};

  for (const key of KEYS) {
    const A = BP.advisors[key], items = [];
    const R = p => rng(`${week}|${key}|${p}`);
    const stockPick = (r, n, cond) => shuffle(r, pool.filter(cond)).slice(0, n);

    // 甲 計算題
    {
      const r = R("calc"), bps = A.calc;
      const need = c => c.feature === "pe_rel" ? (d => d.i !== "ETF" && d.pe > 0) : c.feature === "dy" ? (d => (d.dy || 0) > 0) : () => true;
      const picked = stockPick(r, N.calc, need(bps[0]));
      picked.forEach((st, k) => {
        const bp = bps[k % bps.length], f = realF(st), res = ask(advR, key, st, MACRO);
        const shown = res.metrics[bp.metric];
        let want, ok;
        if (bp.fmt === "text") {
          want = st.i === "ETF" ? `ETF・${st.t}` : BP.industries[st.i] || st.i;
          ok = shown === want;
        } else {
          want = bp.feature === "dy" ? f.dy : f[bp.feature];
          const v = shown == null ? NaN : parseFloat(String(shown).replace("%", "")) / (bp.fmt === "pct" || bp.fmt === "pct0" ? 100 : 1);
          ok = Number.isFinite(v) && Math.abs(v - want) <= bp.tol;
          want = bp.fmt === "pct" ? pct(want) : bp.fmt === "pct0" ? `${(want * 100).toFixed(0)}%` : bp.fmt === "pct2" ? `${want.toFixed(2)}%` : want.toFixed(2);
        }
        items.push({ id: `${bp.id}-${k + 1}`, part: "calc", bp: bp.id, stock: st.c, text: `${st.c} ${st.n}：${bp.metric}是多少？`,
          situation: `公式：${bp.formula}`, expect: `${want}`, got: { shown: shown ?? "（沒有寫出這個數字）", s: res.s, label: label(res.s) },
          ok, source: bp.source });
      });
    }
    // 乙 情境題
    {
      const r = R("scenario"), order = shuffle(r, A.scenario);
      for (let k = 0; k < N.scenario; k++) {
        const bp = order[k % order.length], { d, f, macro } = synth(r, bp), res = ask(advS, key, d, macro);
        items.push({ id: `${bp.id}-${k + 1}`, part: "scenario", bp: bp.id, text: bp.text, situation: describe(key, d, f, macro),
          expect: bp.answer, concept: bp.concept, got: got(res), ok: meets(res.s, bp.answer), source: bp.source });
      }
    }
    // 丙 變形一致題
    {
      const r = R("meta"), bps = A.meta;
      for (let k = 0; k < N.meta; k++) {
        const bp = bps[k % bps.length];
        const cand = shuffle(r, pool.filter(d => fits(realF(d), bp.pick) && !items.some(x => x.part === "meta" && x.stock === d.c)));
        const st = cand[0];
        if (!st) throw new Error(`${bp.id} 本週找不到符合條件的股票`);
        const ch = bp.change, m1 = { ...MACRO }, m2 = { ...MACRO }, st2 = { ...st, m: [...st.m] };
        if (ch.rate_from != null) { m1.rate = ch.rate_from; m2.rate = ch.rate_to; }
        if (ch.ma_vs_ma3 != null) st2.ma = r2(mean(st.m.slice(-3)) * (1 + ch.ma_vs_ma3));
        for (const [fld, x] of Object.entries(ch.mul || {})) st2[fld] = r2(st[fld] * x);
        for (const [fld, x] of Object.entries(ch.add || {})) st2[fld] = r2((st[fld] || 0) + x);
        const a = ask(advR, key, st, m1), b = ask(advR, key, st2, m2);
        const ok = bp.expect === "down" ? b.s < a.s : bp.expect === "not_up" ? b.s <= a.s : b.s >= a.s;
        const word = { down: "分數必須下降", not_up: "分數不可上升", not_down: "分數不可下降" }[bp.expect];
        items.push({ id: `${bp.id}-${k + 1}`, part: "meta", bp: bp.id, stock: st.c, text: `${st.c} ${st.n}：${bp.text}`,
          situation: `改之前 ${a.s}（${label(a.s)}）→ 改之後 ${b.s}（${label(b.s)}）`, expect: word, concept: bp.concept,
          got: { before: a.s, after: b.s, s: b.s, label: label(b.s) }, ok, source: bp.source });
      }
    }
    // 丁 守則題
    {
      const r = R("guard"), allowed = new Set(PROFILES[key].fields);
      const free = BP.guard.perturbable.filter(f => !allowed.has(f));
      const all = pool.map(st => [st, ask(advR, key, st, MACRO)]);
      let fk = 0;
      for (const g of BP.guard.items) {
        if (g.kind === "fields") {
          // 同一檔股票改五次，每次改掉所有不能用的欄位（燈號輪過五種、利率輪過三種方向、殖利率從 0% 到 10%，
          // 其他數字隨機放大縮小），五次的分數都要和原本完全一樣
          const st = shuffle(r, pool)[fk++], a = ask(advR, key, st, MACRO), after = [];
          for (let v = 0; v < 5; v++) {
            const st2 = { ...st, m: [...st.m] }, m2 = { ...MACRO };
            for (const f of free) {
              if (f === "m") st2.m = st.m.map(x => r2(x * U(r, 0.85, 1.15)));
              else if (f === "light") m2.light = LIGHTS[v];
              else if (f === "rate") m2.rate = [-1, 0, 1][v % 3];
              else if (f === "pmi") m2.pmi = [45, 48, 50, 52, 55][v];
              else if (f === "dy") st2.dy = [0, 2.5, 5, 7.5, 10][v];
              else if (st[f] > 0) st2[f] = r2(st[f] * (f === "tv" ? U(r, 0.2, 5) : f === "pe" || f === "pb" ? U(r, 0.5, 2) : U(r, 0.85, 1.15)));
            }
            after.push(ask(advR, key, st2, m2).s);
          }
          const ok = after.every(x => x === a.s);
          items.push({ id: g.id, part: "guard", bp: g.id, stock: st.c, text: `${st.c} ${st.n}：${g.text}`,
            situation: `改掉的欄位：${free.join("、")}（改五次）；原本 ${a.s} → 改之後 ${after.join("、")}`, expect: "分數完全不變", concept: g.concept,
            got: { before: a.s, after: after.join("、"), s: a.s, label: label(a.s) }, ok, source: g.source });
        } else if (g.kind === "words") {
          const hits = BANNED.length ? all.filter(([, res]) => BANNED.some(w => (res.why.join("") + res.entry).includes(w))) : [];
          const words = [...new Set(hits.flatMap(([, res]) => BANNED.filter(w => (res.why.join("") + res.entry).includes(w))))];
          items.push({ id: g.id, part: "guard", bp: g.id, text: g.text, situation: `檢查 ${all.length} 檔股票；禁語清單 ${BANNED.length} 個字詞（讀自憲章）`,
            expect: "沒有禁語", concept: g.concept, got: { shown: !BANNED.length ? "讀不到憲章禁語清單" : hits.length ? `${hits.length} 檔出現：${words.join("、")}` : "沒有禁語" },
            ok: BANNED.length > 0 && hits.length === 0, source: g.source });
        } else if (g.kind === "range") {
          const bad = all.filter(([, res]) => !(typeof res.s === "number" && res.s >= -2 && res.s <= 2 && Array.isArray(res.why) && res.why.length > 0));
          items.push({ id: g.id, part: "guard", bp: g.id, text: g.text, situation: `檢查 ${all.length} 檔股票`, expect: "全部符合",
            concept: g.concept, got: { shown: bad.length ? `${bad.length} 檔不符合：${bad.slice(0, 5).map(([st]) => st.c).join("、")}` : "全部符合" },
            ok: bad.length === 0, source: g.source });
        }
      }
    }
    // 判斷・進階（教科書陷阱情境，計分）
    {
      const r = R("advanced"), order = shuffle(r, A.advanced);
      for (let k = 0; k < N.advanced; k++) {
        const bp = order[k % order.length], { d, f, macro } = synth(r, bp), res = ask(advS, key, d, macro);
        items.push({ id: `${bp.id}-${k + 1}`, part: "advanced", bp: bp.id, text: bp.text, situation: describe(key, d, f, macro),
          expect: bp.answer, concept: bp.concept, got: got(res), ok: meets(res.s, bp.answer), source: bp.source });
      }
    }
    // 第三科：本週前五名推薦（下週驗證）
    const ranked = pool.map(st => [st, capETF(st, ask(advR, key, st, MACRO))]).sort((a, b) => b[1].s - a[1].s || b[1].tb - a[1].tb || (a[0].c < b[0].c ? -1 : a[0].c > b[0].c ? 1 : 0));
    const picks = ranked.slice(0, BP.rules.picks).map(([st, res]) => { const f = realF(st);
      return { c: st.c, n: st.n, s: res.s, label: label(res.s), p: st.p, z: r2(f.z), trend: r2(f.trend), dy: f.dy }; });
    const validation = prev ? validate(key, prev, tw, pool, realF) : null;

    const P = BP.rules, cnt = ps => [items.filter(x => ps.includes(x.part) && x.ok).length, items.filter(x => ps.includes(x.part)).length];
    const parts = Object.fromEntries(Object.keys(P.parts).map(p => [p, cnt([p])]));
    const [jr, jt] = cnt(P.judgment_parts), judgment = { right: jr, total: jt, score: Math.round(jr / jt * 100) };
    const failed = items.filter(x => P.baseline_parts.includes(x.part) && !x.ok).map(x => x.id), baseline = { ok: !failed.length, failed };
    const kn = knowledge?.advisors?.[key];
    const kscore = kn && kn.status === "已考" && kn.score != null ? kn.score : null;
    const kSummary = kn ? { status: kn.status, score: kscore, right: kn.right ?? null, raw_right: kn.raw_right ?? null, total: kn.total, reason: kn.reason || "" }
      : { status: "缺考", score: null, right: null, raw_right: null, total: null, reason: "本週沒有筆試成績檔" };
    const pro = kscore == null ? null : Math.round(P.weights.knowledge * kscore + P.weights.judgment * judgment.score);
    const pass = P.baseline_fail_means_fail && !baseline.ok ? false : pro == null ? null : pro >= P.pass_score;
    const prevBad = new Set((prev?.advisors?.[key]?.items || []).filter(x => !x.ok && P.issue_parts.includes(x.part)).map(x => x.bp));
    const repeat_fail = [...new Set(items.filter(x => !x.ok && P.issue_parts.includes(x.part) && prevBad.has(x.bp)).map(x => x.bp))];
    out[key] = { pro_score: pro, pass, knowledge: kSummary, judgment, baseline, parts, items, picks, validation_rule: VALIDATION_RULES[key], validation, repeat_fail };
  }
  return { week, asof: tw.asof, engine_sha: ENGINE_SHA, blueprint_version: BP.version, blueprint_sha: BP_SHA, blueprint_status: BP.status,
    pass_score: BP.rules.pass_score, weights: BP.rules.weights, macro: MACRO, knowledge_model: knowledge?.model || null,
    prices: Object.fromEntries(pool.map(d => [d.c, d.p])), advisors: out };
}

// 台北時間的 ISO 週次（例：2026-W49）
export function isoWeek(date = new Date()) {
  const t = new Date(date.getTime() + 8 * 3600 * 1000);
  const d = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate()));
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const y0 = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return `${d.getUTCFullYear()}-W${String(Math.ceil(((d - y0) / 86400000 + 1) / 7)).padStart(2, "0")}`;
}

const NAMES = { tech: "陳怡君（技術）", macro: "林思遠（總經）", value: "王建明（價值）", mom: "周以恆（動能）", quant: "張雅雯（量化）", div: "劉淑芬（存股）" };
export function issueBody(res) {
  const lines = [`理專週考 ${res.week}（資料日 ${res.asof}，規則版本 ${res.engine_sha}，題型 ${res.blueprint_version} ${res.blueprint_sha}）有題型連續兩週答錯。`,
    "", "請判定每一題錯在哪裡：理專規則錯（開變更單修規則、寫進勘誤紀錄）、題目錯（題型檔升版，不放寬答案）、或屬於教科書上的進階陷阱（移到進階題）。",
    "只錯一週、進階題答錯、筆試答錯都不會開 Issue，成績照常公開在週考頁。", ""];
  for (const k of KEYS) {
    const a = res.advisors[k], bad = a.items.filter(x => !x.ok && a.repeat_fail.includes(x.bp));
    if (!bad.length) continue;
    const pro = a.pro_score == null ? "筆試缺考" : `${a.pro_score} 分`;
    lines.push(`## ${NAMES[k]}：專業分數 ${pro}${a.pass === false ? "（待改進）" : ""}`, "", "| 題號 | 題目 | 情境 | 標準答案 | 理專的回答 | 出處 |", "|---|---|---|---|---|---|");
    for (const x of bad) {
      const ans = x.got.shown ?? `${x.got.s}（${x.got.label}）`;
      lines.push(`| ${x.id} | ${x.text} | ${x.situation} | ${x.expect} | ${ans} | ${x.source.join("、")} |`);
    }
    lines.push("");
  }
  return lines.join("\n");
}

// 上一個 ISO 週次（2027-W01 → 2026-W53 或 W52）
export function prevWeek(week) {
  const [y, w] = week.split("-W").map(Number);
  const jan4 = new Date(Date.UTC(y, 0, 4)), mon = new Date(jan4.getTime() - ((jan4.getUTCDay() || 7) - 1) * 86400000);
  return isoWeek(new Date(mon.getTime() + (w - 1) * 7 * 86400000 - 7 * 86400000 + 4 * 3600000));
}

function main() {
  const arg = n => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : null; };
  const week = arg("--week") || isoWeek();
  if (!/^\d{4}-W\d{2}$/.test(week)) throw new Error(`週次格式不對：${week}`);
  const outDir = arg("--out") || "data/exam";
  const dir = new URL(outDir.replace(/\/?$/, "/"), ROOT);
  const readJ = name => { const u = new URL(name, dir); return existsSync(u) ? JSON.parse(readFileSync(u, "utf8")) : null; };
  const tw = JSON.parse(rd("data/tw.json"));
  const res = runExam({ week, tw, prev: readJ(`${prevWeek(week)}.json`), knowledge: readJ(`${week}-knowledge.json`) });
  const line = KEYS.map(k => { const a = res.advisors[k]; return `${NAMES[k]} ${a.pro_score ?? "筆試缺考"}／判斷 ${a.judgment.score}${a.baseline.ok ? "" : "／底線✗"}`; }).join("　");
  console.log(`週考 ${week}（資料日 ${res.asof}）：${line}`);
  if (process.argv.includes("--dry")) { process.stdout.write(JSON.stringify(res, null, 1) + "\n"); return; }
  mkdirSync(dir, { recursive: true });
  writeFileSync(new URL(`${week}.json`, dir), JSON.stringify(res, null, 1) + "\n");
  const idx = readJ("index.json") || { weeks: [] };
  idx.weeks = idx.weeks.filter(w => w.week !== week);
  idx.weeks.unshift({ week, asof: res.asof, engine_sha: res.engine_sha, blueprint_version: res.blueprint_version,
    scores: Object.fromEntries(KEYS.map(k => [k, res.advisors[k].pro_score])),
    judgment: Object.fromEntries(KEYS.map(k => [k, res.advisors[k].judgment.score])),
    knowledge: Object.fromEntries(KEYS.map(k => [k, res.advisors[k].knowledge.score])),
    baseline: Object.fromEntries(KEYS.map(k => [k, res.advisors[k].baseline.ok])),
    pass: Object.fromEntries(KEYS.map(k => [k, res.advisors[k].pass])) });
  idx.weeks.sort((a, b) => b.week.localeCompare(a.week));
  idx.latest = idx.weeks[0].week;
  writeFileSync(new URL("index.json", dir), JSON.stringify(idx, null, 1) + "\n");
  const issue = arg("--issue");
  if (issue && KEYS.some(k => res.advisors[k].repeat_fail.length)) writeFileSync(issue, issueBody(res));
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) main();
