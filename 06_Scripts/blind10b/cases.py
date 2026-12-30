import os
from pathlib import Path
number=int(os.environ['JOB'])
case=f'{number:02d}'
locked=json.load(open('07_QA/Blind10B/locked.json'))[case]
src=locked['source_gate'];gate=locked['stand'][1:];seed=locked['seed']
qa=Path('07_QA/Blind10B')/case
qa.mkdir(exist_ok=True,parents=True)
out=qa.parent/'work'/case
out.mkdir(exist_ok=True,parents=True)
attempt=0
