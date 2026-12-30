"""Track-local, causal candidate generation and constrained classification."""
from collections import deque
from pathlib import Path
import hashlib
import json
import numpy as np
from 算法.PlaneLib import PlaneLib, FEATURES

RAW = Path(__file__).with_name('policy.json').read_bytes()
POLICY = json.loads(RAW)
POLICY_SHA = hashlib.sha256(RAW).hexdigest()


def stable_measurement(frames):
    obs = {}
    if len(frames)<POLICY['stable_cycles']:
        return obs
    for key in (*FEATURES,'length_min','span_min','profile'):
        if not all(key in f for f in frames):
            continue
        values = np.array([f[key] for f in frames],dtype=float)
        if values.shape != ((len(frames),3) if key=='profile' else (len(frames),)):
            continue
        if not np.isfinite(values).all() or np.any(values<=0):
            continue
        limit = POLICY['error_budget_m'].get(key.removesuffix('_min'),POLICY['drawing_error_m'])
        if np.all(np.ptp(values,axis=0)<=limit):
            obs[key] = np.median(values,axis=0).tolist()
    return obs


def compare(lib, obs):
    """Interval tests use reliable dimensions only. Profile estimates affect ranking only."""
    usable = set(FEATURES).intersection(obs)
    extent = {key for key in ('span','length') if key in obs or key+'_min' in obs}
    if not extent or (len(extent)<2 and not {'nose_to_nlg','profile','fuselage_width'}.intersection(obs)):
        return [],'INSUFFICIENT_GEOMETRY'
    results = []
    limits = POLICY['error_budget_m']
    for name,row in lib.records.items():
        ref = row['reference_m']
        if any(obs.get(k+'_min',0)>ref[k][1]+limits[k] for k in extent):
            continue
        residual = {}
        rejected = False
        for key in sorted(usable):
            lo,hi = ref[key]
            delta = max(lo-obs[key],obs[key]-hi,0.)
            residual[key] = delta/limits[key]
            # Axle and proxy features are soft. Mesh wheel placement varies by asset.
            soft = key=='nose_to_nlg' or (key=='fuselage_width' and row['width_source']=='family_proxy')
            if not soft and delta>limits[key]:
                rejected = True
        if rejected:
            continue
        if 'profile' in obs:
            model = lib.profiles[row['profile']]['width_at_1_2_4_m']
            distance = np.mean(abs(np.subtract(model,obs['profile'])))
            residual['profile'] = float(distance/POLICY['drawing_error_m'])
        results.append((name,residual))
    results.sort(key=lambda p:sum(p[1].values())/max(1,len(p[1])))
    if not results:
        return [],'OUT_OF_LIBRARY'
    # Bounds alone cannot certify the largest known member of an open population.
    if len({lib.family(n) for n,_ in results})==1:
        if not usable.intersection(('length','span')):
            return [],'INSUFFICIENT_GEOMETRY'
        if not any(len([k for k,v in r.items() if v<=1])>=2 for _,r in results):
            return [],'UNSUPPORTED_UNIQUE'
    return results,'MATCH'


class Decision:
    def __init__(self, lib=None):
        self.lib = lib or PlaneLib()
        self.frames = deque(maxlen=POLICY['stable_cycles'])
        self.reset()

    def reset(self):
        self.frames.clear()
        self.last = self.track = None

    def candidates(self, track, t, observation):
        if (track is None or self.track!=track or self.last is None or
                not 0<t-self.last<=POLICY['max_gap_s'] or not observation):
            self.reset()
        if track is not None and observation:
            self.frames.append(observation)
            self.track,self.last = track,t
        obs = stable_measurement(self.frames)
        matches,reason = compare(self.lib,obs)
        return dict(library=self.lib.version,policy=POLICY['version'],features_m=obs,
                    candidates=[k for k,_ in matches],distances=dict(matches),reason=reason)

    def template_choice(self, audit):
        """A non-learned second classifier when a visual class or image is missing."""
        features = audit['features_m']
        if not {'span','nose_to_nlg','profile'}.issubset(features):
            return None, None
        # Compare only the surviving candidates. No softmax over a truncated vocabulary.
        keys = ['span','nose_to_nlg','profile']
        scores = {}
        for n in audit['candidates']:
            residual = audit['distances'][n]
            scores[n] = float(np.sqrt(np.mean([residual[k]**2 for k in keys])))
        audit['template_rms'] = scores
        best = min(scores.values())
        if best > POLICY['template_max_rms']:
            return None, None
        tied = [n for n,v in scores.items() if v-best<POLICY['template_min_margin']]
        families = {self.lib.family(n) for n in tied}
        if len(families)!=1:
            return None, None
        return (tied[0] if len(tied)==1 else None), next(iter(families))

    def resolve(self, audit, classify=None):
        """classify receives exactly the allowed labels and returns their original scores."""
        names = audit['candidates']
        families = {self.lib.family(n) for n in names}
        family = next(iter(families)) if len(families)==1 else None
        subtype = None
        source = audit['reason']
        ranked = []
        if len(names)==1:
            subtype,source = names[0],'LIDAR_UNIQUE'
        elif names:
            source = 'NO_CLASSIFIER' if classify is None else 'VISUAL_UNAVAILABLE'
            scores = classify(tuple(names)) if classify else None
            if scores is not None:
                if not all(n in scores for n in names):
                    source = 'CLASS_COVERAGE_INCOMPLETE'
                else:
                    ranked = sorted(((n,float(scores[n])) for n in names),key=lambda a:-a[1])
                    probs = [p for _,p in ranked]
                    if not all(0<=p<=1 for p in probs) or sum(probs)>1.0001:
                        ranked,source = [],'INVALID_SCORES'
                    elif (probs[0]>=POLICY['visual_min_score'] and
                          probs[0]-probs[1]>=POLICY['visual_margin']):
                        subtype,source = ranked[0][0],'CANDIDATE_CLASSIFIER'
                        family = self.lib.family(subtype)
                    else:
                        source = 'VISUAL_AMBIGUOUS'
            if source in ('CLASS_COVERAGE_INCOMPLETE','NO_CLASSIFIER','VISUAL_UNAVAILABLE'):
                winner, group = self.template_choice(audit)
                if group and (winner or not family):
                    audit['visual_status'] = source
                    subtype, family, source = winner, group, 'CANDIDATE_TEMPLATE'
        level = 'SUBTYPE' if subtype else 'MODEL' if family else 'UNKNOWN'
        return dict(label=subtype or family or 'UNKNOWN',level=level,subtype=subtype,
                    family=family,state='CONFIRMED' if family else 'UNKNOWN',confidence=None,
                    top_k=[list(e) for e in ranked[:3]],uncalibrated_score=ranked[0][1] if ranked else None,
                    evidence_age_ms=0,source=source,geometry=audit)
