"""Extract just the static stand markings for one accepted ZHEC case."""
import csv
import io
import json
import math
import re


def aircraft_types(labels):
    """Expand painted variant shorthand, while preserving family names as written."""
    models = []
    for token in labels.split():
        series = re.fullmatch(r'([A-Z]+[0-9]+)-(\d+(?:/\d+)+)', token)
        if series:
            models.extend(f'{series[1]}-{v}' for v in series[2].split('/'))
        else:
            models.append(token)
    if not models:
        raise ValueError('Missing aircraft labels')
    return models


def encode_config(truth, verified, csv_bytes):
    stand, lines = truth['stand'], truth['stop_lines']
    if (stand, truth['model']) != (verified['stand'], verified['model']):
        raise ValueError('Stand or aircraft differs from verified case')
    ids = [l['id'] for l in lines]
    if len(set(ids)) != len(ids) or any(type(i) is not int or i < 1 for i in ids):
        raise ValueError('Invalid stop line ID')
    if any(type(l['target']) is not bool for l in lines):
        raise ValueError('Target flags must be boolean')
    if [l['id'] for l in lines if l['target']] != [verified['bar']]:
        raise ValueError('Expected exactly one verified target')
    rows = list(csv.reader(io.StringIO(csv_bytes.decode('utf-8-sig'))))
    if len(rows) != len(lines)+2:
        raise ValueError('Inconsistent line count')
    def check(row, ends, number, flag='', labels=''):
        if (row[:4] != [str(stand), str(number), str(flag), labels]
                or len(ends) != 2 or any(len(p) != 3 for p in ends)
                or ends[0] == ends[1] or not all(math.isfinite(x) for p in ends for x in p)
                or [float(x) for x in row[4:]] != ends[0]+ends[1]):
            raise ValueError(f'Invalid or inconsistent geometry/labels for {stand} line {number}')
    check(rows[1], truth['centerline'], '中心线')
    out = dict(stand=stand, coordinate_frame='lidar', unit='m',
               centerline=truth['centerline'], stop_line_count=len(lines), stop_lines=[])
    for row, line in zip(rows[2:], lines):
        check(row, line['ends'], line['id'], line['target'], line['labels'])
        out['stop_lines'].append(dict(id=line['id'], labels=line['labels'],
                                      aircraft_types=aircraft_types(line['labels']),
                                      target=line['target'], ends=line['ends']))
    return (json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode()
