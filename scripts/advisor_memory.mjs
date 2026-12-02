// 理專記憶（CR-029）：六位理專每天做的事累積成「工作筆記」，像員工一樣有年資、會反省、會成長。
//
// 記得什麼：全部從現有資料推算，不呼叫任何付費服務
//   - 每日存檔 data/archive/日期.json（CR-020，寫過不改）：前三名、換股、帳戶成交、互評（提醒同事／被同事提醒）、日誌裡寫到的盲點
//   - 週考成績 data/exam/週次.json（CR-018 與週考 v2，只讀）：分數、及格與否、錯的題型、事後回顧（只記次數，不計分）
// 怎麼濃縮與遺忘：最近 30 個上班日逐日保留；更早的壓成每週摘要（保留 52 週）；再更早的壓成每季摘要。
//   週考紀錄、里程碑、學習筆記、自省提案永遠保留（釘選）。每人檔案超過 150 KB 就提早把最舊的週壓成季。
// 記憶與規則的界線（憲章第二條「依規則」）：
//   選股規則（首頁、advisor_engine、advisor_desk、action_log）與週考都不讀 data/memory；
//   記憶只影響理專怎麼說、怎麼反省。自省提案只是文字草稿，要改規則仍須需求者核准變更單。
// 可重算（憲章第六條「可檢驗」）：每次都從存檔與週考從頭重建，同一份輸入結果完全相同。
// 學習筆記與提案只寫面向與次數，不寫個股代號；逐日紀錄裡的代號由網頁依保守型遮蔽（憲章第四條）。
//
// 輸出：data/memory/<理專>.json、data/memory/index.json
// 句子出現憲章第三條禁語 → 結束碼 1（每日更新照常發佈）
// 用法：node scripts/advisor_memory.mjs
import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync } from "node:fs";

const ROOT = new URL("..", import.meta.url);
const read = p => readFileSync(new URL(p, ROOT), "utf8");
export const VOICE = JSON.parse(read("knowledge/memory_voice.zh.json"));
const PROFILES = JSON.parse(read("knowledge/advisors.zh.json"));
const charter = read("web/charter.template.html");
export const BANNED = [...(charter.match(/<b>不保證<\/b>：不說((?:「[^」]+」)+)/)?.[1] || "").matchAll(/「([^」]+)」/g)].map(m => m[1]);
export const KEYS = ["tech", "macro", "value", "mom", "quant", "div"];
export const RECENT_DAYS = 30, KEEP_WEEKS = 52, NOTE_MIN = 3, IMPROVED_DAYS = 56, PROPOSAL_MIN = 4, PROPOSAL_SPAN = 28;
export const MAX_BYTES = 150 * 1024;
const WORKDAY_MARKS = [10, 20, 50, 100, 250, 500, 1000];

const fill = (t, o) => t.replace(/\{(\w+)\}/g, (m, k) => (k in o ? String(o[k]) : m));
const daysBetween = (a, b) => Math.round((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 864e5);

export function weekOf(d) {
  const t = new Date(d + "T00:00:00Z"), day = (t.getUTCDay() + 6) % 7;
  t.setUTCDate(t.getUTCDate() - day + 3);
  const y = t.getUTCFullYear(), w1 = new Date(Date.UTC(y, 0, 4));
  const w = 1 + Math.round(((t - w1) / 864e5 - 3 + ((w1.getUTCDay() + 6) % 7)) / 7);
  return `${y}-W${String(w).padStart(2, "0")}`;
}
export const quarterOf = d => `${d.slice(0, 4)}-Q${Math.floor((+d.slice(5, 7) - 1) / 3) + 1}`;

const conceptTitles = (() => {
  const out = {};
  const walk = o => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === "object") { if (o.code) out[o.code] = o.title || o.name || o.code; Object.values(o).forEach(walk); } };
  try { walk(JSON.parse(read("knowledge/concepts.zh.json"))); } catch { /* 文件庫讀不到就只寫代號 */ }
  return out;
})();

