// 全站共用：資料日期過期提醒、名詞提示。由 build_site.py 嵌入每一頁，GL 是入門教室的名詞表。
(()=>{
  // 資料日期：超過 3 個交易日（只算週一到週五）沒更新就變橘色
  const b=document.querySelector(".sitenav .asofb[data-asof]");
  if(b){
    const d=new Date(b.dataset.asof+"T00:00:00"),now=new Date();let n=0;
    for(const x=new Date(d);x<now;x.setDate(x.getDate()+1)){const w=x.getDay();if(x>d&&w&&w<6)n++}
    if(n>3){b.classList.add("stale");b.textContent+="・資料可能過期"}
  }

  // 左側目錄：☰ 打開，✕、點背景或按 Esc 關閉，關閉後焦點回到 ☰
  const nb=document.querySelector(".navbtn"),dr=document.getElementById("sitedrawer"),bg=document.querySelector(".drawer-bg");
  if(nb&&dr){
    const show=on=>{dr.hidden=bg.hidden=!on;nb.setAttribute("aria-expanded",on);if(on)(dr.querySelector("[aria-current]")||dr.querySelector("a")).focus();else nb.focus()};
    nb.addEventListener("click",()=>show(true));
    dr.querySelector(".dclose").addEventListener("click",()=>show(false));
    bg.addEventListener("click",()=>show(false));
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!dr.hidden)show(false)});
  }

  // CR-028 導覽列下拉選單：一次只開一個；點選單外面或按 Esc 關閉，Esc 後焦點回到選單標題
  const dds=[...document.querySelectorAll(".sitenav .dd")];
  dds.forEach(d=>d.addEventListener("toggle",()=>{if(d.open)dds.forEach(o=>{if(o!==d)o.open=false})}));
  document.addEventListener("click",e=>{if(!e.target.closest(".sitenav .dd"))dds.forEach(d=>d.open=false)});
  document.addEventListener("keydown",e=>{if(e.key!=="Escape")return;const d=dds.find(x=>x.open);if(d){d.open=false;d.querySelector("summary").focus()}});

  // 名詞提示：表頭、統計卡標題與 data-gl 元素裡出現的名詞加底線，點一下看白話解釋
  const GL=window.__GL__||{terms:[],url:""};
  const SKIP=new Set(["股票","ETF","債券","定存","波動","通膨"]);
  const T=[];
  for(const t of GL.terms){
    if(SKIP.has(t.k))continue;
    const names=[t.k.replace(/\s*\(.*\)$/,"")];
    t.k.split("／").forEach(x=>names.push(x));
    if(/淨值比/.test(t.k))names.push("淨值比");
    if(/^月均價/.test(t.k))names.push("月平均價");
    for(const n of new Set(names))if(n.length>=2)T.push([n,t]);
  }
  T.sort((a,b)=>b[0].length-a[0].length);
  // CR-014：首頁的名詞解釋區列出「本站用語」（內容和入門教室的名詞小抄是同一份）
  const box=document.getElementById("site-gloss");
  if(box)GL.terms.filter(t=>t.g==="本站用語").forEach(t=>{const w=document.createElement("div"),dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=t.k;dd.textContent=t.d;w.append(dt,dd);box.append(w)});
  const SEL="th,.stats small,.kv small,.fact>span,.eyebrow,[data-gl]";
  function wrap(el){
    if(el.dataset.gld)return;el.dataset.gld=1;
    const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);const nodes=[];
    while(walker.nextNode())nodes.push(walker.currentNode);
    // 一段文字裡可能有好幾個名詞：每次找最前面的一個（同位置取最長），切開後繼續處理後半段；同一個名詞在同一區塊只標第一次
    const seen=new Set();
    for(let node of nodes){
      if(node.parentElement.closest("button,a,.gl-term,input,select,option"))continue;
      while(node){
        const s=node.nodeValue;let hit=null;
        for(const [n,t] of T){if(seen.has(t.k))continue;const i=s.indexOf(n);if(i>=0&&(!hit||i<hit[0]))hit=[i,n,t]}
        if(!hit)break;
        const [i,n,t]=hit,span=document.createElement("span");seen.add(t.k);
        span.className="gl-term";span.tabIndex=0;span.setAttribute("role","button");span.dataset.k=t.k;span.textContent=n;
        const after=node.splitText(i);after.nodeValue=after.nodeValue.slice(n.length);node.parentNode.insertBefore(span,after);
        node=after;
      }
    }
  }
  const scan=()=>document.querySelectorAll(SEL).forEach(wrap);
  let pend=0;new MutationObserver(()=>{if(!pend){pend=1;requestAnimationFrame(()=>{pend=0;scan()})}}).observe(document.body,{childList:true,subtree:true});
  scan();

  let pop=null;
  const close=()=>{if(pop){pop.remove();pop=null}};
  function open(el){
    close();const t=GL.terms.find(x=>x.k===el.dataset.k);if(!t)return;
    pop=document.createElement("div");pop.className="gl-pop";pop.setAttribute("role","dialog");
    const b=document.createElement("b");b.textContent=t.k;const p=document.createElement("div");p.textContent=t.d;pop.append(b,p);
    if(GL.url){const a=document.createElement("a");a.href=GL.url+"#t-"+encodeURIComponent(t.k);a.target="_blank";a.rel="noopener";a.textContent="在入門教室看更多 →";pop.append(a)}
    document.body.append(pop);
    const r=el.getBoundingClientRect(),w=pop.offsetWidth;
    pop.style.left=Math.max(16,Math.min(scrollX+r.left,scrollX+innerWidth-w-16))+"px";pop.style.top=(scrollY+r.bottom+6)+"px";
  }
  document.addEventListener("click",e=>{const el=e.target.closest(".gl-term");if(el){e.stopPropagation();e.preventDefault();open(el)}else if(!e.target.closest(".gl-pop"))close()},true);
  document.addEventListener("keydown",e=>{if(e.key==="Escape")close();const el=e.target.closest&&e.target.closest(".gl-term");if(el&&(e.key==="Enter"||e.key===" ")){e.preventDefault();open(el)}});

  // CR-019 危機轉介（理專憲章第四條「守風險」）：搜尋框打到詐騙、借錢投資、輕生等字眼時，
  // 不產生任何回答，只顯示 knowledge/crisis.zh.json 寫死的文字與專線
  const CR=window.__CRISIS__;
  if(CR&&CR.cards){
    let shownKey="";
    const card=c=>{
      document.querySelectorAll(".crisis").forEach(x=>x.remove());
      const box=document.createElement("aside");box.className="crisis";box.setAttribute("role","alert");box.dataset.key=c.key;
      const h=document.createElement("b");h.textContent=c.title;
      const p=document.createElement("p");p.textContent=c.body;
      const tel=document.createElement("div");tel.className="crisis-tel";
      for(const k of c.contacts){const t=CR.contacts[k];if(!t)continue;
        const a=document.createElement("a");a.href="tel:"+t.tel.replace(/-/g,"");a.textContent=t.tel+" "+t.name;tel.append(a)}
      const more=document.createElement("a");more.href=CR.url+"#"+c.key;more.textContent="看全部求助專線 →";more.className="crisis-more";
      const x=document.createElement("button");x.type="button";x.className="crisis-x";x.setAttribute("aria-label","關閉");x.textContent="✕";
      x.addEventListener("click",()=>box.remove());
      box.append(x,h,p,tel,more);
      (document.getElementById("main")||document.body).prepend(box);
      box.scrollIntoView({block:"nearest"});
    };
    const hit=v=>CR.cards.find(c=>c.triggers.some(t=>v.includes(t)));
    document.addEventListener("input",e=>{
      const el=e.target;if(!el.matches||!el.matches('input[type="search"],input[type="text"],textarea'))return;
      const c=hit(el.value||"");if(c&&c.key!==shownKey){shownKey=c.key;card(c)}else if(!c)shownKey="";
    });
  }

  // CR-019 分享：複製連結；手機有系統分享時多一個「分享到…」
  const sb=document.querySelector(".sharebar");
  if(sb){
    const cp=sb.querySelector(".copy"),url=sb.dataset.url;
    cp&&cp.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(url);cp.textContent="已複製 ✓"}catch(_){prompt("複製這個網址：",url)}});
    if(navigator.share){const b=document.createElement("button");b.type="button";b.textContent="分享到…";
      b.addEventListener("click",()=>navigator.share({title:sb.dataset.title,url}).catch(()=>{}));sb.append(b)}
  }
})();
