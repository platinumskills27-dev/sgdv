from collections import Counter
s1=open('06_Scripts/fleet50/base.py').read()
exec(s1[:s1.index('for dy in rng.uniform')])
results=Counter()
for dy in rng.uniform(-4,4,120):
 terminal,d=ray(xyz(W,[-16,dy,6]),xyz(W,[-95,dy,6]))
 D=d+15.5
 mount=xyz(W,[-D,dy,6])
 hits=tuple(ray(mount,xyz(W,[-13,0,h])) for h in [1.5,4.8,6.])
 results[(terminal,round(D,0),tuple(o for o,r in hits))]+=1
 if sum(results.values())<6:print(dy,terminal,D,hits)
print(locked,results)
