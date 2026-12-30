from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
t=tree(s.objects['Backdrop terrain'])
save('visual.json',{k:surface(v['xyz'][:2],{'visual':t})[0] for k,v in load('plan.json').items() if v['check']})