// 一天、一位理專做了什麼（只取事實，不取分數以外的判斷）
export function eventsOf(day, prevTop, k) {
  const j = day.journals?.[k];
  if (!j) return null;
  const top = j.top || [], prev = prevTop || [];
  const talks = (day.talks || []).filter(t => t.type === "review" && t.risk);
  return {
    d: day.asof, top,
    in: prevTop ? top.filter(c => !prev.includes(c)) : [],
    out: prevTop ? prev.filter(c => !top.includes(c)) : [],
    trades: day.report?.accounts?.[k]?.trades_today ?? 0,
    gave: talks.filter(t => t.by === k).map(t => ({ on: t.on, c: t.c, risk: t.risk })),
    got: talks.filter(t => t.on === k).map(t => ({ by: t.by, c: t.c, risk: t.risk })),
    worry: (j.lines?.worry || []).length,
  };
}

const countBy = (xs, f) => xs.reduce((o, x) => (o[f(x)] = (o[f(x)] || 0) + 1, o), {});
function summarize(evs, id) {
  return {
    id, from: evs[0].d, to: evs.at(-1).d, days: evs.length,
    changes: evs.filter(e => e.in.length).length,
    trades: evs.reduce((s, e) => s + e.trades, 0),
    gave: evs.reduce((s, e) => s + e.gave.length, 0),
    got: evs.reduce((s, e) => s + e.got.length, 0),
    risks: countBy(evs.flatMap(e => e.got), g => g.risk),
    worry: evs.reduce((s, e) => s + e.worry, 0),
  };
}

// 週考成績：相容 CR-018（advisors.k.score）與週考 v2（advisors.k.pro_score、items[].bp、repeat_fail、validation）
export function examOf(res, k) {
  const a = (res.advisors || res.results || {})[k];
  if (!a || typeof a !== "object") return null;
  const score = a.pro_score !== undefined ? a.pro_score : a.score;
  const wrong = [...new Set((a.items || []).filter(x => x && x.ok === false).map(x => x.bp || x.type || x.id).filter(Boolean))].sort();
  const v = a.validation;
  return {
    week: res.week, score: Number.isFinite(score) ? score : null, pass: typeof a.pass === "boolean" ? a.pass : null,
    wrong, repeat: [...(a.repeat_fail || [])].sort(),
    validation: v && Number.isFinite(v.total) ? { hits: v.hits, total: v.total, rule: v.rule || "" } : null,
  };
}

