// CR-051 植入錯誤評估（論文 3.7）的離線產生器。只產生研究材料，不修改正式網站。
//
// 做法：從首頁模板切出六位理專規則（和 scripts/advisor_engine.mjs 同一段），依下方 CANDIDATES 的突變運算子
// 做字串替換，產生 12 個各含一個錯誤的版本（每位理專 2 個、類型不同）＋ 6 個未修改的對照版本，
// 以亂數種子隨機排序編為 V01～V18。每個版本對同一份凍結資料、同一批 20 檔股票輸出六位理專的分數與理由。
//
// 錯誤類型（事先公開）：邊界、門檻偏移、彙總方式、欄位或期間錯取、條件遺漏、方向或截斷。
// 哪個版本、哪位理專、哪一條被改（答案檔）不公開：答案檔不進 git，只把它的 SHA-256 寫進預註冊文件。
// 同一批版本也用黃金樣本跑一次，「自動化有沒有抓到」一起封存在答案檔。
//
// 用法（規則規格表凍結、鑑別案例選好之後）：
//   node scripts/seed_faults.mjs --seed <由他人決定的整數> [--data data/tw.json] [--light 綠 --rate 0 --pmi 50.5]
// 需要 research/植入錯誤/鑑別案例.json：{"codes":["2317",…10 檔]}（需求者依規格表挑數值接近門檻的股票）
// 輸出到 research/植入錯誤/out/（整個資料夾不進 git）：
//   V01.json～V18.json   給需求者的版本（只有輸出，沒有答案）
//   frozen_input.json    凍結的輸入資料（20 檔，給第二輪重算）
//   key.json             答案檔（評估完才公開）
//   key.sha256           答案檔雜湊（寫進預註冊文件；可以公開）
//   --dry-run 只檢查突變運算子都找得到、不寫檔
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import vm from "node:vm";

const ROOT = new URL("..", import.meta.url);
const rd = p => readFileSync(new URL(p, ROOT), "utf8");
const sha = t => createHash("sha256").update(t).digest("hex");

// [理專, 類型, 原文, 改成, 說明]；原文必須在該理專的規則（或共用段）裡剛好出現一次
export const CANDIDATES = [
  ["tech", "邊界", "if(dev>0.08)", "if(dev>=0.08)", "乖離「大於 8%」誤為「大於或等於」"],
  ["tech", "門檻偏移", "dev>-0.04&&dev<0.03", "dev>-0.04&&dev<0.05", "進場區上限 3% 誤為 5%"],
  ["tech", "欄位或期間", "ma3=mean(d.m.slice(-3))", "ma3=mean(d.m.slice(-4))", "近三月均誤取四個月"],
  ["tech", "方向或截斷", "return {s:clamp(s,-2,2),why,entry,tb:-Math.abs(dev)", "return {s:clamp(s,-1,2),why,entry,tb:-Math.abs(dev)", "分數下限 −2 誤截為 −1"],
  ["macro", "邊界", "const phaseOf=L=>L<=-1?\"low\"", "const phaseOf=L=>L<-1?\"low\"", "低迷「小於或等於 −1」誤為「小於」"],
  ["macro", "條件遺漏", "mid:[\"24\",\"25\",\"27\",\"28\",\"17\",\"26\"]", "mid:[\"24\",\"25\",\"27\",\"28\",\"26\"]", "平穩期偏好產業漏掉金融保險"],
  ["macro", "門檻偏移", "if(d.pmi>=50&&L<=0){s+=0.5;", "if(d.pmi>=50&&L<=0){s+=1;", "PMI 加分 0.5 誤為 1"],
  ["value", "邊界", "if(rel<0.7){s=2;", "if(rel<=0.7){s=2;", "同業比「小於 0.7」誤為「小於或等於」"],
  ["value", "門檻偏移", "const PE_MIN_PEERS=5;", "const PE_MIN_PEERS=3;", "同業樣本下限 5 檔誤為 3 檔"],
  ["value", "門檻偏移", "else if(rel<1.6){s=-1;", "else if(rel<1.5){s=-1;", "偏貴上限 1.6 誤為 1.5"],
  ["value", "彙總方式", "med=peer?ip.med:(MKT_PE||d.pe)", "med=peer?mean(TW.stocks.filter(x=>x.i===d.i&&x.pe>0).map(x=>x.pe)):(MKT_PE||d.pe)", "同業中位數誤用收錄股票的平均"],
  ["mom", "欄位或期間", "ret=d.p/d.m[6]-1", "ret=d.p/d.m[5]-1", "六個月報酬誤取七個月前"],
  ["mom", "門檻偏移", "else if(dist<-0.25){s-=1;", "else if(dist<-0.2){s-=1;", "距高點 −25% 誤為 −20%"],
  ["mom", "條件遺漏", "hi=Math.max(...d.m,d.p)", "hi=Math.max(...d.m)", "一年高點漏算今天收盤"],
  ["mom", "邊界", "if(dist>-0.05){s+=1;", "if(dist>=-0.05){s+=1;", "距高點「大於 −5%」誤為「大於或等於」"],
  ["quant", "彙總方式", "sd=std(d.m)", "sd=Math.sqrt(d.m.reduce((x,y)=>x+(y-mean(d.m))**2,0)/(d.m.length-1))", "母體標準差誤用樣本標準差"],
  ["quant", "條件遺漏", "if(z<-1.5&&(d.pe>0||isETF(d))){s=2;", "if(z<-1.5){s=2;", "漏掉「要有本益比」的條件"],
  ["quant", "門檻偏移", "else if(z>1.8){s=-2;", "else if(z>1.5){s=-2;", "漲過頭門檻 1.8 誤為 1.5"],
  ["quant", "欄位或期間", "mu=mean(d.m)", "mu=mean([...d.m,d.p])", "一年均值誤把今天收盤算進去"],
  ["div", "邊界", "else if(y>=6&&(isETF(d)||d.pe<20)){s=2;", "else if(y>6&&(isETF(d)||d.pe<20)){s=2;", "殖利率「大於或等於 6」誤為「大於」"],
  ["div", "門檻偏移", "else if(y>=4.5){s=1;", "else if(y>=4){s=1;", "加分門檻 4.5% 誤為 4%"],
  ["div", "條件遺漏", "if(y>12){s=Math.min(s,1);", "if(false&&y>12){s=Math.min(s,1);", "漏掉殖利率高於 12% 最多 +1"],
  ["div", "方向或截斷", "if(!(d.pe>0)&&!isETF(d)){s=-1;", "if(!(d.pe>0)&&!isETF(d)){s=0;", "虧損股 −1 誤為 0"],
];
const KEYS = ["tech", "macro", "value", "mom", "quant", "div"];
const LABEL = s => s >= 1.5 ? "很看好" : s >= 0.5 ? "有點看好" : s > -0.5 ? "不好不壞" : "不看好";

