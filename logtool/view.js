"use strict";
const $ = id => document.getElementById(id);
const R = JSON.parse($("data").textContent), S = R.summary, W = R.windows, T = R.thresholds;
const esc = v => String(v ?? "—").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const num = n => n == null ? "—" : n.toLocaleString("en-US",{maximumFractionDigits:3});
const pct = n => n == null ? "—" : n.toFixed(2)+"%";
const hm = t => t.slice(11,16), clock = t => t.slice(11,19);
const files = Object.fromEntries(R.sources.map(s => [s.source, s.file]));
const empty = msg => `<div class="empty">${msg}</div>`;
const flag = (v,c="") => `<span class="flag ${c}">${esc(v)}</span>`;
const table = (headers,rows,cl="") => `<div class="scroll"><table class="${cl}"><thead><tr>${headers.map(h=>`<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
const tr = cells => `<tr>${cells.map(v=>`<td>${v}</td>`).join("")}</tr>`;
const color = ["#e65e43","#009789"];
const peak = (rows,key) => rows.reduce((a,b)=>!a||b[key]>a[key]?b:a,null);
const alerts = W.filter(w=>w.alerts.length);
const worst = peak(alerts,"error_pct");
const spans = [];
for(const w of alerts){
  const last = spans.at(-1);
  if(last && last.end===w.start) last.end=w.end;
  else spans.push({start:w.start,end:w.end});
}
const range = (a,b) => a.slice(0,10)===b.slice(0,10) && a.slice(-6)===b.slice(-6)
  ? hm(a)+" – "+hm(b) : a+" – "+b;
