"use strict";
// A frame is always a frozen original-size bitmap. Display zoom never changes saved pixels.
function waitForMedia(el,evt,run) {
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(failed,20000);
    function clean(){
      clearTimeout(timer);
      el.removeEventListener(evt,done);
      el.removeEventListener('error',failed);
    }
    function done(){clean();resolve();}
    function failed(){clean();reject(Error('无法解码媒体，请换用浏览器支持的视频或导入关键帧 PNG。'));}
    el.addEventListener(evt,done);
    el.addEventListener('error',failed);
    try{run();}catch(e){clean();reject(e);}
  });
}
async function readSource(file){
  const image=/^image\/(png|jpeg|webp)$/.test(file.type);
  requireValue(image||file.type.startsWith('video/')||/\.(mp4|webm|mov)$/i.test(file.name),'请打开视频或 PNG、JPEG、WebP 关键帧。');
  const url=URL.createObjectURL(file);
  const el=document.createElement(image?'img':'video');
  try{
    if(!image){
      el.preload='auto';el.muted=true;el.playsInline=true;
      await waitForMedia(el,'loadeddata',()=>{el.src=url;});
      requireValue(Number.isFinite(el.duration)&&el.duration>0,'无法读取视频时长。');
    } else {
      el.src=url;await el.decode();
    }
    const hash=await sha(await file.arrayBuffer());
    return {file,image,el,url,hash,last:image?0:Math.max(0,Math.ceil(el.duration*fps-1e-5)-1)};
  }catch(e){URL.revokeObjectURL(url);throw e;}
}
async function bitmap(src,n){
  requireValue(Number.isInteger(n)&&n>=0&&n<=src.last,'帧号不在文件范围内。');
  if(!src.image){
    // Seek inside the target 100 ms interval to avoid presentation time boundary rounding.
    const t=Math.min((n+.25)/fps,src.el.duration-.00001);
    if(src.el.currentTime!==t || src.el.seeking)
      await waitForMedia(src.el,'seeked',()=>{src.el.currentTime=t;});
  }
  return await createImageBitmap(src.el);
}
let rejection=null;
function checkOriginal(data){
  if(!source?.image||!data?.review?.original_png_sha256)return false;
  requireValue(source.hash===data.review.original_png_sha256,
    '当前图片与拒绝记录不匹配，请打开同组的无标注原帧 PNG。');
  return true;
}
function showRejection(data){
  const verified=checkOriginal(data);
  rejection=data;
  $('failureSource').textContent=verified?
    '已核对无标注原帧 PNG · 视频帧 #'+data.review.frame_index+'。拒绝记录不参与投影。':
    '当前文件未自动核对关联，请确认机位和视频。拒绝记录不参与投影。';
  $('failure').hidden=!data;
  $('reason').textContent=data ? data.stand+' 自动匹配失败 · '+data.match.reason : '';
}
$('detach').onclick=()=>{showRejection(null);invalidate();};
function checkRejection(data){
  checkAirport(data);
  requireValue(data?.status==='match_failed' && typeof data?.stand==='string' &&
    typeof data.match?.reason==='string' && typeof data.algorithm_sha256==='string',
    '拒绝记录缺少机位号、算法指纹或诊断信息。');
  validGate(gate(data.stand));
}
function release(src){
  if(!src)return;
  if(!src.image){src.el.removeAttribute('src');src.el.load();}
  URL.revokeObjectURL(src.url);
}
function syncTime(){
  $('timeline').hidden=!source||source.image;
  if(!source||source.image)return;
  $('frame').max=$('seek').max=source.last;
  $('frame').value=$('seek').value=index;
  $('clock').textContent='/ '+source.last+' · '+(index/fps).toFixed(1)+' s';
  $('keyframes').replaceChildren(new Option('跳到关键帧',''),
    ...presets.fleet30.frame_indices.filter(k=>k<=source.last).map(k=>new Option('第 '+k+' 帧',k)));
  $('prev').disabled=busy||!index;$('next').disabled=busy||index===source.last;
  for(const id of ['frame','seek','keyframes'])$(id).disabled=busy;
}
function applyFrame(src,n,image){
  const resetZoom=source!==src;
  if(resetZoom){release(source);showRejection(null);}
  source=src;frame?.close();frame=image;index=n;points={};which='O';undo=[];changed=false;
  $('source').textContent=src.file.name+' · '+W()+' × '+H();
  $('empty').hidden=true;
  $('markers').checked=true;
  $('cursor').textContent='原图像素坐标';
  setPan(false);drag=null;
  if(resetZoom)fit();
  syncTime();update();
}
function canReplace(){
  return !changed||!Object.keys(points).length||confirm('当前标注尚未保存。继续将清空画面上的点位。');
}
async function loading(task){
  if(busy)return;
  busy=true;message('正在读取画面…');syncTime();update();
  try{
    await task();
    message();
  }finally{busy=false;syncTime();update();}
}
const openFile=guard(async file=>{
  if(!canReplace())return;
  await loading(async()=>{
    const src=await readSource(file);
    try{applyFrame(src,0,await bitmap(src,0));}
    catch(e){if(src!==source)release(src);throw e;}
  });
});
const go=guard(async n=>{
  if(n===index||!canReplace()){syncTime();return;}
  await loading(async()=>applyFrame(source,n,await bitmap(source,n)));
});
$('choose').onclick=$('browse').onclick=()=>$('file').click();
picker('file',openFile);
$('prev').onclick=()=>go(index-1);
$('next').onclick=()=>go(index+1);
$('seek').oninput=()=>{$('frame').value=$('seek').value;};
$('seek').onchange=()=>go(+$('seek').value);
$('frame').onchange=()=>go($('frame').valueAsNumber);
$('frame').onkeydown=e=>{if(e.key==='Enter')e.target.blur();};
$('keyframes').onchange=e=>{if(e.target.value!=='')go(+e.target.value);};
$('stage').ondragover=e=>{e.preventDefault();$('stage').classList.add('drag');};
$('stage').ondragleave=()=>$('stage').classList.remove('drag');
$('stage').ondrop=e=>{
  e.preventDefault();$('stage').classList.remove('drag');
  if(e.dataTransfer.files[0])openFile(e.dataTransfer.files[0]);
};
function checkPoints(map,w,h){
  for(const k of keys){
    const xy=map?.[k];
    if(xy===null&&['A','B'].includes(k))continue;
    requireValue(Array.isArray(xy)&&xy.length===2&&xy.every(Number.isFinite)
      &&xy[0]>=0&&xy[1]>=0&&xy[0]<=w-1&&xy[1]<=h-1,'点 '+k+' 缺失或超出画面。');
  }
  requireValue(Math.hypot(...map.O.map((x,i)=>x-map.X[i]))>=1,'交点 O 与方向点 X 不能重合。');
  if(map.A)requireValue(map.A[0]<map.O[0],'A 应在交点 O 的画面左侧。');
  if(map.B)requireValue(map.B[0]>map.O[0],'B 应在交点 O 的画面右侧。');
}
$('save').onclick=guard(()=>{
  validSelection();
  requireValue(frame&&complete()&&!busy,'请先完成标记。');
  checkPoints(points,W(),H());
  const id=$('layout').value;
  requireValue(!rejection||gate(rejection.stand)===stand(),'机位号与拒绝记录不一致。请核对编号，或先解除关联。');
  if(!confirmBinding())return;
  const result={
    schema:'vdgs.manual-annotation.v1',status:'manual_review',airport,stand:stand(),
    source:{name:source.file.name,sha256:source.hash,size_bytes:source.file.size,
      kind:source.image?'image':'video',image_size:[W(),H()],
      frame_index:source.image?null:index,fps_assumed:source.image?null:fps,
      time_s:source.image?null:index/fps,seek_s:source.image?null:source.el.currentTime},
    pixel_convention:'full image, pixel centre (0,0) at upper left, +u right, +v down',
    points_px:points,occluded:keys.filter(k=>points[k]===null),
    point_roles:{O:'terminal_T_intersection',X:'centerline_away_from_terminal',A:'screen_left_tip',B:'screen_right_tip'},
    layout_id:id,template:pack(id,names[id],layout()),
    auto_rejection:rejection,
    library_layout_id:idOfStand()||null,stand_identity_verified:false,
    preview:!fieldOverlay&&projection?.stops?{source:'template_projection_only',...projection,
      camera:presets.fleet30,sensors:presets.sensors}:null,
    preview_issue:projection?.issue||null
  };
  saveJSON(airport+'_'+stand()+'_'+(source.image?'image':'f'+index)+'_manual.json',result);
  changed=false;
  message('已保存人工标注及模板，状态为待复核。原有自动结果未改动。');
});
$('restore').onclick=()=>{
  if(!source){message('请先打开原视频或图片，再载入标注或拒绝记录。','warning');return;}
  $('annotation').click();
};
picker('annotation',async file=>{
  const data=await readJSON(file);
  const field=data?.schema==='vdgs.field-projection.v1'?data:null;
  const db=field?field.annotation:data;
  checkAirport(db);
  if(field){
    const p=field.projection,rows=db.template?.layouts?.[db.layout_id]?.stop_lines;
    const pair=a=>Array.isArray(a)&&a.length===2&&a.every(xy=>Array.isArray(xy)&&xy.length===2&&xy.every(Number.isFinite));
    requireValue(source.image&&db.schema==='vdgs.manual-annotation.v1'&&pair(p?.axis)&&
      Array.isArray(rows)&&Array.isArray(p.stops)&&p.stops.length===rows.length&&
      p.stops.every((s,i)=>s.id===rows[i].id&&pair(s.ends))&&
      Number.isFinite(p.span_m)&&Number.isFinite(p.height_m)&&Array.isArray(p.reasons)&&
      p.reasons.every(r=>typeof r==='string')&&p.endpoint_residual_px&&
      Object.values(p.endpoint_residual_px).every(Number.isFinite),'现场投影文件无效。');
    if(p.match_scope==='stop_count_only'||p.centers_px!==undefined){
      requireValue(p.match_scope==='stop_count_only'&&p.expected_count===rows.length&&
        Array.isArray(p.centers_px)&&p.centers_px.every(pt=>pair([pt,pt]))&&
        (p.observed_count===null?p.centers_px.length===0:p.observed_count===p.centers_px.length)&&
        (p.observed_count===p.expected_count)===(p.reasons.length===0),'停止线条数记录与实测交点不一致。');
    }
  }
  if(db?.status==='match_failed'){
    checkRejection(db);
    const key=gate(db.stand);
    if(!checkOriginal(db)&&!confirm('请核实当前画面确属 '+key+'，并确认关联这份拒绝记录。'))return;
    $('stand').value=key;
    if(!manualChoice&&idOfStand())$('layout').value=idOfStand();
    showRejection(db);
    invalidate();showTemplate();
    return;
  }
  if(db?.auto_rejection){
    checkRejection(db.auto_rejection);
    checkOriginal(db.auto_rejection);
    requireValue(gate(db.auto_rejection.stand)===db.stand,'拒绝记录与标注机位不一致。');
  }
  requireValue(db?.schema==='vdgs.manual-annotation.v1'&&db.status==='manual_review','请选择本页导出的人工标注 JSON。');
  const meta=db.source;
  requireValue(source&&meta?.sha256===source.hash&&meta.size_bytes===source.file.size
    &&meta.kind===(source.image?'image':'video') && meta.image_size?.[0]===W() && meta.image_size?.[1]===H(),
    '文件校验值或尺寸不符，请先打开原始视频或图片。');
  requireValue(source.image?meta.frame_index===null:meta.fps_assumed===fps,'标注的帧率或媒体类型与当前设置不同。');
  checkLibrary(db.template);
  requireValue(Object.keys(db.template.stands).length===0&&Object.keys(db.template.layouts).length===1&&
    Object.hasOwn(db.template.layouts,db.layout_id),'标注中的模板关联无效。');
  validGate(db.stand);checkPoints(db.points_px,W(),H());
  if(!canReplace())return;
  const n=source.image?0:meta.frame_index;
  await loading(async()=>{
    const image=await bitmap(source,n);
    const previous=library.layout_names?.[db.layout_id];
    try{merge(db.template);}catch(e){image.close();throw e;}
    if(!previous&&Object.hasOwn(presets.stand_library.layouts,db.layout_id))
      delete library.layout_names[db.layout_id];
    applyFrame(source,n,image);
    refreshLibrary(db.layout_id);
    showRejection(db.auto_rejection||null);
    manualChoice=true;
    $('stand').value=db.stand;
    points=Object.fromEntries(keys.map(k=>[k,db.points_px[k]]));
    fieldOverlay=field;
    showTemplate();$('focus').click();
  });
  message(field?'已核对原图并载入现场投影。修改点位、模板或机位后需重新解算。':'已核对原文件并还原人工标注。投影根据点位重新计算。');
});
window.addEventListener('beforeunload',e=>{
  if(changed&&Object.keys(points).length){e.preventDefault();e.returnValue=true;}
});
showTemplate();
