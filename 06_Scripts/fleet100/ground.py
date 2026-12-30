exec(open('06_Scripts/fleet100/base.py').read().split("exec(open(")[0])
for k in ['701','702','706','707','710','931','934','937','939','951','953','955','957']:
 o=stands[k]
 W=np.array(o.matrix_world)@tr(-bars[o['bar']-1]+bars[0],0,0,0)
 print(k,[(x,ray(xyz(W,[x,0,6]),xyz(W,[x,0,-2]))[0]) for x in [-45,-40,-35,-32,-30,-26,-22,85,100,115,130,145,160,175]])
 print(k,'side',[(y,ray(xyz(W,[140,y,6]),xyz(W,[140,y,-1]))[0]) for y in [-60,-30,30,60]])