export function buildAdvisor(k, days, exams, asof) {
  const name = days.map(d => d.journals?.[k]?.name).find(Boolean) || PROFILES[k]?.name || k;
  const evs = [];
  let prevTop = null;
  for (const d of days) {
    const e = eventsOf(d, prevTop, k);
    if (!e) continue;
    evs.push(e);
    prevTop = e.top;
  }
  const ex = exams.map(r => examOf(r, k)).filter(Boolean).sort((a, b) => a.week.localeCompare(b.week));
  const milestones = [], notes = [], proposals = [];
  if (!evs.length) return { key: k, name, asof, tenure: { start: null, days: 0 }, recent: [], weeks: [], quarters: [], exams: ex, notes, proposals, milestones, review: [] };

  // 里程碑
  const M = VOICE.milestone;
  milestones.push({ d: evs[0].d, kind: "start", text: M.start });
  WORKDAY_MARKS.forEach(n => { if (evs.length >= n) milestones.push({ d: evs[n - 1].d, kind: "workdays", text: fill(M.workdays, { n }) }); });
  const weekEnd = w => evs.filter(e => weekOf(e.d) <= w).at(-1)?.d || evs[0].d;
  if (ex.length) milestones.push({ d: weekEnd(ex[0].week), kind: "first_exam", text: fill(M.first_exam, { score: ex[0].score ?? "缺考" }) });
  const fp = ex.find(x => x.pass === true);
  if (fp) milestones.push({ d: weekEnd(fp.week), kind: "first_pass", text: fill(M.first_pass, { score: fp.score }) });
  ex.filter(x => x.pass === false).forEach(x => milestones.push({ d: weekEnd(x.week), kind: "exam_fail", text: fill(M.exam_fail, { week: x.week, score: x.score ?? "缺考" }) }));

  // 學習筆記一：同一個面向被同事提醒 NOTE_MIN 次以上
  const blind = PROFILES[k]?.blind || "";
  const byRisk = {};
  evs.forEach(e => e.got.forEach(g => (byRisk[g.risk] ||= []).push({ d: e.d, by: g.by })));
  for (const risk of Object.keys(byRisk).sort()) {
    const xs = byRisk[risk];
    if (xs.length < NOTE_MIN) continue;
    const first = xs[0].d, last = xs.at(-1).d, by = Object.entries(countBy(xs, x => x.by)).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0][0];
    const byName = days.map(d => d.journals?.[by]?.name).find(Boolean) || by;
    const ref = VOICE.peer_ref[risk], improved = daysBetween(last, asof) > IMPROVED_DAYS;
    const text = fill(VOICE.peer_note, { by: byName, risk, count: xs.length, first, last, blind }) +
      fill(VOICE.peer_lesson[risk] || "", { ref, title: conceptTitles[ref] || ref }) + (improved ? VOICE.improved : "");
    notes.push({ id: `peer-${risk}`, kind: "peer", topic: risk, by, count: xs.length, first, last, status: improved ? "已改善" : "進行中", text, refs: ref ? [ref] : [] });
    milestones.push({ d: xs[NOTE_MIN - 1].d, kind: "note_new", text: fill(M.note_new, { topic: `被提醒${risk}` }) });
    if (improved) {
      const dd = new Date(last + "T00:00:00Z"); dd.setUTCDate(dd.getUTCDate() + IMPROVED_DAYS + 1);
      milestones.push({ d: dd.toISOString().slice(0, 10), kind: "note_done", text: fill(M.note_done, { topic: `被提醒${risk}` }) });
    }
    // 自省提案：持續 PROPOSAL_SPAN 天以上、PROPOSAL_MIN 次以上，而且還沒改善
    const hit = xs.findIndex((x, i) => i + 1 >= PROPOSAL_MIN && daysBetween(first, x.d) >= PROPOSAL_SPAN);
    if (!improved && hit >= 0) {
      const span = daysBetween(first, last);
      proposals.push({ id: `P-${k}-${risk}`, since: xs[hit].d, topic: risk, status: "草稿（不生效）",
        text: fill(VOICE.proposal, { risk, count: xs.length, span, idea: VOICE.proposal_idea[risk] || "相關的輔助檢查" }) });
      milestones.push({ d: xs[hit].d, kind: "proposal", text: fill(M.proposal, { topic: risk }) });
    }
  }

  // 學習筆記二：週考有兩週以上錯在同一類題目（或週考 v2 標記連兩週錯同題型）
  const wrongWeeks = {};
  ex.forEach(x => new Set([...x.wrong, ...x.repeat]).forEach(bp => (wrongWeeks[bp] ||= []).push(x.week)));
  for (const bp of Object.keys(wrongWeeks).sort()) {
    const ws = wrongWeeks[bp], repeated = ex.some(x => x.repeat.includes(bp));
    if (ws.length < 2 && !repeated) continue;
    const last = ws.at(-1), lastD = weekEnd(last), improved = daysBetween(lastD, asof) > IMPROVED_DAYS;
    notes.push({ id: `exam-${bp}`, kind: "exam", topic: bp, count: ws.length, first: weekEnd(ws[0]), last: lastD, status: improved ? "已改善" : "進行中",
      text: fill(VOICE.exam_note, { weeks: ws.length, bp, last }) + (improved ? VOICE.improved : ""), refs: [bp] });
  }

  // 下週要複習的：最近一次週考錯的題型
  const review = ex.length ? ex.at(-1).wrong : [];

  // 濃縮：最近 RECENT_DAYS 個上班日逐日；更早的依週摘要（KEEP_WEEKS 週）；再更早的依季摘要
  const recent = evs.slice(-RECENT_DAYS).reverse();
  const older = evs.slice(0, Math.max(0, evs.length - RECENT_DAYS));
  const group = (xs, f) => { const g = {}; xs.forEach(e => (g[f(e.d)] ||= []).push(e)); return g; };
  const wk = group(older, weekOf);
  let weekIds = Object.keys(wk).sort().reverse();
  const qEvs = weekIds.slice(KEEP_WEEKS).flatMap(w => wk[w]);
  weekIds = weekIds.slice(0, KEEP_WEEKS);
  const qs = group(qEvs, quarterOf);
  const out = {
    key: k, name, asof,
    tenure: { start: evs[0].d, days: evs.length },
    recent,
    weeks: weekIds.map(w => summarize(wk[w], w)),
    quarters: Object.keys(qs).sort().reverse().map(q => summarize(qs[q], q)),
    exams: ex, notes, proposals, review,
    milestones: milestones.sort((a, b) => a.d.localeCompare(b.d) || a.kind.localeCompare(b.kind)),
    sign: VOICE.sign[k] || "",
  };
  // 這週（最後一個上班日所在的週）的三句話
  const thisWeek = evs.filter(e => weekOf(e.d) === weekOf(evs.at(-1).d)), s = summarize(thisWeek, weekOf(evs.at(-1).d));
  const xw = ex.find(x => x.week === s.id);
  out.this_week = { week: s.id, text: [fill(VOICE.week, s), s.trades ? fill(VOICE.week_trades, s) : "",
    xw && xw.score !== null ? fill(VOICE.week_exam, { score: xw.score, pass: xw.pass === true ? "（及格）" : xw.pass === false ? "（未及格）" : "" }) : ""].filter(Boolean) };
  // 檔案太大：把最舊的週提早壓成季
  while (Buffer.byteLength(JSON.stringify(out)) > MAX_BYTES && out.weeks.length > 4) {
    const w = out.weeks.pop();
    const q = quarterOf(w.from), hitQ = out.quarters.find(x => x.id === q);
    if (hitQ) {
      ["days", "changes", "trades", "gave", "got", "worry"].forEach(f => hitQ[f] += w[f]);
      Object.entries(w.risks).forEach(([r, n]) => hitQ.risks[r] = (hitQ.risks[r] || 0) + n);
      hitQ.from = hitQ.from < w.from ? hitQ.from : w.from;
      hitQ.to = hitQ.to > w.to ? hitQ.to : w.to;
    } else out.quarters.push({ ...w, id: q });
    out.quarters.sort((a, b) => b.id.localeCompare(a.id));
  }
  return out;
}

