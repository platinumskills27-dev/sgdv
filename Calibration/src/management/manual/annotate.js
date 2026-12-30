"use strict";
start();
const canvas=$('canvas'),ctx=canvas.getContext('2d');
const labels={O:'T 形交点',X:'中心线方向点',A:'横线画面左端',B:'横线画面右端'};
const instructions={
  O:'点击靠航站楼一侧，最终停止线与中心线的交点。',
  X:'沿中心线远离航站楼，选择较远且看得清的一点。',
  A:'标记最终横线在画面中的左端，无法看清时选择遮挡。',
  B:'标记最终横线在画面中的右端，无法看清时选择遮挡。'
};
const keys=Object.keys(labels),fps=10;
let baseLibrary=presets.stand_library;
let manualChoice=location.hash.startsWith("#template=");
let fieldOverlay=null;
let source=null,index=0,frame=null,points={},which='O',undo=[],projection=null;
let panMode=false,space=false,drag=null,zoom=1,centre=[0,0],busy=false,changed=false;
const layout=() => library.layouts[$('layout').value];
const stand=() => gate($('stand').value);
const W=()=>frame?.width||1280,H=()=>frame?.height||720;
const complete=()=>keys.every(k=>Object.hasOwn(points,k));
const idOfStand=()=>library.stands[stand()]?.layout_id;
function validSelection(){
  validGate(stand());checkLayout(layout());
}
function confirmBinding(){
  if(idOfStand()===$('layout').value)return true;
  return confirm(stand()+' 将使用「'+names[$('layout').value]+'」。'+(idOfStand()?'该选择与原库不同。':'库中没有这个机位。')+'确认使用此模板吗？');
}
function binding(){
  const original=idOfStand();
  const id=$('layout').value;
  $('binding').textContent=!stand()?'输入机位号后可按原库查找，也可以直接指定模板。':
    !original?'新机位，将关联当前模板。':
    original===id?'所选模板与库中 '+stand()+' 的配置一致。':
    '当前选择将覆盖副本中 '+stand()+' 的原配置「'+names[original]+'」。';
  $('binding').className=stand()&&original!==id?'space warning':'space';
  $('useExisting').disabled=!original;
  $('exportDb').disabled=!stand();
}
function showTemplate(){
  const rows=layout().stop_lines;
  $('rows').innerHTML=lineTable(rows);
  $('stamp').innerHTML=chart(rows);
  $('count').textContent=rows.length+' 条';
  binding();update();
}
$('stand').oninput=()=>{
  changed=true;
  if(!manualChoice&&idOfStand()){$('layout').value=idOfStand();showTemplate();}
  else {binding();update();}
};
$('stand').onchange=()=>{$('stand').value=stand();binding();};
$('useExisting').onclick=()=>{
  if(!idOfStand())return;
  $('layout').value=idOfStand();manualChoice=false;
  changed=true;showTemplate();message('已载入 '+stand()+' 原有的机位线。');
};
$('layout').onchange=()=>{manualChoice=true;changed=true;showTemplate();message();};
$('load').onclick=()=>$('config').click();
picker('config',async file=>{
  const db=await readJSON(file);
  const first=merge(db);
  const isLibrary=Object.keys(db.stands).length>0;
  if(isLibrary){
    baseLibrary=clone(db);
    library.stands=clone(db.stands);
  }
  manualChoice=!isLibrary;
  const selected=db.stands[stand()]?.layout_id||first;
  refreshLibrary(selected);changed=true;showTemplate();
  message('已选择「'+names[selected]+'」，请核对机位号和样图。');
});
$('exportDb').onclick=guard(()=>{
  validSelection();
  if(!confirmBinding())return;
  const key=stand(),id=$('layout').value,db=clone(baseLibrary);
  db.layouts[id]=clone(layout());
  if(library.layout_names?.[id]) (db.layout_names??={})[id]=names[id];
  const old=db.stands[key];
  if(old?.layout_id!==id){
    db.stands[key]={...old,layout_id:id,evidence:'manual',previous_layout_id:old?.layout_id||null};
  }
  db.manual_binding={airport,stand:key,layout_id:id,source:'manual_selection',verified:false};
  checkLibrary(db);
  saveJSON('stand_library_'+airport+'_'+key+'.json',db);
  message('已导出 '+key+' 的机位库副本。仅配置模板关联，没有改写自动标定结果。');
});