const span = spans.find(v => Date.parse(v.start)<=Date.parse(worst.start) && Date.parse(worst.start)<Date.parse(v.end));
function chart(){
  if(!W.length) return empty("无有效入口，无法计算趋势");
  const x0=Date.parse(W[0].start), width=708, base=206, height=175;
  const spanMs=Date.parse(W.at(-1).start)-x0;
  const x=w=>50+width*(spanMs?(Date.parse(w.start)-x0)/spanMs:.5);
  const maxErr=Math.max(5,Math.ceil(peak(W,"error_pct").error_pct/5)*5);
  const maxMs=Math.max(100,Math.ceil((peak(W,"p95_ms").p95_ms||0)/500)*500);
  const y=(v,m)=>base-height*v/m;
  let svg=`<svg class="chart" viewBox="0 0 825 249" role="img" aria-label="每分钟错误率与 P95 耗时，左轴为错误率，右轴为毫秒">`;
  for(let i=0;i<=4;i++){
    const yy=base-i*height/4;
    svg+=`<path d="M50 ${yy}H758" stroke="#dbe6ec" stroke-dasharray="4 4"/>
    <text x="40" y="${yy+4}" text-anchor="end">${num(i*maxErr/4)}%</text><text x="769" y="${yy+4}">${num(i*maxMs/4)}</text>`;
  }
  let prev=-Infinity;
  for(const w of W){
    if(x(w)-prev>=91 && (x(w)<686||w===W.at(-1))){
      svg+=`<text x="${x(w)}" y="233" text-anchor="middle">${hm(w.start)}</text>`;
      prev=x(w);
    }
  }
  for(const [j,key] of ["error_pct","p95_ms"].entries()){
    const m=j?maxMs:maxErr;
    let points=[];
    function draw(){
      if(!points.length) return;
      const path=points.map(p=>p.join(",")).join(" ");
      svg+=`<polygon points="${points[0][0]},${base} ${path} ${points.at(-1)[0]},${base}" fill="${color[j]}" opacity=".07"/>
      <polyline points="${path}" stroke-linejoin="round" stroke="${color[j]}" fill="none" stroke-width="2.8"/>`;
      if(points.length===1) svg+=`<circle cx="${points[0][0]}" cy="${points[0][1]}" r="3" fill="${color[j]}"/>`;
      points=[];
    }
    W.forEach((w,i)=>{
      if(w[key]==null || (i && W[i-1].end!==w.start))draw();
      if(w[key]!=null)points.push([x(w),y(w[key],m)]);
    });
    draw();
  }
  const p=peak(W,"error_pct"), px=x(p),py=y(p.error_pct,maxErr);
  svg+=`<circle cx="${px}" cy="${py}" r="5" stroke="white" stroke-width="2" fill="${color[0]}"/>
  <text class="peak" x="${Math.min(695,Math.max(110,px))}" y="${py-12}" text-anchor="middle">${hm(p.start)} · ${pct(p.error_pct)}</text>`;
  const step=Math.min(38,width*60000/(spanMs||60000));
  for(const w of W) svg+=`<rect x="${x(w)-step/2}" y="22" width="${step}" height="190" fill="transparent"><title>${w.start} · ${w.requests} 次 · 5xx ${pct(w.error_pct)} · P95 ${num(w.p95_ms)} ms</title></rect>`;
  return svg+"</svg>";
}
function card(title,value,unit,sub,key,cls="",tone=color[1]){
  const values=W.map(w=>key==="alerts"?Number(w.alerts.length>0):w[key]);
  const m=values.reduce((a,b)=>Math.max(a,b??0),0);
  let bars="";
  if(m && W.length<=120) W.forEach((w,i)=>{
    const h=values[i]==null?0:2+35*values[i]/m, step=100/W.length;
    bars+=`<rect x="${i*step}" y="${41-h}" width="${step*.7}" height="${h}" rx=".7"/>`;
  });
  return `<article><div class="klabel">${title}</div><div class="value ${cls}">${value}<span>${unit}</span></div>
  <small>${sub}</small><svg viewBox="0 0 100 45" class="spark" fill="${tone}" opacity=".75">${bars}</svg></article>`;
}
function overview(){
  const top=R.impact[0], maxRate=peak(R.impact,"error_pct")?.error_pct||1;
  const intro = W.length?`${W[0].start.slice(0,10)} &nbsp; ${range(W[0].start,W.at(-1).end)}`:"无有效入口";
  const coverage = R.sources.some(q=>["text","json"].includes(q.kind)) && S.requests?pct(100*S.with_app/S.requests):"—";
  const impact=R.impact.map(p=>tr([
    `<code class="path" title="${esc(p.path)}">${esc(p.path)}</code>`,num(p.requests),num(p.errors),
    `<span class="meter"><i style="width:${p.error_pct/maxRate*100}%"></i></span>${pct(p.error_pct)}`,num(p.p95_ms),num(p.p99_ms)
  ]));
  const gaps=R.sources.filter(s=>s.problem || !s.valid);
  const warning=gaps.length||!S.requests?`<div class="note warn">存在空缺或无有效记录的来源，统计仅覆盖可用入口。请核对数据质量。</div>`:"";
  $("overview").innerHTML=`
  <div class="title"><h1>${esc(R.title)}</h1><span>${intro} &nbsp; · &nbsp; ${esc(R.timezone)} &nbsp; / &nbsp; ${R.sources.length} 个日志文件</span></div>${warning}
  <div class="cards">
    ${card("有效入口请求",num(S.requests),"次",`应用记录覆盖 ${coverage}`,"requests","","#5786ae")}
    ${card("5xx 错误率",S.requests?S.error_pct.toFixed(2):"—","%",`${num(S.errors)} 次错误 · ${S.timeouts} 次 504`,"error_pct",S.errors?"bad":"",color[0])}
    ${card("响应耗时 P95",num(S.p95_ms),"ms",`P50 ${num(S.p50_ms)} · P99 ${num(S.p99_ms)} ms`,"p95_ms")}
    ${card("异常分钟数",num(S.alert_minutes),"分钟",`${spans.length} 段告警 · ${W.length} 分钟有样本`,"alerts","","#6981c5")}
  </div>
  <div class="grid">
    <article><div class="row"><h2>错误与响应耗时</h2><div class="legend"><span><i style="background:${color[0]}"></i>5xx 错误率（左）</span><span><i style="background:${color[1]}"></i>P95 毫秒（右）</span></div></div><div class="plot">${chart()}</div></article>
    <article class="insight">
      <div class="row"><h2>故障证据</h2>${flag("分钟级分析")}</div>
      <div><div class="muted">${span?"错误率最高的告警时段":"告警时段"}</div>
      <strong>${span?range(span.start,span.end):S.requests?"未触发阈值":"样本不足"}</strong>
      ${worst?`<p>${hm(worst.start)} 错误率达到 <b>${pct(worst.error_pct)}</b>，该分钟 P95 为 <b>${num(worst.p95_ms)} ms</b>。</p>`:""}</div>
      <div>${S.errors?`<p>全时段 <b>${esc(top.path)}</b> 出现 ${top.errors} 次 5xx，占全部错误的 <b>${pct(100*top.errors/S.errors)}</b>。共有 ${S.errors_with_slow} 条错误请求关联到慢查询。</p>`:"<p>有效入口中未观察到 5xx。缺失日志无法参与判断。</p>"}</div>
      <button id="inspect">查看逐请求证据 <span>→</span></button>
    </article>
  </div>
  <div class="grid">
    <article><div class="row"><h2>影响范围</h2><span class="muted">按路径统计 · 单位 ms</span></div>
    ${impact.length?table(["请求路径","请求数","5xx","错误率","P95","P99"],impact,"numeric"):empty("无入口数据")}</article>
    <article class="advice"><h2>告警建议与结论边界</h2>
      <h3>按分钟检查两项阈值</h3>
      <p>对应样本至少 ${T.min_requests} 条时，5xx 错误率 ≥ ${T.error_pct}% 或 P95 ≥ ${num(T.p95_ms)} ms 即告警。建议对照上游超时设置与慢查询执行计划。</p>
      <hr><p>仅统计有效入口，耗时样本 ${num(S.duration_samples)} 条。慢查询与错误同时出现无法证明因果，缺少标识的记录保留待核。</p>
    </article>
  </div>
  <details><summary>逐分钟样本与告警明细（${W.length}）</summary>${table(["起始时间","请求","5xx","错误率","耗时样本","P95 ms","触发项"],W.map(w=>tr([w.start,w.requests,w.errors,pct(w.error_pct),w.duration_samples,num(w.p95_ms),w.alerts.join(" / ")||"—"])))}</details>`;
  $("inspect").onclick=()=>{ $("search").value=""; $("filter").value=S.errors?"errors":"all"; requests(); location.hash="evidence"; };
}