export function buildAll(days, exams) {
  days = [...days].filter(d => d && d.asof && d.journals).sort((a, b) => a.asof.localeCompare(b.asof));
  const asof = days.at(-1)?.asof || null;
  return Object.fromEntries(KEYS.map(k => [k, buildAdvisor(k, days, exams, asof || "1970-01-01")]));
}

export function bannedIn(mem) {
  const texts = Object.values(mem).flatMap(m => [...m.notes.map(n => n.text), ...m.proposals.map(p => p.text), ...m.milestones.map(x => x.text), ...(m.this_week?.text || []), m.sign]);
  return BANNED.filter(w => texts.some(t => t.includes(w)));
}

export function loadInputs(dir = ".") {
  const base = new URL(dir.endsWith("/") ? dir : dir + "/", ROOT);
  const ls = (p, re) => existsSync(new URL(p, base)) ? readdirSync(new URL(p, base)).filter(f => re.test(f)).sort() : [];
  const days = ls("data/archive/", /^\d{4}-\d{2}-\d{2}\.json$/).map(f => JSON.parse(readFileSync(new URL("data/archive/" + f, base), "utf8")).desk).filter(Boolean);
  const exams = ls("data/exam/", /^\d{4}-W\d{2}\.json$/).map(f => { const r = JSON.parse(readFileSync(new URL("data/exam/" + f, base), "utf8")); return { ...r, week: r.week || f.slice(0, -5) }; });
  return { days, exams };
}

function main() {
  const { days, exams } = loadInputs(process.env.MEMORY_ROOT || ".");
  const mem = buildAll(days, exams);
  const dir = new URL("data/memory/", ROOT);
  mkdirSync(dir, { recursive: true });
  for (const k of KEYS) writeFileSync(new URL(`${k}.json`, dir), JSON.stringify(mem[k], null, 1) + "\n");
  const asof = mem[KEYS[0]].asof;
  writeFileSync(new URL("index.json", dir), JSON.stringify({ asof, keys: KEYS,
    advisors: Object.fromEntries(KEYS.map(k => [k, { name: mem[k].name, days: mem[k].tenure.days, notes: mem[k].notes.filter(n => n.status === "進行中").length, proposals: mem[k].proposals.length }])) }, null, 1) + "\n");
  for (const k of KEYS) {
    const m = mem[k];
    console.log(`${m.name}（${k}）年資 ${m.tenure.days} 天；逐日 ${m.recent.length}、週摘要 ${m.weeks.length}、季摘要 ${m.quarters.length}；學習筆記 ${m.notes.length}、提案 ${m.proposals.length}、週考 ${m.exams.length} 次`);
  }
  const hit = bannedIn(mem);
  if (hit.length) { console.error(`記憶出現禁語：${hit.join("、")}`); process.exit(1); }
  console.log(`ok  ${asof} 理專記憶已更新（${days.length} 天存檔、${exams.length} 次週考）`);
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) main();
