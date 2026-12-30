"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[<>&"']/g, ch => ({"<":"&lt;",">":"&gt;","&":"&amp;",'"':"&quot;","'":"&#39;"})[ch]);
const airport=presets.airport;
const gate = s => airport==='ZBAA' && /^\d+$/.test(s.trim()) ? 'G'+s.trim() : s.trim().toUpperCase();
const clone = v => structuredClone(v);
const list = s => s.trim().split(/[\s,，、;；]+/u).filter(Boolean);
const fmt = x => Number(x.toFixed(5)).toString();
const sideName = r => r.y_range_m[0] === 0 ? '左侧' : r.y_range_m[1] === 0 ? '右侧' : '贯通';
const message = (text='',kind='notice') => {
  $('message').className=kind;
  $('message').textContent=text;
};
function guard(fn) {
  return async (...args) => {
    try { await fn(...args); }
    catch(err) { message(err.message,'error'); }
  };
}
function download(name,blob){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function saveJSON(name,data){
  download(name,new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'}));
}
function requireValue(ok,message){ if(!ok) throw Error(message); }
function validGate(id){
  if(airport==='ZHEC') requireValue(/^\d{1,30}[LR]?$/.test(id),'请输入花湖机位号，例如 105 或 216L。');
  else requireValue(/^[A-Z][A-Z0-9_-]{0,30}$/.test(id),'请输入首都机位号，例如 G336。纯数字会自动加 G。');
}
function checkLayout(obj) {
  const rows=obj?.stop_lines;
  requireValue(Array.isArray(rows) && rows.length>0,'至少需要一条 T 形首线。');
  requireValue(JSON.stringify(obj.centerline_start_m)==='[0,0]' && JSON.stringify(obj.centerline_direction)==='[1,0]','机位系须从 [0,0] 沿 +X 延伸。');
  rows.forEach((r,i)=>{
    requireValue(r?.id===i+1 && typeof r.aircraft==='string','请使用从 1 开始的连续编号和机型文本。');
    requireValue(Number.isFinite(r.x_m) && r.x_m<Number.MAX_SAFE_INTEGER && (i===0 ? r.x_m===0 : r.x_m>rows[i-1].x_m),'S1 须为 0 m，其他停止线距离须大于零且不能重复。');
    const y=r.y_range_m;
    requireValue(Array.isArray(y) && y.length===2 && y.every(v=>Number.isFinite(v)&&Math.abs(v)<Number.MAX_SAFE_INTEGER) && y[0]<y[1] && y[0]<=0 && y[1]>=0 && (i>0 || y[0]*y[1]<0),'横线必须接触中心线，T 形首线须向两侧延伸。');
  });
}
function checkAirport(obj){
  const owner=obj?.airport || obj?.source?.airport;
  requireValue(!owner || owner===airport,'文件所属机场与当前机场 '+airport+' 不一致。');
  const scene=obj?.source?.scene;
  requireValue(!scene || scene===presets.stand_library.source.scene,'机位库所属机场与当前机场 '+airport+' 不一致。');
}
function checkLibrary(lib){
  checkAirport(lib);
  requireValue(lib?.unit==='m' && lib.layouts && lib.stands && Object.keys(lib.layouts).length,'请打开以米为单位的机位线模板或 stand_library.json。');
  for(const [id,layout] of Object.entries(lib.layouts)){
    requireValue(/^[a-zA-Z0-9_-]{1,100}$/.test(id) && !Object.hasOwn(Object.prototype,id),'模板 ID 无效。');
    checkLayout(layout);
    requireValue(lib.layout_names?.[id]===undefined || typeof lib.layout_names[id]==='string','模板名称无效。');
  }
  for(const [stand,v] of Object.entries(lib.stands)){
    validGate(stand);
    requireValue(Object.hasOwn(lib.layouts,v?.layout_id),'机位 '+stand+' 引用了缺失的模板。');
  }
}
function makeLayout(rows){
  return {centerline_start_m:[0,0],centerline_direction:[1,0],stop_lines:clone(rows)};
}
function pack(id,name,layout) {
  return {version:2,unit:'m',source:{kind:'manual_template',airport},layouts:{[id]:layout},layout_names:{[id]:name},stands:{}};
}
async function sha(bytes){
  requireValue(window.crypto?.subtle,'请用本地文件、localhost 或 HTTPS 打开。');
  const digest=await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
}
async function makeTemplate(name,rows) {
  const obj=makeLayout(rows);
  checkLayout(obj);
  requireValue(name.trim(),'请填写模板名称。');
  const hash=await sha(new TextEncoder().encode(JSON.stringify([name.trim(),obj])));
  return pack('manual_'+hash.slice(0,20),name.trim(),obj);
}
let library=clone(presets.stand_library);
let names={};
// Earlier unscoped templates only existed for Beijing.
const customStore='vdgs.manual.templates.v1'+(airport==='ZBAA'?'':'.'+airport);
function refreshLibrary(selected){
  const counts={},gates={};
  for(const [key,v] of Object.entries(library.stands)){
    (gates[v.layout_id]??=[]).push(key);
  }
  const ids=Object.keys(library.layouts).sort((a,b)=>
    library.layouts[b].stop_lines.length-library.layouts[a].stop_lines.length ||
    (gates[b]?.length||0)-(gates[a]?.length||0) || a.localeCompare(b));
  const options=[];
  names={};
  for(const id of ids){
    const n=library.layouts[id].stop_lines.length;
    const code=String(n).padStart(2,'0')+String.fromCharCode(65+(counts[n]||0));
    const named=library.layout_names?.[id];
    if(!named) counts[n]=(counts[n]||0)+1;
    names[id]=named || code+' · '+n+' 条停止线';
    const links=gates[id]||[];
    const codeTag=named?' · '+n+' 条 · '+id.slice(-5):'';
    const usage=links.length===1?links[0]:links.length?links[0]+' 等 '+links.length+' 个机位':'自定义';
    options.push(new Option(names[id]+codeTag+'　'+usage,id));
  }
  $('layout').replaceChildren(...options);
  $('layout').value=Object.hasOwn(library.layouts,selected)?selected:ids[0];
  $('gates').replaceChildren(...Object.keys(library.stands).sort().map(key=>new Option(key,key)));
}
function merge(lib){
  checkLibrary(lib);
  for(const [id,obj] of Object.entries(lib.layouts)){
    if(Object.hasOwn(library.layouts,id)) {
      const signature=o=>JSON.stringify(o.stop_lines.map(r=>[r.id,r.x_m,...r.y_range_m,r.aircraft]));
      requireValue(signature(obj)===signature(library.layouts[id]),'同一模板 ID 对应不同内容，请先另存为新模板。');
    }
  }
  Object.assign(library.layouts,clone(lib.layouts));
  Object.assign(library.stands,clone(lib.stands));
  for(const id of Object.keys(lib.layouts))if(lib.layout_names?.[id]) (library.layout_names??={})[id]=lib.layout_names[id];
  return Object.keys(lib.layouts)[0];
}
function remember(lib){
  const id=merge(lib);
  try {
    const stored=JSON.parse(localStorage.getItem(customStore)||'{}');
    stored[id]=lib;
    localStorage.setItem(customStore,JSON.stringify(stored));
    return true;
  } catch { return false; }
}
function start(){
  const isEditor=!!$('editor');
  $('brand').innerHTML=`<div class="brand"><svg viewBox="0 0 36 36" aria-hidden="true"><rect width="36" height="36" rx="8" fill="#0a3646"/><path d="M7 9H29M18 9V30M10 16H18M10 23H18" fill="none" stroke="#ffce56" stroke-width="3"/></svg>VDGS <span>${airport} · ${presets.name}</span></div>
  <nav><a href="editor.html" ${isEditor?'aria-current="page"':''}>模板编辑</a><a href="annotate.html" ${!isEditor?'aria-current="page"':''}>关键帧标注</a><a href="stand_library.html">机位线图册 ↗</a></nav>
  <div class="local">本地处理 · 文件不上传</div>`;
  checkLibrary(library);
  try{
    for(const obj of Object.values(JSON.parse(localStorage.getItem(customStore)||'{}'))) merge(obj);
  } catch { message('本地模板缓存不可用，仍可使用 JSON 导入和保存。','warning'); }
  let id=library.stands[presets.example].layout_id;
  if(location.hash.startsWith('#template=')){
    try {
      const incoming=JSON.parse(decodeURIComponent(location.hash.slice(10)));
      requireValue(incoming?.source?.kind==='manual_template' && !Object.keys(incoming.stands).length,'无效的模板链接。');
      id=merge(incoming);
    } catch { message('模板链接无效，请重新打开配置文件。','error'); }
  }
  refreshLibrary(id);
}
async function readJSON(file){
  requireValue(file && file.size<=8*1024*1024,'请选择不超过 8 MB 的 JSON 配置。');
  try {return JSON.parse((await file.text()).replace(/^\uFEFF/,''));}
  catch {throw Error('无法解析 JSON，请检查文件内容。');}
}
function picker(id,fn){
  $(id).onchange=guard(async e=>{
    const file=e.target.files[0];
    e.target.value='';
    if(file) await fn(file);
  });
}
function chart(rows,active=-1){
  const W=880,H=304,mid=163,l=69;
  const end=Math.max(4,rows.at(-1).x_m+1.35);
  const half=Math.max(1.52,...rows.flatMap(r=>r.y_range_m.map(Math.abs)));
  const scale=Math.min((W-l-53)/end,97/half);
  const x=v=>l+v*scale, y=v=>mid-v*scale;
  const step=Math.max(1,Math.ceil(32/scale));
  let svg=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="停止线平面样图" font-family="system-ui,Noto Sans CJK SC,sans-serif">
    <rect width="100%" height="100%" fill="#102a3c"/>`;
  for(let j=0;j<=end;j+=step){
    svg+=`<path d="M${x(j)} 54V272" stroke="#355465" stroke-dasharray="3 5"/><text x="${x(j)}" y="289" fill="#9eb9c6" font-size="13" text-anchor="middle">${j}</text>`;
  }
  svg+=`<path d="M${l} ${mid}H${x(end)}" stroke="#ffcc53" stroke-width="8"/>
    <path d="M${x(end)} ${mid}H822" stroke="#ffcc53" stroke-dasharray="10 8" stroke-width="5" opacity=".62"/>
    <g fill="#ffcc53" font-size="16"><text x="835" y="169">+X</text><text x="14" y="80">+Y</text></g>
    <text x="840" y="289" fill="#b5cdd7" font-size="14">m</text>`;
  const minGap=Math.min(...rows.slice(1).map((r,i)=>(r.x_m-rows[i].x_m)*scale));
  for(const [i,r] of rows.entries()){
    const a=x(r.x_m),color=active===i?'#54ebd2':'#ffcc53';
    const text=i===active||minGap>36 || (!i && active<0);
    svg+=`<g data-line="${i}" style="cursor:pointer"><title>S${r.id} · ${fmt(r.x_m)} m　${esc(r.aircraft)}</title>
      <path d="M${a} ${y(r.y_range_m[1])} V${y(r.y_range_m[0])}" stroke="${color}" stroke-width="9"/>
      <rect x="${a-15}" y="4" width="30" height="255" fill="transparent"/>`;
    if(text) svg+=`<text text-anchor="middle" x="${a}" y="24" font-size="17" font-weight="650" fill="${color}">S${r.id}</text>`;
    if(minGap>78 || active===i) svg+=`<text text-anchor="middle" x="${a}" y="45" font-size="14" fill="#deebf1">${r.x_m.toFixed(2)} m</text>`;
    svg+='</g>';
  }
  return svg+'</svg>';
}
function lineTable(rows,active=-1,editable=false){
  return '<table><thead><tr><th>编号</th><th>距端点 / m</th><th>方向</th><th>适用机型</th></tr></thead><tbody>'+
    rows.map((r,i)=>`<tr ${editable?'data-i="'+i+'"':''} class="${i===active?'selected':''}"><td>${editable?'<button>S'+r.id+'</button>':'S'+r.id}</td><td>${fmt(r.x_m)}</td><td>${sideName(r)}</td><td>${esc(r.aircraft)||'未标注'}</td></tr>`).join('')+'</tbody></table>';
}
