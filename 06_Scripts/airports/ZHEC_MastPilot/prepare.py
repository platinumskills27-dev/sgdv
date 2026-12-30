"""Create an isolated rerun of ZHEC 346/0001. Inherit the locked poses and all acceptance checks."""
from pathlib import Path
import hashlib, json
dest=Path(__file__).resolve().parent
src=dest.with_name('ZHEC1200')
for name in 'donors.py base.py background.py export.py clearance.py render_gpu.py scan.py validate.py inspect_rays.py precision.py certify.py go.sh pipeline.sh run.sh start.sh video.sh worker.sh delivery.py audit_data.py network.py share.py'.split():
 text=(src/name).read_text().replace('ZHEC1200_20261225','ZHEC_MastPilot_20261228')
 if name!='donors.py':text=text.replace('06_Scripts/airports/ZHEC1200/','06_Scripts/airports/ZHEC_MastPilot/').replace('=06_Scripts/airports/ZHEC1200\n','=06_Scripts/airports/ZHEC_MastPilot\n')
 (dest/name).write_text(text)
for n,key in [('planned','0001'),('mounts','346')]:
 d=json.loads((src/(n+'.json')).read_bytes())
 (dest/(n+'.json')).write_text(json.dumps({key:d[key]},ensure_ascii=False))
