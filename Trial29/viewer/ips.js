'use strict';
const $=id=>document.getElementById(id), text=(id,a)=>$(id).textContent=a;
const ok=Number.isFinite, fmt=(n,d=2)=>ok(n)?n.toFixed(d):'—', bound=(n,a,b)=>Math.min(b,Math.max(a,n));
const yellow='#ffbe48',cyan='#43ebff',muted='#bdcede',palette=['#6556ff','#159cf9','#00dbd2','#21ef97','#c8ef44','#ffb634','#ff405e'];
const colors=Array.from({length:128},(_,i)=>{
 const j=i/127*5.999,a=palette[j|0],b=palette[1+(j|0)];
 return 'rgb('+[1,3,5].map(k=>Math.round(parseInt(a.slice(k,k+2),16)*(1-j%1)+parseInt(b.slice(k,k+2),16)*(j%1))).join(',')+')'
});
let group,f,cloud=[],photo,patch,index=0,playing=false,timer,revision=0,view=0,angle,tilt,mag,pan,drag,queue=new Map(),resident=new Map(),busy=false;
const $seek=$('seek'), $play=$('play'), views=[...$('views').children];
for(const p of document.querySelectorAll('section')){
 const z=document.createElement('button');z.className='fs';z.title='全屏 / 还原';z.innerHTML='<svg><use href="#zoom"/></svg>';
 z.onclick=()=>document.fullscreenElement?document.exitFullscreen():p.requestFullscreen();
 p.firstElementChild.append(z);
}
function canvas(id){
 const el=$(id),w=el.clientWidth,h=el.clientHeight,r=Math.min(2,Math.max(1.5,devicePixelRatio));
 if(el.width!==Math.round(w*r)||el.height!==Math.round(h*r)){el.width=Math.round(w*r);el.height=Math.round(h*r)}
 const c=el.getContext('2d');c.setTransform(r,0,0,r,0,0);c.clearRect(0,0,w,h);
 c.lineCap='round';c.lineJoin='round';c.textBaseline='middle';return [c,w,h];
}
function line(c,a,b,col,l=1){c.strokeStyle=col;c.lineWidth=l;c.beginPath();c.moveTo(...a);c.lineTo(...b);c.stroke()}
function label(c,s,x,y,col,size=14,bg='',align='center'){
 c.font='500 '+size+'px "Segoe UI","Noto Sans CJK SC",sans-serif';c.textAlign=align;
 if(bg){c.fillStyle=bg;const w=c.measureText(s).width;c.fillRect(x-(align==='center'?w/2:0)-5,y-size*.7,w+10,size*1.4)}
 c.fillStyle=col;c.fillText(s,x,y)
}
function reset(i=0){view=i;angle=[.76,0,0][i];tilt=[.49,Math.PI/2,0][i];mag=1;pan=[0,0];views.forEach((b,k)=>b.classList.toggle('on',i===k));draw()}
views.forEach((b,i)=>b.onclick=()=>reset(i));$('reset').onclick=()=>reset();$('plus').onclick=()=>zoom(1.2);$('minus').onclick=()=>zoom(1/1.2);
function zoom(rate){mag=bound(mag*rate,.26,14);draw()}
const surface=$('cloud');
surface.onwheel=e=>{e.preventDefault();zoom(e.deltaY<0?1.12:1/1.12)};
surface.onpointerdown=e=>{surface.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,e.shiftKey||e.button===2||view!==0]};
surface.oncontextmenu=e=>e.preventDefault();
surface.onpointermove=e=>{
 if(!drag)return;
 const x=e.clientX-drag[0],y=e.clientY-drag[1];
 if(drag[2]){pan[0]+=x;pan[1]+=y}else{angle+=x*.009;tilt=bound(tilt+y*.008,-.25,Math.PI/2)}
 drag[0]=e.clientX;drag[1]=e.clientY;draw()
};
surface.onpointercancel=surface.onlostpointercapture=surface.onpointerup=()=>drag=null;surface.ondblclick=()=>reset();
function decode(raw){
 let s=atob(raw),b=new Uint8Array(s.length);for(let i=0;i<s.length;i++)b[i]=s.charCodeAt(i);
 if(b.length%8)throw Error('点云长度不符');
 return new Int16Array(b.buffer)
}
function points(c,coords,r){
 const buckets=Array.from({length:128},()=>[]),reflect=$('color').selectedIndex;
 for(let i=0;i<cloud.length;i+=4){
  const z=cloud[i+2]/100,u=coords(cloud[i]/100,cloud[i+1]/100,z);
  if(!u||u[0]<0||u[1]<0||u[0]>c.canvas.width||u[1]>c.canvas.height)continue;
  buckets[bound(Math.round((reflect?cloud[i+3]/255:z/12)*127),0,127)].push(u)
 }
 c.save();const alpha=c.globalAlpha;
 buckets.forEach((b,i)=>{if(!b.length)return;
  c.globalAlpha=i<3&&!reflect?.35*alpha:alpha;
  const a=i<3&&!reflect?r*.74:r*1.32;c.fillStyle=colors[i];c.beginPath();for(const [x,y] of b)c.rect(x-a/2,y-a/2,a,a);c.fill()});
 c.restore();
}
function draw(){
 const [c,w,h]=canvas('cloud');if(!f||!w)return;
 const sa=Math.sin(angle),ca=Math.cos(angle),st=Math.sin(tilt),ct=Math.cos(tilt),sz=Math.min(w/850,h/485),fs=bound(sz*13,10,21);
 const fy=f.focus??24, sy=view===1?Math.max(46,fy*2+15):view===2?29:Math.max(40,fy*.87+24);
 const scale=mag*Math.min(w/(view===1?66:79),h/sy);
 const ox=w/2+pan[0],oy=h*(view===1?.48:view===2?.73:.59)+pan[1];
 const unit=(x,y,z=0)=>[scale*(ca*x+sa*y),scale*((sa*x-ca*y)*st-ct*z)];
 const proj=(x,y,z=0)=>{const [a,b]=unit(x,y-fy,z);return [a+ox,b+oy]};
 if(view!==2){
  const step=scale<4?10:scale>37?1:2;
  for(let v=-180;v<=180;v+=step){
   let hue=v%10?'#1a3041':'#223c4e';
   line(c,proj(v,-180),proj(v,200),hue,.78);
   line(c,proj(-180,v),proj(180,v),hue,.78)
  }
 }else for(let j=-60;j<62;j+=2){line(c,proj(j,0,-5),proj(j,0,40),'#1d354a');line(c,proj(-100,0,j),proj(100,0,j),'#1d354a')}
 line(c,proj(0,-4),proj(0,151),yellow,2.25*sz);
 const g=f.guide||{},pt=g.contact_s_m;
 if(view!==2){
  const anchor=proj(0,group.lines[Math.floor(group.lines.length/2)][1]);
  const offsets=fs*1.55;
  group.lines.forEach(([id,y],i)=>{
   const active=id===group.goal,bar=group.bars?.[i];
   const left=bar?proj(...bar[0]):proj(-.66,y),right=bar?proj(...bar[1]):proj(.66,y);
   const hue=active?yellow:'#a8becd';
   line(c,left,right,hue,active?3:1.65);
   const ax=Math.max(fs*6,anchor[0]-fs*5.6);
   const maxY=h-fs*(ax<fs*13?9:4.2)-offsets*(group.lines.length-1)/2;
   const ay=Math.min(maxY,anchor[1])+((group.lines.length-1)/2-i)*offsets;
   line(c,[ax,ay],left,hue,.85);
   label(c,'L'+id.slice(1)+(active?' 目标线':''),ax-(active?2.85:1.22)*fs,ay,hue,fs,'#0a1926eb')
  })
 }
 if(f.corners){
  let p=f.corners.map(a=>proj(...a));
  for(let i=0;i<8;i++)for(let j of [1,2,4])if(!(i&j)){
   const a=p[i],b=p[i|j];line(c,a,b,'#42d9ee8f',1.2);
   for(let [x,y] of [[a,b],[b,a]]){
    let r=Math.min(.2,8/(Math.hypot(x[0]-y[0],x[1]-y[1])||1));line(c,x,[x[0]+(y[0]-x[0])*r,x[1]+(y[1]-x[1])*r],'#80efff',2)
   }
  }
 }
 points(c,proj,bound(sz*1.64*Math.pow(mag,.4),1.25,4));
 if(pt){
  const [x,y]=proj(...pt);line(c,[x-11,y],[x+11,y],yellow,1.6);line(c,[x,y-11],[x,y+11],yellow,1.6);
  c.strokeStyle=yellow;c.lineWidth=2;c.beginPath();c.arc(x,y,6,0,Math.PI*2);c.stroke();
  line(c,[x-5,y+5],[x-22,y+24],yellow);label(c,'鼻轮',x-37,y+25,yellow,fs,'#0a1926d0')
 }
 const ax=fs*3.5,ay=h-fs*4.9;
 for(const [v,s,col] of [[[1,0,0],'X','#fa9583'],[[0,1,0],'Y','#60ead2'],[[0,0,1],'Z','#65baff']]){
  const [dx,dy]=unit(...v).map(a=>a/scale*fs*2.2);
  if(Math.hypot(dx,dy)<2)continue;
  line(c,[ax,ay],[ax+dx,ay+dy],col,2);label(c,s,ax+dx*1.4,ay+dy*1.4,col,fs)
 }
 const m=[.1,.25,.5,1,2,5,10,20,50,100].filter(a=>a*scale<w*.18).pop()||.1;
 const x=w-24,y=h-fs*1.8;
 line(c,[x-scale*m,y],[x,y],muted,2);
 for(const u of [x-scale*m,x])line(c,[u,y-3],[u,y+3],muted,1.7);
 label(c,m+' m',x-scale*m*.5,y-fs*1.15,muted,fs*.9)
}
function rgbProjection(x,y,z){
 const t=group.cam.T,k=group.cam.K,[a,b,p,q,e]=group.cam.D;
 const [u,v,s]=t.slice(0,3).map(r=>r[0]*x+r[1]*y+r[2]*z+r[3]);if(s<=0)return;
 x=u/s;y=v/s;let r=x*x+y*y,A=1+r*(a+r*(b+e*r));
 return [k[0][0]*(x*A+2*p*x*y+q*(r+2*x*x))+k[0][2],k[1][1]*(y*A+2*q*x*y+p*(r+2*y*y))+k[1][2]]
}
function camera(near=false){
 const [c,w,h]=canvas(near?'wheel':'camera');if(!f)return;
 const im=near?patch:photo;
 if(!im){label(c,near?'本帧无鼻轮框':'本次扫描无同步画面',w/2,h/2,muted,14);return}
 const [left,top,rw,rh]=near?f.roi:[0,0,4096,3000];
 const s=Math.min(w/rw,h/rh),a=(w-rw*s)/2,b=(h-rh*s)/2;
 const pos=([x,y])=>[a+(x-left)*s,b+(y-top)*s];
 c.drawImage(im,a,b,rw*s,rh*s);c.save();c.beginPath();c.rect(a,b,rw*s,rh*s);c.clip();
 if($('project').checked&&!near){
  c.globalAlpha=.77;points(c,(...p)=>{let d=rgbProjection(...p);return d&&pos(d)},1.32);c.globalAlpha=1
 }
 if($('boxes').checked){
  for(const [box,hue,txt] of [[near?null:f.plane,cyan,f.type||'飞机'],[f.gear,yellow,null]]){
   if(!box)continue;let [x,y]=pos(box),[X,Y]=pos(box.slice(2));c.strokeStyle=hue;c.lineWidth=near?2.3:1.7;c.strokeRect(x,y,X-x,Y-y);
   if(txt)label(c,txt,x+5,Math.max(b+11,y-10),'#072635',13,hue,'left')
  }
  if(f.guide?.contact_s_m){let d=f.uv||rgbProjection(...f.guide.contact_s_m);if(d){
   c.fillStyle=yellow;c.beginPath();c.arc(...pos(d),near?4:2.4,0,2*Math.PI);c.fill()
  }}
 }
 c.restore()
}
function screenDraw(){
 const [c,w,h]=canvas('led');if(!f)return;
 const s=f.guide.screen, hue=s.color==='RED'?'#ff4141':'#ffe336';
 let k=Math.min(w/245,h/207),cx=w/2;
 function msg(a,y,size,color=hue){if(a){c.fillStyle=color;c.font='bold '+(size*k)+'px Arial,"Noto Sans CJK SC"';c.textAlign='center';c.fillText(a,cx,h*y,w*.94)}}
 if(s.symbol==='STOP'){
  msg('STOP',.41,55);msg(s.secondary&&s.secondary!=='STOP'?s.secondary:s.advisory,.72,22);return
 }
 if(s.symbol!=='AIRCRAFT'){
  msg(s.primary||s.title||'等待目标',.41,29);msg(s.secondary||s.advisory||'WAIT',.65,20);return
 }
 msg(s.title,.09,26);msg(s.distance_text,.235,26);
 const show=['AZIMUTH','GUIDE'].includes(s.template);
 const left=cx-w*.4,top=.3*h,area=.55*h;
 if(show){
  line(c,[cx-25*k,top+.04*area],[cx+25*k,top+.04*area],hue,6*k);
  line(c,[cx,top+.04*area],[cx,top+(.12+.31*s.bar_ratio)*area],hue,8*k)
 }
 const x=left+(s.x_norm??.5)*.8*w,y=top+(s.y_norm??.52)*area;
 c.save();c.translate(x,y);c.scale(k,k);c.fillStyle=hue;
 c.beginPath();for(const [a,b] of [[0,-21],[3,-17],[3,-6],[24,5],[24,8],[3,3],[2,15],[8,19],[8,21],[0,19],[-8,21],[-8,19],[-2,15],[-3,3],[-24,8],[-24,5],[-3,-6],[-3,-17]])c.lineTo(a,b);
 c.fill();c.restore();
 if(s.arrow==='LEFT'||s.arrow==='RIGHT'){
  const way=s.arrow==='LEFT'?-1:1,u=cx+way*w*.39;
  for(let v of [1,-1])line(c,[u-way*k*12,y+v*k*13],[u,y],hue,4*k)
 }
 msg(s.advisory||s.lateral_text||s.secondary,.92,22);
}
function metric(id,val,unit){
 const el=$(id);el.textContent=val;
 if(unit&&val!=='—'){const u=document.createElement('small');u.textContent=unit;el.append(u)}
}
function paint(){
 const g=f.guide,p=g.contact_s_m;
 text('frame','帧 '+(f.video||'—'));text('time',f.ms.toLocaleString('en-US')+' ms');
 text('pair',ok(f.skew)?'相机 − 激光 '+fmt(-f.skew,2)+' ms':'无同步图像');
 $('pair').classList.toggle('off',!ok(f.skew));
 text('ac',(f.type||'机型未确认')+(f.track?'   /   '+f.track:''));
 text('target','计划线 L'+group.goal.slice(1)+'   ·   '+(group.method==='manual_multiframe'?'辅助标定 · 未核准':'标定候选'));
 text('source',(f.video?'同步回放':'仅点云')+'\nSCAN '+f.scan+'   /   RGB '+(f.video||'—'));
 text('points',(cloud.length/4).toLocaleString('en-US')+' 个采样点');
 text('contact',f.meta?.gear_source==='PREVIEW_PROJECTED'?'投影框':p?'接地点':f.gear?'仅检测框':'未检出');
 text('distlabel','距目标线 L'+group.goal.slice(1));text('type',f.type||'未确认');
 metric('xy',p?fmt(p[0])+' / '+fmt(p[1]):'—','m');metric('dist',fmt(g.distance_raw_m),'m');
 const e=g.lateral_pilot;
 metric('lat',ok(e)?(e>0?'右 ':e<0?'左 ':'')+fmt(Math.abs(e)):'—','m');
 metric('heading',fmt(g.rel_heading_deg,1),'°');metric('speed',fmt(g.approach_speed_mps),'m/s');
 text('clock',fmt(f.ms/1000,1)+' / '+fmt(group.count/10,1)+' s');
 text('sim','模拟');
 text('data',JSON.stringify({说明:'离线未核准，模拟屏不代表实发或回读。计划未参与识别。S 系 +Y 朝机坪，横偏右正。',批次:group.batch,机位:group.stand,计划:group.plan,坐标:group.lines,标定摘要:group.digest,时序:f.meta,图像检测框:f.plane,鼻轮检测框:f.gear,原始机型:f.typemeta,模拟引导:g,状态统计:group.stats},null,2));
 redraw()
}
function redraw(){draw();camera();camera(true);screenDraw()}
function scaleBar(){
 const q=$('color').selectedIndex;text('scaleLabel',q?'反射率':'高度 Z · m');
 $('scaleTicks').innerHTML=(q?[0,64,128,192,255]:[0,3,6,9,12]).map(x=>'<span>'+x+'</span>').join('');
 draw();camera()
}
$('color').onchange=scaleBar;
$('boxes').onchange=$('project').onchange=()=>{camera();camera(true)};
$('details').onclick=()=>document.querySelector('dialog').showModal();
$('close').onclick=()=>document.querySelector('dialog').close();
new ResizeObserver(redraw).observe($('space'));document.addEventListener('fullscreenchange',()=>requestAnimationFrame(redraw));
function stop(){playing=false;clearTimeout(timer);$play.textContent='▶';$play.title='播放'}
function toggle(){
 if(playing){stop();return}
 playing=true;$play.textContent='Ⅱ';$play.title='暂停';seek(index>=group.count-1?0:index)
}
function decodeImage(b){
 if(!b)return Promise.resolve(null);
 const im=new Image();im.src='data:image/jpeg;base64,'+b;return im.decode().then(()=>im)
}
window.ipsPut=(key,rows)=>{
 if(!queue.has(key))return;
 resident.set(key,rows);while(resident.size>5)resident.delete(resident.keys().next().value);
 queue.get(key).resolve(rows);queue.delete(key)
};
function chunk(key){
 if(resident.has(key))return Promise.resolve(resident.get(key));
 if(queue.has(key))return queue.get(key).promise;
 const s=document.createElement('script'),entry={};
 entry.promise=new Promise((resolve,reject)=>{entry.resolve=resolve;entry.reject=reject});
 queue.set(key,entry);s.src='data/'+key+'.js';
 s.onload=s.onerror=()=>{s.remove();if(queue.has(key)){queue.delete(key);entry.reject(Error('未找到完整片段 '+key))}};
 document.body.appendChild(s);
 return entry.promise
}
function wipe(){
 f=null;cloud=[];photo=patch=null;redraw();
 for(const id of ['xy','dist','lat','speed','heading','type','frame','time','pair','clock','contact','ac','source','target','points','data'])text(id,'—')
}
async function seek(n){
 const start=performance.now(),req=++revision;clearTimeout(timer);n=bound(n,0,group.count-1);busy=true;
 let part=Math.floor(n/group.step),key=group.id+'/'+part;
 if(!resident.has(key)){wipe();$('loading').hidden=false;text('loading','读取 '+group.id+' 组画面…')}
 try{
  const r=(await chunk(key))[n%group.step];if(req!==revision)return;
  if(r.scan!==n+1||r.guide.lidar_scan_id!==r.scan)throw Error('时间关联异常');
  const [a,b]=await Promise.all([decodeImage(r.jpg),decodeImage(r.patch)]);if(req!==revision)return;
  f=r;photo=a;patch=b;cloud=decode(f.q);index=n;$seek.value=n;paint();$('loading').hidden=true;busy=false;
  if(part*group.step+group.step<group.count)chunk(group.id+'/'+(part+1)).catch(()=>{});
  if(playing){
   if(n===group.count-1)stop();
   else timer=setTimeout(()=>seek(n+1),Math.max(0,100/Number($('rate').value)-performance.now()+start))
  }
 }catch(e){
  if(req!==revision)return;
  stop();wipe();busy=false;$('loading').hidden=false;text('loading',e.message);console.error(e)
 }
}
function choose(){
 stop();wipe();group=window.catalog.find(g=>g.id===$('cases').value);
 text('stand',group.stand+' 机位');text('plan','计划 '+group.plan);
 $seek.max=group.count-1;reset();band();seek(group.start)
}
for(const g of window.catalog)$('cases').add(new Option('ZHEC   /   '+g.id+'   ·   '+g.stand,g.id));
$('cases').onchange=choose;
$('next').onclick=()=>{stop();seek(index+1)};$('back').onclick=()=>{stop();seek(index-1)};
$play.onclick=toggle;
$seek.oninput=()=>{stop();seek(+$seek.value)};
document.onkeydown=e=>{
 if(e.target.matches('select,input,button')||document.querySelector('dialog').open)return;
 if(e.key===' '){e.preventDefault();toggle()}
 if(e.key==='ArrowRight')$('next').click();if(e.key==='ArrowLeft')$('back').click()
};
window.getViewerState=()=>({id:group.id,index,busy,scan:f?.scan,video:f?.video,points:cloud.length/4,screen:f?.guide.screen.template,mode:f?.guide.screen.symbol});

