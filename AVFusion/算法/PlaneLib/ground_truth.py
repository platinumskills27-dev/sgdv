"""Offline asset measurements for QA, not an alternative manufacturer catalogue."""
import json
import sys
from pathlib import Path
from . import PlaneLib

def build(source, target):
    data = json.loads(Path(source).read_text())
    lib = PlaneLib()
    result = {}
    for asset, item in sorted(data.items()):
        name = asset.split('_')[1]
        if name not in lib.records:
            raise ValueError(asset)
        x,y,z = item['body']['size']
        valid = not item['geometry_review']
        values = dict(length=x, span=y, overall_height=z, nose_to_nlg=(
            item['axle'][0]-item['nose'][0] if valid else None))
        group = result.setdefault(name, dict(assets=[],mesh_sha256=item['geometry_id'],measured_m=values))
        if group['mesh_sha256'] != item['geometry_id'] or group['measured_m'] != values:
            raise ValueError('Split geometry revisions for '+name)
        group['assets'].append(asset)
    Path(target).write_text(json.dumps(dict(kind='SIMULATED_MESH_ONLY',units='m',aircraft=result),indent=2)+'\n')

if __name__=='__main__':
    build(*sys.argv[1:])
