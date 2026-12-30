"""Audit classifier coverage without intersecting candidates with the trained classes."""
from collections import Counter
from pathlib import Path
import json
from 算法.src.识别.激光轮廓判断 import Decision


def coverage(dst):
    with (dst/'visual_scores.jsonl').open() as images:
        labels = set(json.loads(next(images))['scores'])
    decision = Decision()
    eligible = complete = 0
    triples = Counter()
    with (dst/'validation.jsonl').open() as scans:
        for line in scans:
            row = json.loads(line)
            if row['flag'] == 'warming':
                continue
            audit = row['audit']
            names = tuple(sorted(audit['candidates']))
            if len(names) < 2:
                continue
            eligible += 1
            if labels.issuperset(names):
                complete += 1
            elif len(names) == 3:
                result = decision.resolve(audit, lambda _: {})
                triples[names, result['label'], result['level'], result['source']] += 1
    return dict(visual_classes=len(labels), multiple=eligible, fully_covered=complete,
                incomplete_triples=[dict(candidates=names, label=label, level=level,
                                         source=source, cycles=count)
                                    for (names, label, level, source), count in sorted(triples.items())])


if __name__ == '__main__':
    dst = Path('测试验证/结果/P11-001')
    (dst/'coverage.json').write_text(json.dumps(coverage(dst), indent=2)+'\n')
