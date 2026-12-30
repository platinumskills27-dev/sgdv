from pathlib import Path
src=Path('06_Scripts/airports/ZHEC_Shift6/detail.py').read_text()
src=src.replace('move(0)','move(899)').replace('[.61,2.76,.67]','[-4.8,-23,5.0]').replace('[-.57,0,-.406]','[7.4,0,-1.25]').replace('cam.data.lens=63','cam.data.lens=45').replace('s.render.resolution_y=960','s.render.resolution_y=788').replace('s.cycles.samples=10','s.cycles.samples=8').replace('support.png','stand.png')
exec(src)
