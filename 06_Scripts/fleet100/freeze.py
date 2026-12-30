from plan import *
assert json.loads(get(s,Q/'passenger-plan.json'))==pax
groups=dict(pax)
# Each ten freighters include four A350F, three MD-11F and three B757-200F.
for i in range(70):
 slot=i%10
 j=i//10
 if slot in [0,3,6,9]:
  k=j*4+[0,3,6,9].index(slot)
  stand=['701','702','703','708','709','952','956'][k%7]
  model,src,bar='A350F',stand if stand in ['701','702'] else ['701','702','254'][k%3],1
 elif slot in [1,4,7]:
  k=j*3+[1,4,7].index(slot)
  stand=['932','938','709','933','708','952','703'][k%7]
  model,src,bar='MD-11F',['811','508','358'][k%3],3
 else:
  k=j*3+[2,5,8].index(slot)
  stand=['956','933','932','708','938','703','709'][k%7]
  model,src,bar='B757-200F',['813','451','230'][k%3],5
 n=i+31
 row=make(n,model,'G'+stand,src,1 if k%2==0 else -1,'cargo')
 z=lib['stands'][row['stand']]
 assert z['evidence']=='paired'
 row.update(face=z['face'],target_bar=bar,support='mast',apron=int(stand[0]))
 groups[f'{n:02}']=row
assert len(groups)==100
print(Counter(z['model'] for z in groups.values()))
send(s,Q/'locked.json',groups,False)
send(s,Q/'lock.sha256',s.sha(Q/'locked.json')+'  locked.json\n',False)
sp.run(['wellocean',f'cd /dev/shm/{B} && cat >plan.tmp && mv plan.tmp locked.json && sha256sum locked.json >lock.sha256'],input=get(s,Q/'locked.json'),check=True)
s.close()
