exec(open('06_Scripts/fleet100/base.py').read().split('exec(open(')[0])
exec(open('06_Scripts/fleet100/stand.py').read())
for k,face in {'701':86901,'702':86903,'703':86905,'708':86912,'709':86913,'932':64156,'933':63754,'938':62090,'952':65468,'956':59810,'937':62250,'951':65472,'953':65469,'710':86915}.items():
 M=stand_frame(face)
 print(k,'mark',M[:3,3].round(4), 'ground',ray(xyz(M,[0,0,.5]),xyz(M,[0,0,-2])), 'nose',((np.linalg.inv(M)@np.array(stands[k].matrix_world))[:3,3]).round(4) if k in stands else None)
 print(k,'behind',[(x,ray(xyz(M,[x,1,7]),xyz(M,[x,1,-2]))) for x in [-24,-27,-31,-34]])
