import os
from pathlib import Path
pairs='336 403 331 408 809:335 518 563:507 951:521 953:529 605:531 524:515 351:528 808:513 521 707:308 531 957:521 515 939:331 528 710:336 335 210:335 512 565:531 507 706:515 401 955:528 529'.split()
number=int(os.environ['JOB']);spec=pairs[number-1].split(':')
src=spec[0];gate=os.getenv('GATE',spec[-1])
qa=Path('07_QA/Fleet30')/f'{number:02d}'
qa.mkdir(exist_ok=True,parents=True)
if (qa/'case').exists():
 gate,attempt=(qa/'case').read_text().split();attempt=int(attempt)
else:attempt=int(os.getenv('ATTEMPT',0))
out=Path('08_Exports/Fleet30')/f'{number:02d}'
out.mkdir(exist_ok=True,parents=True)