export function sections(src = rd("web/index.template.html")) {
  return src.slice(src.indexOf("// ---------- 台股資料"), src.indexOf("const TABS="));
}

// 每位理專的規則範圍：從 {key:"tech" 到下一位理專；共用段（ADVISORS 之前）也算所有理專的範圍
function scopeOf(shared, key) {
  const start = shared.indexOf(`{key:"${key}"`);
  const next = KEYS.map(k => shared.indexOf(`{key:"${k}"`)).filter(i => i > start).sort((a, b) => a - b)[0] ?? shared.length;
  return [shared.slice(0, shared.indexOf("const ADVISORS=")), shared.slice(start, next)];
}

export function apply(shared, cand) {
  const [key, , from, to] = cand;
  const [common, own] = scopeOf(shared, key);
  const n = own.split(from).length - 1, c = common.split(from).length - 1, all = shared.split(from).length - 1;
  if (all !== 1 || n + c !== 1) throw new Error(`突變運算子找不到或不唯一（${key}：${from}，出現 ${all} 次）`);
  return shared.replace(from, to);
}

// 固定種子的亂數（mulberry32）
export function rng(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const shuffle = (a, r) => { const b = [...a]; for (let i = b.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [b[i], b[j]] = [b[j], b[i]]; } return b; };

// 每位理專挑 2 個類型不同的運算子
export function choose(r) {
  const out = [];
  for (const k of KEYS) {
    const pool = shuffle(CANDIDATES.filter(c => c[0] === k), r);
    const a = pool[0], b = pool.find(c => c[1] !== a[1]);
    out.push(a, b);
  }
  return out;
}

export function run(shared, tw, macro, codes) {
  const profiles = rd("knowledge/advisors.zh.json"), shelf = rd("knowledge/bookshelf.zh.json");
  const code = shared.replace("/*TW*/", JSON.stringify(tw)).replace("/*PROFILES*/", profiles).replace("/*SHELF*/", shelf) + `
;(()=>{const view=(a,d)=>{const v={c:d.c,n:d.n};(PROFILES[a.key]?.fields||Object.keys(d)).forEach(k=>v[k]=d[k]);return v};
 const out={};for(const c of CODES){const st=[...TW.stocks,...(TW.etfs||[])].find(x=>x.c===c);if(!st)continue;const d={...st,...MACRO};const R={};
  for(const a of ADVISORS){const r=a.run(view(a,d));R[a.key]={s:r.s,why:r.why,entry:r.entry}}out[c]=R}return out})()`;
  return vm.runInNewContext(code, { MACRO: macro, CODES: codes }, { timeout: 30000 });
}

function goldenDiff(shared) {
  const g = JSON.parse(rd("tests/golden/opinions_input.json"));
  const exp = JSON.parse(rd("tests/golden/opinions_expected.json"));
  let n = 0;
  for (const sc of [{ light: "綠", rate: 0, pmi: 50.5 }, { light: "藍", rate: 1, pmi: 47.0 }]) {
    const tw = { asof: g.asof, dates: [], stocks: g.stocks, etfs: [] };
    const res = run(shared, tw, sc, g.stocks.map(s => s.c));
    for (const [c, R] of Object.entries(res)) {
      const e = exp[`${sc.light}燈 ${c}`];
      if (e) n += KEYS.filter(k => e[k] !== R[k].s).length;
    }
  }
  return n;
}

const differs = (a, b) => JSON.stringify(a) !== JSON.stringify(b);

function main() {
  const args = process.argv.slice(2), opt = k => { const i = args.indexOf(`--${k}`); return i >= 0 ? args[i + 1] : undefined; };
  const shared = sections();
  if (args.includes("--dry-run")) {
    for (const c of CANDIDATES) apply(shared, c);
    console.log(`ok  ${CANDIDATES.length} 個突變運算子都在規則裡剛好出現一次`);
    return;
  }
  const seed = Number(opt("seed"));
  if (!Number.isInteger(seed)) throw new Error("請用 --seed 指定整數種子（建議由指導教授或他人決定，不要由受測者自己選）");
  const dir = new URL("research/植入錯誤/", ROOT), out = new URL("out/", dir);
  const picked = new URL("鑑別案例.json", dir);
  if (!existsSync(picked)) throw new Error("缺 research/植入錯誤/鑑別案例.json：請需求者依規則規格表挑 10 檔數值接近門檻的股票");
  const chosenCodes = JSON.parse(readFileSync(picked, "utf8")).codes;
  const tw = JSON.parse(readFileSync(new URL(opt("data") || "data/tw.json", ROOT), "utf8"));
  const all = new Set([...tw.stocks, ...(tw.etfs || [])].map(x => x.c));
  const missing = chosenCodes.filter(c => !all.has(c));
  if (chosenCodes.length !== 10 || missing.length) throw new Error(`鑑別案例要剛好 10 檔且都在凍結資料裡；不在資料裡的：${missing.join("、") || "無"}`);
  const macro = { light: opt("light") || "綠", rate: Number(opt("rate") ?? 0), pmi: Number(opt("pmi") ?? 50.5) };
  const r = rng(seed);
  const pool = tw.stocks.map(s => s.c).filter(c => !chosenCodes.includes(c));
  const randomCodes = shuffle(pool, r).slice(0, 10);
  const codes = [...randomCodes, ...chosenCodes];
  const faults = choose(r);
  const base = run(shared, tw, macro, codes);
  const versions = shuffle([...faults.map(f => ({ fault: f })), ...Array.from({ length: 6 }, () => ({ fault: null }))], r);
  mkdirSync(out, { recursive: true });
  const key = { seed, asof: tw.asof, macro, random_codes: randomCodes, chosen_codes: chosenCodes, data_sha256: sha(JSON.stringify(tw)), versions: [] };
  versions.forEach((v, i) => {
    const id = `V${String(i + 1).padStart(2, "0")}`;
    const src = v.fault ? apply(shared, v.fault) : shared;
    const res = run(src, tw, macro, codes);
    const rows = Object.fromEntries(Object.entries(res).map(([c, R]) => [c, Object.fromEntries(KEYS.map(k => [k, { s: R[k].s, label: LABEL(R[k].s), why: R[k].why, entry: R[k].entry }]))]));
    writeFileSync(new URL(`${id}.json`, out), JSON.stringify({ version: id, asof: tw.asof, macro, results: rows }, null, 1));
    const changed = codes.filter(c => differs(res[c], base[c]));
    const scoreChanged = codes.filter(c => KEYS.some(k => res[c][k].s !== base[c][k].s));
    key.versions.push({ id, control: !v.fault, advisor: v.fault?.[0] ?? null, type: v.fault?.[1] ?? null, from: v.fault?.[2] ?? null, to: v.fault?.[3] ?? null,
      desc: v.fault?.[4] ?? "未修改（對照版本）", detectable: changed.length > 0, score_changed: scoreChanged, text_only_changed: changed.filter(c => !scoreChanged.includes(c)),
      golden_failures: v.fault ? goldenDiff(src) : 0 });
  });
  const sub = Object.fromEntries(codes.map(c => [c, [...tw.stocks, ...(tw.etfs || [])].find(x => x.c === c)]));
  writeFileSync(new URL("frozen_input.json", out), JSON.stringify({ asof: tw.asof, macro, ind_pe: tw.ind_pe, mkt_pe: tw.mkt_pe, stocks: sub }, null, 1));
  const keyText = JSON.stringify(key, null, 1);
  writeFileSync(new URL("key.json", out), keyText);
  writeFileSync(new URL("key.sha256", out), `${sha(keyText)}  key.json\n`);
  console.log(`已產生 V01～V18 到 research/植入錯誤/out/。答案檔 SHA-256：${sha(keyText)}（寫進預註冊文件；key.json 評估完才公開）`);
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) main();
