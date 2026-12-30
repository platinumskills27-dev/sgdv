"""Coverage diagnostic over every 3-way mask. Reuses crops and never tunes the policy."""
from itertools import combinations
from collections import Counter
from pathlib import Path
import json,sys
from ultralytics import YOLO
from 算法.src.识别.激光轮廓判断 import Decision


def run(crops, dst):
    root=Path('算法/ModelResult')
    bundle=json.loads((root/'avf-002.json').read_text())
    model=YOLO(str(root/bundle['files']['classify.pt']['path']))
    labels=[model.names[i] for i in range(len(model.names))]
    assert labels==bundle['visual']
    d=Decision()
    masks=list(combinations(labels,3))
    result={key:Counter() for key in ('target_in_mask','target_outside_mask')}
    per_image=[]
    for image in sorted(crops.glob('*/*.jpg')):
        target=image.parent.name
        assert target in labels
        p=model.predict(str(image),device=0,verbose=False,save=False,imgsz=224)[0].probs.data.cpu().tolist()
        scores=dict(zip(labels,p,strict=True))
        per_image.append(dict(image=image.name,expected=target,scores=scores))
        for triple in masks:
            audit=dict(candidates=list(triple),reason='MATCH')
            item=d.resolve(audit,lambda allowed:{k:scores[k] for k in allowed})
            if item['level']=='MODEL':
                assert {d.lib.family(n) for n in triple}=={item['label']}
            else:
                assert item['label'] in (*triple,'UNKNOWN')
            table=result['target_in_mask' if target in triple else 'target_outside_mask']
            table['total']+=1
            table['family_only' if item['level']=='MODEL' else
                  'abstained' if item['level']=='UNKNOWN' else
                  'correct' if item['label']==target else 'incorrect']+=1
    result.update(images=len(per_image),masks=len(masks))
    print(result)
    (dst/'triples.json').write_text(json.dumps(result,indent=2))
    (dst/'visual_scores.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in per_image))

if __name__=='__main__':run(*map(Path,sys.argv[1:]))
