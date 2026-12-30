from pathlib import Path
import json,csv,zipfile,hashlib
root=Path('08_Exports/Fleet30')
fields='序号 机型 来源对象 靠泊机位 站楼 目标停位线 机位线匹配 安装偏移_m 进位最大横向偏移_m 有效点数 抽查射线 透明度复查 PCAP字节数'.split()
rows=[];lines=[]
for n in range(1,31):
 i=f'{n:02d}';q=Path('07_QA/Fleet30')/i;o=root/i
 z=json.loads((o/'gt.json').read_text())
 assert z==json.loads((q/'params.json').read_text())
 assert (q/'layer.ok').exists()
 assert not json.loads((q/'precision.json').read_text())
 p=o/'OT128.pcap'
 assert p.stat().st_size==712800024
 points=int((q/'decode.log').read_text().strip().split()[-1])
 count=len(list(csv.DictReader(open(q/'rays.csv'))))
 repeat=len(json.loads((q/'secondary.json').read_text()))
 g=z['stand'];model=z['model']
 target,=[l['id'] for l in z['stop_lines'] if l['target']]
 note={'B777-300ER':'基础型号','B777-200ER':'基础型号','A340-600':'借用 A340 系列线位'}.get(model,'型号匹配')
 rows.append([i,model,z['source'],g,z['terminal'],target,note,round(z['lidar_to_stand'][1][3],5),round(max(abs(f['lateral_m']) for f in z['frames'] if f['stand_pose'][0]<=95),5),points,count,repeat,p.stat().st_size])
 lines.append([i,model,g,'中心线','','',*sum(z['centerline'],[])])
 for l in z['stop_lines']:lines.append([i,model,g,l['id'],l['target'],l['labels'],*sum(l['ends'],[])])
 # Only release intermediate packet fragments if they byte-match the final archive.
 parts=[q/f'segment{k:03d}' for k in range(0,900,150)]
 if all(x.exists() for x in parts):
  with p.open('rb') as f:
   f.seek(24)
   for part in parts:
    assert part.stat().st_size==118800000
    with part.open('rb') as tmp:
     while b:=tmp.read(1048576):assert b==f.read(len(b))
   assert f.read(1)==b''
  for part in parts:part.unlink()
assert len(set(r[2] for r in rows))==30
for name,header,items in [('fleet.csv',fields,rows),('lines_all.csv','序号 机型 机位 线号 目标 标注机型 X1_m Y1_m Z1_m X2_m Y2_m Z2_m'.split(),lines)]:
 with (root/name).open('w',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(header);w.writerows(items)
with zipfile.ZipFile(root/'GroundTruth.zip','w',zipfile.ZIP_DEFLATED) as z:
 for name in ['fleet.csv','lines_all.csv']+[f'{n:02d}/gt.json' for n in range(1,31)]+['01/angles.csv','01/fire.csv']:z.write(root/name,name)
print(len(set(r[3] for r in rows)),sum(r[10] for r in rows),sum(r[11] for r in rows),max(abs(r[7]) for r in rows))
