"""Controlled three-candidate routing check with existing held-out visual crops."""
import json
import sys
from collections import Counter
from pathlib import Path
from 算法.src.识别.激光轮廓判断 import Decision
from ultralytics import YOLO


def run(crops, dst):
    lib=Decision()
    # Synthetic geometry, not extracted from the images. No scoring of end-to-end accuracy.
    for i in range(3):
        audit=lib.candidates('controlled',i/5,dict(length_min=69.5,span=63.5,fuselage_width=6.4))
    names=audit['candidates']
    assert set(names)=={'B747-400','B777-300ER','A340-600'}
    root=Path('算法/ModelResult')
    bundle=json.loads((root/'avf-002.json').read_text())
    model=YOLO(str(root/bundle['files']['classify.pt']['path']))
    assert [model.names[i] for i in range(len(model.names))]==bundle['visual']
    result=[]
    for name in names:
        for image in sorted((crops/name).glob('*.jpg'))[:10]:
            p=model.predict(str(image),device=0,verbose=False,save=False,imgsz=224)[0].probs.data.cpu().numpy()
            def classify(group):
                assert list(group)==names
                return {n:float(p[bundle['visual'].index(n)]) for n in group}
            value=lib.resolve(audit,classify)
            assert value['label'] in names+['UNKNOWN']
            assert set(k for k,_ in value['top_k'])==set(names)
            result.append(dict(image=image.name,expected=name,output=value['label'],scores=value['top_k']))
    assert {r['expected'] for r in result}==set(names)
    print('Controlled crop routing',len(result),Counter(r['output'] for r in result))
    dst.write_text(json.dumps(result,indent=2))


if __name__=='__main__':run(*map(Path,sys.argv[1:]))