function pager(id,count,page,size,go){
  const pages=Math.max(1,Math.ceil(count/size));
  $(id).innerHTML=`<span>共 ${num(count)} 条</span><button ${page===0?"disabled":""}>上一页</button><span>${page+1} / ${pages}</span><button ${page+1>=pages?"disabled":""}>下一页</button>`;
  $(id).querySelectorAll("button").forEach((b,i)=>b.onclick=()=>go(page+(i?1:-1)));
}
const order=[...R.requests].sort((a,b)=>(b.duration_ms??-1)-(a.duration_ms??-1));
function requests(page=0){
  const search=$("search").value.trim().toLowerCase();
  const match={
    errors:e=>e.status>=500,timeout:e=>e.status===504,all:()=>true,
    check:e=>e.issues.length,slow:e=>e.events.some(v=>v.kind==="mysql")
  }[$("filter").value];
  const list=order.filter(e=>match(e)&&(!search||[e.path,e.request_id,e.trace_id].some(v=>v?.toLowerCase().includes(search))));
  const rows=list.slice(page*8,page*8+8);
  $("rows").innerHTML=rows.length?table(["时间","请求标识","路径","状态","耗时 ms"],rows.map((e,i)=>`
    <tr data-i="${i}"><td>${clock(e.time)}</td><td><button>${esc(e.request_id||e.trace_id||e.source+"·"+e.line)}</button></td>
    <td><code class="path" title="${esc(e.path)}">${esc(e.path)}</code></td><td>${flag(e.status,e.status>=500?"bad":"gray")}</td>
    <td><b>${num(e.duration_ms)}</b></td></tr>`)):empty("没有匹配的请求");
  function select(i){
    $("rows").querySelectorAll("tr[data-i]").forEach((r,j)=>r.classList.toggle("selected",j===i));
    detail(rows[i]);
  }
  $("rows").querySelectorAll("tr[data-i]").forEach((r,i)=>r.onclick=()=>select(i));
  select(0);
  pager("paging",list.length,page,8,requests);
}
function detail(e){
  if(!e){$("detail").innerHTML=empty("选择请求查看证据");return;}
  const events=[e,...e.events];
  const types={nginx:"Nginx 入口",json:"应用日志 · JSON",text:"应用日志 · 文本",mysql:"MySQL 慢查询"};
  const checks=[...new Set(events.flatMap(v=>v.issues))];
  const hasSlow=events.some(v=>v.kind==="mysql");
  $("detail").innerHTML=`<div class="row"><h2>请求详情</h2>${flag(e.events.length?`已关联 ${e.events.length} 条记录`:"无下游证据",e.events.length?"":"gray")}</div>
    <div class="top"><code>${esc(e.path)}</code>${flag("HTTP "+e.status,e.status>=500?"bad":"gray")}</div>
    <div class="pair"><span><small>request_id</small><code>${esc(e.request_id)}</code></span><span><small>trace_id</small><code>${esc(e.trace_id)}</code></span></div>
    <div class="timeline">${events.map(v=>`<div class="event">
      <div class="row"><h3>${types[v.kind]}</h3><b class="${v.kind==="mysql"?"good":""}">${num(v.duration_ms)} ms</b></div>
      <p>${esc(v.source+" · "+files[v.source])} &nbsp; · &nbsp; 第 ${v.line} 行 &nbsp; ${v.level?flag(v.level,v.level==="ERROR"?"bad":"gray"):""}</p>
      <small>${v.time.replace("T"," ")} &nbsp; · &nbsp; ${v.matched_by?esc(v.matched_by.replace("+"," + "))+" 一致":"入口记录"}</small>
    </div>`).join("")}</div>
    ${checks.length?`<div class="note warn"><b>待核</b>${esc(checks.join(" / "))}</div>`:""}
    <div class="note"><b>证据边界</b>${hasSlow?"慢查询与入口请求的标识吻合。确认耗时来源还需核对调用顺序、并发执行与上游超时设置。":"没有关联到慢查询，无法据此排除数据库延迟。"} 各层耗时可能重叠，不可直接相加。</div>`;
}
function quality(page=0){
  const text=$("reason").value.trim().toLowerCase();
  const rows=R.review.filter(r=>[files[r.source],r.request_id,r.trace_id,...r.reasons].join(" ").toLowerCase().includes(text));
  $("issues").innerHTML=rows.length?table(["文件","起始行","时间","请求 ID","追踪 ID","原因"],rows.slice(page*10,page*10+10).map(r=>tr([
    esc(r.source+" · "+files[r.source]),r.line??"—",esc(r.time),esc(r.request_id),esc(r.trace_id),esc(r.reasons.join(" / "))
  ]))):empty("没有匹配的待核记录");
  pager("qpage",rows.length,page,10,quality);
}
function navigate(){
  const tab=["evidence","quality"].includes(location.hash.slice(1))?location.hash.slice(1):"overview";
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==tab);
  document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  window.scrollTo(0,0);
}
document.title=R.title+" · 离线日志分析";
$("mode").textContent=R.synthetic?"合成数据 · 离线报告":"本地离线报告";
$("sort").textContent="按入口耗时降序排列  /  "+R.timezone;
$("sources").innerHTML=`<div class="row"><h2>来源核对</h2><span class="muted">无效 ${S.invalid} 条 · 重复 ${S.duplicates} 条 · 缺标识 ${S.missing_id} 条</span></div>`+
  table(["文件","格式","总记录","有效去重","无效","排除重复","缺标识","关联入口","读取"],R.sources.map(q=>tr([
    esc(q.source+" · "+q.file),esc(q.kind),num(q.records),num(q.valid),q.invalid,q.duplicates,q.missing_id,q.kind==="nginx"?"—":num(q.linked),flag(q.problem||"已读取",q.problem?"bad":"")
  ])),"numeric");
$("filter").value=S.errors?"errors":"all";
$("search").oninput=$("filter").onchange=()=>requests();
$("reason").oninput=()=>quality();
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>location.hash=b.dataset.tab);
window.onhashchange=navigate;
overview();requests();quality();navigate();