function invalidate(){
  fieldOverlay=null;
  changed=true;
  message();
}
function snapshot(){
  undo.push({points:clone(points),which});
  if(undo.length>100)undo.shift();
  invalidate();
}
function advance(){
  which=keys.find(k=>!Object.hasOwn(points,k))||which;
}
function edit(k,xy){
  points[k]=xy;which=k;
  update();
}
function update(){
  if(fieldOverlay){
    const doc=fieldOverlay.annotation;
    if(!source?.image||source.hash!==doc.source.sha256||stand()!==doc.stand||
       $('layout').value!==doc.layout_id||keys.some(k=>JSON.stringify(points[k])!==JSON.stringify(doc.points_px[k]))||
       JSON.stringify(layout().stop_lines)!==JSON.stringify(doc.template.layouts[doc.layout_id].stop_lines))fieldOverlay=null;
  }
  projection=fieldOverlay?.projection||(frame?projectLayout(points,layout().stop_lines,W(),H()):null);
  const status=[];
  if(fieldOverlay){
    status.push('现场人工解算 · 雷达高度 '+projection.height_m.toFixed(3)+' m。');
    const countOnly=projection.match_scope==='stop_count_only';
    if(countOnly)status.push('绿色圆圈为实测交点。检出 '+(projection.observed_count??'不可用')+' 条，模板 '+projection.expected_count+' 条。');
    status.push(projection.reasons.length?'核对未通过。'+projection.reasons.join('。')+'。':
      countOnly?'停止线条数一致，仍需人工复核。':'旧版核对通过，仍需人工复核。');
  }else if(projection?.issue)status.push(projection.issue+' 现场原图可保存标注，完成标定和验证后载入验证目录中的 projection.json。');
  if(projection?.stops){
    status.push('方向点距原点 '+projection.span_m.toFixed(2)+' m。');
    const errors=Object.entries(projection.endpoint_residual_px);
    if(errors.length)status.push('端点投影偏差 '+errors.map(([k,v])=>k+' '+v.toFixed(2)+' px').join(' · ')+'。');
  }
  const hidden=keys.filter(k=>points[k]===null);
  if(hidden.length)status.push(hidden.join('、')+' 遮挡，未补点。');
  if(complete())status.push('请核对叠加位置与机位号。');
  $('check').textContent=status.join(' ');
  $('check').hidden=!status.length;
  $('check').className=projection?.issue||projection?.reasons?.length||hidden.length?'warning':'notice';
  $('points').replaceChildren(...keys.map(k=>{
    const p=points[k],el=document.createElement('button');
    el.dataset.point=k;
    el.setAttribute('aria-pressed',which===k);
    el.innerHTML='<b>'+k+'</b>'+labels[k]+'<small>'+(p?p.map(v=>v.toFixed(1)).join(', '):p===null?'遮挡':'待标记')+'</small>';
    el.onclick=()=>{which=k;setPan(false);$('markers').checked=true;update();canvas.focus({preventScroll:true});};
    return el;
  }));
  $('hint').textContent=complete()?'点击点位名称重新标记，或在画面中直接拖动。':instructions[which];
  $('occlude').disabled=busy||!frame||!['A','B'].includes(which)||points[which]===null;
  $('undo').disabled=busy||!undo.length;
  $('reset').disabled=busy||!Object.keys(points).length;
  $('save').disabled=busy||!frame||!complete()||!stand();
  $('restore').disabled=busy;
  draw();
}
$('occlude').onclick=()=>{
  snapshot();points[which]=null;advance();update();
};
$('undo').onclick=()=>{
  if(undo.length){({points,which}=undo.pop());invalidate();update();}
};
$('reset').onclick=()=>{snapshot();points={};which='O';update();};
function setPan(v){
  panMode=v;$('pan').setAttribute('aria-pressed',v);
  canvas.style.cursor=v||space?'grab':'crosshair';
}
$('pan').onclick=()=>setPan(!panMode);
function rect(){return canvas.getBoundingClientRect();}
function factor(){return zoom*Math.min(rect().width/W(),rect().height/H());}
function screen([u,v]){
  const k=factor();
  return [(u-centre[0])*k+rect().width/2,(v-centre[1])*k+rect().height/2];
}
function pixel([u,v]){
  const k=factor();
  return [(u-rect().width/2)/k+centre[0],(v-rect().height/2)/k+centre[1]];
}
function constrain(p){
  return [Math.max(0,Math.min(p[0],W()-1)),Math.max(0,Math.min(p[1],H()-1))];
}
function clampView(){
  const k=factor();
  centre=centre.map((a,i)=>{
    const size=i?H():W(),half=Math.min(size/2,(i?rect().height:rect().width)/(2*k));
    return Math.max(half-.5,Math.min(a,size-half-.5));
  });
}
function magnify(f,anchor=[rect().width/2,rect().height/2]){
  if(!frame)return;
  const before=pixel(anchor);
  zoom=Math.min(48,Math.max(1,zoom*f));
  const after=pixel(anchor);
  centre=centre.map((x,i)=>x+before[i]-after[i]);clampView();draw();
}
function fit(){
  centre=[(W()-1)/2,(H()-1)/2];
  zoom=1;draw();
}
$('fit').onclick=fit;
$('focus').onclick=()=>{
  if(!frame)return;
  centre=points.O?[...points.O]:[W()*.5,H()*.58];
  zoom=5;clampView();draw();
};
$('plus').onclick=()=>magnify(1.5);
$('minus').onclick=()=>magnify(1/1.5);
function pointer(e){const r=rect();return [e.clientX-r.left,e.clientY-r.top];}
function draw(){
  const box=rect(),dpr=devicePixelRatio||1;
  const width=Math.round(box.width*dpr),height=Math.round(box.height*dpr);
  if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,box.width,box.height);
  $('scale').textContent=zoom.toFixed(1)+'×';
  if(!frame)return;
  const [x,y]=screen([-.5,-.5]),k=factor();
  ctx.save();
  ctx.imageSmoothingEnabled=k<7;
  if($('contrast').checked)ctx.filter='contrast(165%) saturate(190%) brightness(115%)';
  ctx.drawImage(frame,x,y,W()*k,H()*k);ctx.restore();
  function line(a,b,color,dash=[]){
    ctx.save();ctx.beginPath();ctx.moveTo(...screen(a));ctx.lineTo(...screen(b));
    ctx.setLineDash(dash);ctx.lineWidth=3;ctx.strokeStyle='#102a3c99';ctx.stroke();
    ctx.lineWidth=1.65;ctx.strokeStyle=color;ctx.stroke();ctx.restore();
  }
  function tag(s,x,y,color){
    ctx.font='bold 12px monospace';ctx.fillStyle='#102939e6';
    ctx.fillRect(x-4,y-12,ctx.measureText(s).width+8,17);
    ctx.fillStyle=color;ctx.fillText(s,x,y);
  }
  if($('show').checked && projection?.stops){
    line(...projection.axis,'#ffcb52',[6,4]);
    const visible=[];
    for(const r of projection.stops){
      line(...r.ends,'#ffcb52',[6,3]);
      const ends=r.ends.map(screen).sort((a,b)=>b[0]-a[0]);
      if(ends[0][1]>0 && ends[0][1]<box.height && ends[0][0]>0 && ends[1][0]<box.width)
        visible.push([r.id,...ends[0]]);
    }
    // Keep labels outside the narrow inspection area, even for foreshortened bars.
    const right=Math.max(...visible.map(r=>r[1]))+36;
    let lastY=box.height-9;
    for(const [id,u,v] of visible){
      const y=Math.min(lastY,v);
      if(y<12||right>box.width-20)break;
      ctx.beginPath();ctx.moveTo(u+3,v);ctx.lineTo(right-5,y);
      ctx.strokeStyle='#ffcb529c';ctx.lineWidth=1;ctx.stroke();
      tag('S'+id,right,y+4,'#ffcb52');lastY=y-19;
    }
  }
  if(!$('markers').checked)return;
  for(const pt of projection?.centers_px||[]){
    const [u,v]=screen(pt);
    ctx.beginPath();ctx.arc(u,v,10,0,2*Math.PI);
    ctx.lineWidth=2;ctx.strokeStyle='#85ff65';ctx.stroke();
  }
  const color='#43ffe2';
  if(points.O)for(const name of ['A','B','X'])if(points[name])line(points.O,points[name],color);
  for(const name of keys){
    if(!points[name])continue;
    const [u,v]=screen(points[name]);
    ctx.beginPath();ctx.arc(u,v,name===which?6:4.5,0,2*Math.PI);
    ctx.fillStyle='#0c283eaa';ctx.fill();ctx.strokeStyle=name===which?'white':color;ctx.lineWidth=2;ctx.stroke();
    ctx.fillStyle=color;ctx.fillRect(u-1,v-1,2,2);
    tag(name,u+(name==='A'?-17:7),v+(name==='X'?-11:20),color);
  }
}
for(const id of ['contrast','show','markers'])$(id).onchange=draw;
new ResizeObserver(()=>{if(frame)clampView();draw();}).observe(canvas);
canvas.onwheel=e=>{e.preventDefault();magnify(Math.exp(-e.deltaY*.0018),pointer(e));};
canvas.oncontextmenu=e=>e.preventDefault();
canvas.onpointerdown=e=>{
  if(!frame||busy||drag)return;
  canvas.focus({preventScroll:true});
  const uv=pointer(e),p=pixel(uv);
  if(panMode||space||e.button!==0){
    drag={pan:true,uv,origin:centre.slice()};
  }else{
    if(!$('markers').checked){$('markers').checked=true;draw();return;}
    if(p[0]<-.5||p[0]>=W()-.5||p[1]<-.5||p[1]>=H()-.5)return;
    const hit=keys.filter(n=>points[n]).map(n=>{
      const q=screen(points[n]);
      return {n,dist:Math.hypot(uv[0]-q[0],uv[1]-q[1])};
    }).sort((a,b)=>a.dist-b.dist)[0];
    const nearby=hit && hit.dist<7 && !e.altKey;
    snapshot();
    drag={key:nearby?hit.n:which,placed:!nearby,uv};
    if(nearby){which=hit.n;update();}else edit(which,constrain(p));
  }
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove=e=>{
  const uv=pointer(e),p=pixel(uv);
  if(frame)$('cursor').textContent=p.map(x=>x.toFixed(1)).join(' , ')+' px';
  if(!drag)return;
  if(drag.pan){
    centre=drag.origin.map((v,i)=>v-(uv[i]-drag.uv[i])/factor());clampView();draw();
  }else edit(drag.key,constrain(p));
};
canvas.onpointerup=canvas.onpointercancel=()=>{
  if(drag?.placed){advance();update();}
  drag=null;
};
canvas.onkeydown=e=>{
  if(e.code==='Space'){e.preventDefault();space=true;canvas.style.cursor='grab';return;}
  const dir={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(dir && points[which]&&!busy){
    e.preventDefault();snapshot();
    edit(which,constrain(points[which].map((v,i)=>v+dir[i]*(e.shiftKey ? 0.1 : 1))));
  }
};
canvas.onkeyup=canvas.onblur=e=>{
  if(e.code==='Space'||e.type==='blur'){space=false;setPan(panMode);}
};