const segmentColor={G:'#f4b229',S:'#ea6b65',A:'#259fcb',W:'#cbd7e0',C:'#9caebd'};
function band(){
 const m=group.modes||'';
 $('band').innerHTML=(m.match(/(.)\1*/g)||[]).map(t=>'<i style="background:'+segmentColor[t[0]]+';flex:'+t.length+'"></i>').join('');
 for(const [id,key] of [['guideto','G'],['stopto','S']]){
  const starts=Array.from(m,(v,i)=>v===key&&m[i-1]!==v?i:-1).filter(i=>i>=0);
  $(id).disabled=!starts.length;
  $(id).onclick=()=>{stop();seek(starts.find(i=>i>index)??starts[0])};
 }
}
$('summary').onclick=()=>{
 stop();const body=$('overviewBody');body.replaceChildren();
 const auto=window.catalog.filter(g=>['rgb_ot128_ground','rgb_ot128_crossbars','rgb_ot128_native_edges'].includes(g.method));
 const rest=window.catalog.filter(g=>!auto.includes(g));
 const main=auto.filter(g=>g.method==='rgb_ot128_ground').length;
 if($('breakdown'))text('breakdown','自动标定 '+auto.length+' 组（主测 '+main+' 组，自动复核 '+(auto.length-main)+' 组）。辅助标定 '+rest.length+' 组（助手目视标点），单列在表尾，不计入自动成功。');
 for(const it of [...auto,...rest]){
  const tr=document.createElement('tr');if(it.id===group.id)tr.className='current';
  if(it.method==='manual_multiframe')tr.classList.add('assisted');
  const link=document.createElement('button');link.textContent=it.id;
  link.onclick=()=>{$('overview').close();$('cases').value=it.id;choose()};
  tr.insertCell().append(link);
  const d=it.stats||{},method=it.method?.replace('rgb_ot128_','');
  for(const value of [it.stand,it.plan,({crossbars:'双侧横线',native_edges:'原图边缘',ground:'联合主测',manual_multiframe:'辅助标定'})[method]||method||'—',d.plane,d.gear,d.contact,d.screens?.GUIDE,d.screens?.STOP])tr.insertCell().textContent=value??0;
  body.append(tr)
 }
 $('overview').showModal()
};
$('return').onclick=()=>$('overview').close();scaleBar();choose();
