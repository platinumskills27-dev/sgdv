import json,zipfile,csv
from pathlib import Path
root=Path('08_Exports/Fleet30')
data={}
with zipfile.ZipFile(root/'GroundTruth.zip') as archive:
 for r in list(csv.reader(open(root/'fleet.csv',encoding='utf-8-sig')))[1:]:
  key=r[0];m=json.loads(archive.read(key+'/gt.json'))
  def pts(p):return [round(x,4) for x in p]
  data[key]=dict(label=f'{key}　{m["model"]}　{m["stand"]}',gate=m['stand'],match=r[6],dy=r[7],pos=[pts(f['nosewheel_m']+[f['heading_deg'],f['lateral_m'],f['stand_pose'][0]]) for f in m['frames']],lines=[['中心线','',False,*map(pts,m['centerline'])]]+[[l['id'],l['labels'],l['target'],*map(pts,l['ends'])] for l in m['stop_lines']])
html="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VDGS | 首都机场靠泊记录</title>
<style>
*{box-sizing:border-box}body{background:#0c151c;color:#e2edf2;font:15px system-ui,sans-serif;margin:0 auto;padding:2vw 3vw;max-width:1800px}header,nav,footer{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
h1{font-size:22px;margin:0 auto 0 0}h2{font-size:15px;color:#9dbac9;font-weight:500;margin:20px 0 8px}
select,button{background:#193241;border:1px solid #365465;border-radius:6px;padding:8px 14px;font:inherit;color:inherit;cursor:pointer}button:hover{border-color:#54c7bc}a{color:#6ed4bf}main{display:grid;grid-template-columns:1fr 1fr;gap:14px}video{width:100%;aspect-ratio:16/9;background:#03080e;display:block}nav{margin:16px 0}input{accent-color:#63e3c5;flex:1;min-width:100px}output,td,b{font-variant-numeric:tabular-nums}
#values{display:flex;gap:15px;justify-content:space-between;flex-wrap:wrap;background:#142631;padding:14px;border-radius:6px}
b{display:block;font-size:18px;font-weight:550;margin-top:4px;color:#fff}span,footer{font-size:13px;color:#a2bdcc}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px}th,td{padding:8px;border-bottom:1px solid #274250}th{font-weight:500;color:#a3bcca}.selected{background:#153833;color:#84e9d4}footer{margin-top:24px;line-height:1.7}
@media(max-width:850px){main{grid-template-columns:1fr}table{font-size:12px}td{padding:4px}nav{gap:6px}button{padding:6px}}
</style>
<header><h1>VDGS　北京首都机场 · 靠泊回放</h1><select id="cases" aria-label="选择飞机"></select><a href="fleet.csv">机队清单</a><a href="GroundTruth.zip">全部真值</a></header>
<main><div><h2>RGB　广角相机</h2><video id="cam" muted playsinline></video></div><div><h2>OT128　纯点云 · 距离着色</h2><video id="laser" muted playsinline></video></div></main>
<nav><button id="toggle">播放</button><button id="prev">上一帧</button><button id="next">下一帧</button><input type="range" min="0" max="899" value="0" id="slider" aria-label="帧"><output id="clock"></output></nav>
<div id="values"></div>
<h2 id="lineTitle"></h2><table><thead><tr><th>线号</th><th>起点 XYZ（米）</th><th>终点 XYZ（米）</th><th>标注机型</th></tr></thead><tbody id="marks"></tbody></table>
<footer><a id="truth">逐帧 JSON</a><a id="lines">本机位 CSV</a>标线由场景贴图估算。鼻轮为接地点。航向角从雷达 +X 向 +Y 逆时针计算。未使用设备专属标定。</footer>
<script>
const records=__DATA__
const [pick,cam,laser,btn,prev,next,slider,clock,values,title,marks,gt,lines]=['cases','cam','laser','toggle','prev','next','slider','clock','values','lineTitle','marks','truth','lines'].map(s=>document.getElementById(s))
for(const id of Object.keys(records).sort())pick.add(new Option(records[id].label,id))
pick.value='01'
let row,index=-1
function stop(){cam.pause();laser.pause();btn.textContent='播放'}
function show(i){
 if(i===index)return
 index=i;slider.value=i
 const [x,y,z,h,dy,dx]=row.pos[i]
 clock.textContent='帧 '+i+'　'+(i/10).toFixed(1)+' / 90 s'
 values.innerHTML=[['鼻轮 XYZ · 雷达系',[x,y,z].map(n=>n.toFixed(3)).join(', ')+' m'],['飞机航向角',h.toFixed(2)+'°'],['纵向距离 · 机位系',dx.toFixed(3)+' m'],['相对中心线横向位置',dy.toFixed(3)+' m'],['安装横向偏移',row.dy+' m']].map(([a,b])=>'<span>'+a+'<b>'+b+'</b></span>').join('')
}
function seek(i){stop();i=Math.min(899,Math.max(0,i));laser.currentTime=cam.currentTime=(i+.05)/10;show(i)}
pick.onchange=()=>{
 stop();const base=pick.value+'/';row=records[pick.value];index=-1
 cam.poster=base+'rgb0.jpg';laser.poster=base+'lidar0.png';cam.src=base+'rgb.mp4';laser.src=base+'lidar.mp4';gt.href=base+'gt.json';lines.href=base+'lines.csv'
 title.textContent=row.gate+'　机位标线 · 雷达坐标系　'+row.match
 marks.innerHTML=row.lines.map(([n,s,t,p,q])=>'<tr class="'+(t?'selected':'')+'"><td>'+n+(t?' · 目标':'')+'</td><td>'+p.join(', ')+'</td><td>'+q.join(', ')+'</td><td>'+s+'</td></tr>').join('')
 show(0)
}
btn.onclick=()=>{if(!cam.paused){stop();return}if(cam.ended)seek(0);laser.currentTime=cam.currentTime;Promise.all([cam.play(),laser.play()]).then(()=>btn.textContent='暂停').catch(()=>{stop();clock.textContent='请检查本地视频文件'})}
slider.oninput=()=>seek(+slider.value);prev.onclick=()=>seek(index-1);next.onclick=()=>seek(index+1);cam.onended=()=>{stop();show(899)}
function tick(){if(!cam.paused){if(Math.abs(laser.currentTime-cam.currentTime)>.085)laser.currentTime=cam.currentTime;show(Math.min(899,Math.floor(cam.currentTime*10+.00001)))} requestAnimationFrame(tick)}
pick.onchange();tick()
</script></html>"""
(root/'index.html').write_text(html.replace('__DATA__',json.dumps(data,ensure_ascii=False,separators=(',',':'))))
