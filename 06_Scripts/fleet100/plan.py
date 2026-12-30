from nas import *
from collections import Counter
guardmq()
s=Share()
old=json.loads(get(s,'Reg/Fleet50_20261223/QA/locked.json'))
lib=json.loads(get(s,'Reg/StandLibrary/stand_library.json'))
layout={k:lib['layouts'][v['layout_id']] for k,v in lib['stands'].items()}
def make(n,m,stand,src,side,kind):
 key=f'{n:02}'
 return dict(model=m,stand=stand,source_gate=src,side=side,seed=261224000+n,role=kind,layout=layout[stand])
pax={i:make(int(i),a['model'],a['stand'],a['source_gate'],a['side'],'passenger') for i,a in list(old.items())[:30]}
if __name__=='__main__':
 print(Counter(z['model'] for z in pax.values()))
 print({k:len(layout['G'+k]['stop_lines']) for k in ['701','702','706','707','710','931','934','937','939','951','953','955','957']})
 for k in ['Reg','GT','Cal']:assert s.stat(Path(k)/B) is None
 for k in ['Reg','GT','Cal']:s.mkdirs(Path(k)/B)
 send(s,Q/'passenger-plan.json',pax,False)
 send(s,Q/'scene.sha256',get(s,'Reg/Fleet50_20261223/QA/scene.sha256'),False)
 send(s,Q/'stand-input.sha256',s.sha('Reg/StandLibrary/stand_library.json')+'  Reg/StandLibrary/stand_library.json\n',False)
 sp.run(['wellocean',f'mkdir -m700 {"/dev/shm/"+B} && cd /dev/shm/{B} && cat >locked.json && sha256sum locked.json >lock.sha256'],input=get(s,Q/'passenger-plan.json'),check=True)
 s.close()
