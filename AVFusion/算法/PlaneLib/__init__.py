"""Manufacturer references only. Never open evaluation labels from the recognizer."""
from pathlib import Path
import hashlib
import json
import math

ROOT = Path(__file__).resolve().parent
FEATURES = ('length', 'span', 'nose_to_nlg', 'fuselage_width')


class PlaneLib:
    def __init__(self, path=ROOT/'catalog.json'):
        raw = Path(path).read_bytes()
        d = json.loads(raw)
        self.version = d['version']
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self.profiles = d['profiles']
        self.records = {}
        self.names = {}
        if d['units'] != 'm' or not d['aircraft']:
            raise ValueError('Invalid catalogue')
        for key, source in d['sources'].items():
            if not source['url'].startswith(('https://www.boeing.com/', 'https://mediaassets.airbus.com/')):
                raise ValueError(key)
            if len(bytes.fromhex(source['sha256'])) != 32:
                raise ValueError(key)
        for item in self.profiles.values():
            v = item['width_at_1_2_4_m']
            if item['document'] not in d['sources'] or len(v)!=3 or not 0<v[0]<=v[1]<=v[2]<=item['width_reference_m']:
                raise ValueError(item)
        for row in d['aircraft']:
            name = row['subtype']
            if row['document'] not in d['sources'] or not row['pages'] or min(row['pages'])<1:
                raise ValueError(name)
            if row['profile'] not in self.profiles or not row['family']:
                raise ValueError(name)
            for f in FEATURES:
                lo, hi = row['reference_m'][f]
                if not 0 < lo <= hi or not math.isfinite(hi):
                    raise ValueError((name,f))
            for alias in [name,*row['aliases']]:
                if alias in self.names:
                    raise ValueError('Duplicate catalogue key '+alias)
                self.names[alias] = name
            self.records[name] = row

    def family(self, subtype):
        return self.records[self.names[subtype]]['family']
