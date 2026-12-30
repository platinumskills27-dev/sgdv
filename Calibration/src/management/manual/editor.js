"use strict";
start();
let rows=[],active=0,source='',dirty=false;
const historyRows=[];
const types=new Set();
const busyLock=['save','use','png','add','append','clear','remove'];
function push(){
  if(source && $('name').value===names[source]){
    $('name').value=library.layout_names?.[source]
      ? names[source].slice(0,65)+' 副本'
      : '基于 '+names[source].split(' · ')[0]+' 的模板';
  }
  historyRows.push({rows:clone(rows),active});
  if(historyRows.length>100) historyRows.shift();
  dirty=true;
}
function side(r){
  return r.y_range_m[0]===0?'left':r.y_range_m[1]===0?'right':'both';
}
function setSide(r,s,w){
  r.y_range_m=[s==='left'?0:-w,s==='right'?0:w];
}
function showInvalid(text){
  $('invalid').hidden=!text;
  $('invalid').textContent=text;
  busyLock.forEach(id=>$(id).disabled=!!text);
  $('remove').disabled=!!text||active===0;
  $('planes').querySelectorAll('button').forEach(b=>b.disabled=!!text);
  $('side').querySelectorAll('button').forEach(b=>b.disabled=!!text||active===0);
  $('undo').disabled=!text&&!historyRows.length;
  $('state').textContent=text?'输入待修正':dirty?'未保存的修改':'独立模板';
}
function paint(resetInputs=true){
  const row=rows[active],s=side(row);
  $('index').textContent='S'+row.id;
  $('count').textContent=rows.length+' 条';
  $('chart').innerHTML=chart(rows,active);
  $('rows').innerHTML=lineTable(rows,active,true);
  if(resetInputs){
    $('distance').value=row.x_m;
    $('width').value=Math.max(...row.y_range_m.map(Math.abs));
  }
  $('distance').disabled=active===0;
  $('guide').textContent=active===0?'首线为 T 形横线，距离固定为 0 m，不能删除。':'面朝机坪方向区分左右。距离变更后自动重新编号。';
  for(const b of $('side').children) b.setAttribute('aria-pressed',b.dataset.side===s);
  const selected=list(row.aircraft);
  $('nplanes').textContent=selected.length+' 项已选';
  const buttons=[...types].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})).map(type=>{
    const btn=document.createElement('button');
    btn.textContent=type;
    btn.setAttribute('aria-pressed',selected.includes(type));
    btn.onclick=()=>changeTypes(selected.includes(type)?selected.filter(x=>x!==type):[...selected,type]);
    return btn;
  });
  $('planes').replaceChildren(...buttons);
  showInvalid('');
}
function changeTypes(arr){
  push();
  rows[active].aircraft=[...new Set(arr)].join(' ');
  paint();
}
function reset(id){
  source=id||'';
  $('layout').value=source;
  rows=id?clone(library.layouts[id].stop_lines):[{id:1,x_m:0,y_range_m:[-1.52,1.52],aircraft:''}];
  for(const obj of Object.values(library.layouts)) {
    for(const row of obj.stop_lines) for(const item of list(row.aircraft)){
      types.add(item);
      const group=item.match(/^([A-Z0-9]+-)([0-9]+(?:\/[0-9]+)+)$/);
      if(group)for(const variant of group[2].split('/'))types.add(group[1]+variant);
    }
  }
  $('name').value=id?names[id]:'新建机位线';
  $('custom').value='';
  historyRows.length=0;
  active=0;
  dirty=false;
  paint();
}
function canSwitch(){
  return !dirty||confirm('切换将放弃当前未保存的修改。确定继续吗？');
}
function selectRow(idx){
  if(!$('invalid').hidden){$('invalid').scrollIntoView({block:'nearest'});return;}
  active=idx;paint();
}
$('rows').onclick=e=>{const tr=e.target.closest('[data-i]');if(tr)selectRow(+tr.dataset.i);};
$('chart').onclick=e=>{const g=e.target.closest('[data-line]');if(g)selectRow(+g.dataset.line);};
$('new').onclick=()=>{if(canSwitch()){message();$('lookup').value='';reset();$('name').select();}};
$('layout').onchange=()=>{
  if(!canSwitch()){$('layout').value=source;return;}
  message();$('lookup').value='';reset($('layout').value);
};
$('lookup').onchange=()=>{
  const key=gate($('lookup').value);
  if(!key) return;
  const id=library.stands[key]?.layout_id;
  if(!id){message('未找到机位 '+key+'，可新建模板。','warning');return;}
  if(canSwitch()){reset(id);$('lookup').value=key;message('已载入 '+key+' 的模板。');}
  else $('lookup').value='';
};
$('lookup').onkeydown=e=>{if(e.key==='Enter')e.target.blur();};
$('name').oninput=()=>{dirty=true;$('state').textContent='未保存的修改';};
$('open').onclick=()=>$('input').click();
picker('input',async file=>{
  const lib=await readJSON(file);
  checkLibrary(lib);
  if(!canSwitch())return;
  const id=merge(lib);
  refreshLibrary(id);reset(id);$('lookup').value='';
  message('已读取 '+file.name+'，包含 '+Object.keys(lib.layouts).length+' 个模板。');
});
function geometry(){
  const x=$('distance').valueAsNumber,w=$('width').valueAsNumber;
  dirty=true;
  if(!Number.isFinite(w)||w<=0||w>=Number.MAX_SAFE_INTEGER){showInvalid('请输入大于零的横线单侧长度。');return;}
  if(!Number.isFinite(x)||x>=Number.MAX_SAFE_INTEGER||(active!==0&&x<=0)||rows.some((r,i)=>i!==active&&r.x_m===x)){
    showInvalid('请输入正距离，不能与已有停止线重合。');return;
  }
  const row=rows[active];
  if(row.x_m!==x || Math.max(...row.y_range_m.map(Math.abs))!==w){
    push();
    if(row.x_m!==x) row.x_m=x;
    if(Math.max(...row.y_range_m.map(Math.abs))!==w)setSide(row,side(row),w);
    rows.sort((a,b)=>a.x_m-b.x_m);
    rows.forEach((r,i)=>r.id=i+1);
    active=rows.indexOf(row);
  }
  paint(false);
}
$('distance').oninput=geometry;
$('width').oninput=geometry;
$('side').onclick=e=>{
  const s=e.target.dataset.side;
  if(!s||active===0||s===side(rows[active]))return;
  push();setSide(rows[active],s,$('width').valueAsNumber);paint();
};
$('add').onclick=()=>{
  push();
  const last=rows.at(-1);
  const x=Number((last.x_m+2.5).toFixed(5));
  rows.push({id:rows.length+1,x_m:x,y_range_m:[0,1.52],aircraft:''});
  active=rows.length-1;paint();$('distance').select();
  $('rows').scrollTop=$('rows').scrollHeight;
};
$('remove').onclick=()=>{
  if(!active)return;
  push();rows.splice(active,1);
  rows.forEach((r,i)=>r.id=i+1);
  active=Math.min(active,rows.length-1);paint();
};
$('undo').onclick=()=>{
  if(!$('invalid').hidden){paint();return;}
  if(historyRows.length){({rows,active}=historyRows.pop());dirty=true;paint();}
};
$('clear').onclick=()=>changeTypes([]);
$('append').onclick=()=>{
  const arr=list($('custom').value.toUpperCase());
  if(!arr.length)return;
  for(const item of arr)types.add(item);
  changeTypes([...list(rows[active].aircraft),...arr]);$('custom').value='';
};
$('custom').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('append').click();};

async function output(){
  if($('custom').value.trim()) $('append').click();
  requireValue($('invalid').hidden,'请先修正停止线参数。');
  return await makeTemplate($('name').value,rows);
}
$('save').onclick=guard(async()=>{
  const lib=await output(),id=Object.keys(lib.layouts)[0];
  saveJSON(id+'.json',lib);
  const cached=remember(lib);
  refreshLibrary(id);source=id;dirty=false;paint();
  message('已导出模板 JSON。'+(cached?'也可在本浏览器的模板列表里选择。':'请在标注页导入下载的文件。'));
});
$('use').onclick=guard(async()=>{
  const lib=await output();
  const target='annotate.html#template='+encodeURIComponent(JSON.stringify(lib));
  remember(lib);
  window.open(target,'_blank','noopener');
  message('已将模板传给标注页。请另存 JSON 以便长期使用。');
});
$('png').onclick=guard(async()=>{
  const lib=await output();
  message('正在生成二维样图…');
  const id=Object.keys(lib.layouts)[0],lines=lib.layouts[id].stop_lines;
  const svg=chart(lines);
  const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}));
  const im=new Image();
  try {
    im.src=url;await im.decode();
    const canvas=document.createElement('canvas');
    const ctx=canvas.getContext('2d');
    ctx.font='15px sans-serif';
    const details=lines.map(r=>{
      const pieces=[''];
      for(const token of Array.from(r.aircraft||'未标注')){
        if(ctx.measureText(pieces.at(-1)+token).width>545)pieces.push('');
        pieces[pieces.length-1]+=token;
      }
      return pieces;
    });
    const height=410+details.reduce((acc,p)=>acc+22*p.length+15,0);
    requireValue(height<=8100,'样图过长，请缩短机型文字或先保存 JSON。');
    canvas.width=1760;canvas.height=2*height;
    ctx.scale(2,2);ctx.fillStyle='#102a3c';ctx.fillRect(0,0,880,height);
    ctx.font='bold 21px sans-serif';ctx.fillStyle='white';ctx.fillText(lib.layout_names[id],25,34,545);
    ctx.font='15px sans-serif';ctx.fillStyle='#bcd3e1';ctx.fillText('← 航站楼      平面样图 · m      机坪 →',590,33);
    ctx.drawImage(im,0,55,880,304);
    let y=390;
    lines.forEach((r,i)=>{
      ctx.fillStyle='#ffcc53';ctx.fillText('S'+r.id,30,y);
      ctx.fillStyle='#dcecf5';ctx.fillText(fmt(r.x_m)+' m',93,y,105);ctx.fillText(sideName(r),208,y);
      for(const line of details[i]){ctx.fillText(line,287,y);y+=22;}
      y+=15;
    });
    const blob=await new Promise(resolve=>canvas.toBlob(resolve));
    requireValue(blob,'生成 PNG 失败。');
    download(id+'.png',blob);message('已导出含机型与距离的二维样图。');
  } finally {URL.revokeObjectURL(url);}
});
reset($('layout').value);

window.addEventListener('beforeunload',e=>{
  if(dirty){e.preventDefault();e.returnValue=true;}
});
