"""Freeze MQ inventory, verify batch-specific split and close test exclusions across batches."""
from collections import Counter,defaultdict
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,json,csv,random,hashlib,os,re
W=Path(os.environ['WORK'])
root=Path(os.environ['ROOT'])
base=root/'测试验证/用例'
out=base/'joint-261230-v2'
mq=Path.home()/'MQ/VDGS'
def require(b,msg):
    if not b:raise ValueError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def freeze():
    sys.path.insert(0,str(base/'MQ盘点'))
    import inventory as inv
    snap=inv.run()
    rows=snap['rows']
    require(all(k.startswith('ZHEC/'+inv.L+'/') and int(k.split('/')[-1])>snap['start']['accepted'] for k in snap['extras']),snap['extras'])
    previous={r['key']:r for a in ('ZBAA','ZHEC') for r in map(json.loads,(base/(a+'.jsonl')).read_text().splitlines())}
    splitfile=base/'split-1b4b9ecd8487.json'
    require(sha(splitfile.read_bytes()).startswith('1b4b9ecd8487'),'old split')
    tests=mq/'TEST数据'
    split=inv.js(tests/'split.json')
    test=set(split['test_ids'])
    declared=set(split['train_ids'])
    require((split['airport'],split['source_batch'])==('ZHEC',inv.L),'domain')
    require(test==set((tests/'test.txt').read_text().splitlines()) and not test&declared and split['train_ids']==(tests/'train.txt').read_text().splitlines(),'split')
    lateral={x['id']:x for x in rows if x['batch']==inv.L}
    require(test|declared<=set(lateral) and len(lateral)==snap['start']['accepted'],'missing accepted')
    black=set(split['exclude_from_training_pcap_sha256'])
    require(black=={lateral[i]['pcap_sum'] for i in test} and len(black)==len(test)>0,'blacklist')
    reasons=defaultdict(list)
    for x in rows:
        k=x['key']
        require(not x['issues'] and (x['original']=='blind' or x['stand'] and x['model']),(k,x['issues']))
        if x['original'] in ('blind','test'):reasons[k].append(x['original'])
        if x['batch']==inv.T:reasons[k].append('TEST10')
        if x['batch']==inv.L and x['id'] in test:reasons[k].append('MQ-test')
        if x['test_overlap']:reasons[k].append('TEST10-copy')
        if x['stand346']:reasons[k].append('ZHEC346')
        if x['pcap_sum'] in black and not reasons[k]:reasons[k].append('MQ-copy')
        if not reasons[k]:
            require(x['batch']==inv.L or x['original'] in ('train','validation','acceptance_candidate'),k)
    fields=['pcap_sum','rgb_sum','seed']
    while True:
        banned={(f,x[f]) for x in rows if reasons[x['key']] for f in fields if x[f]}
        add=[x for x in rows if not reasons[x['key']] and any((f,x[f]) in banned for f in fields)]
        if not add:break
        for x in add:reasons[x['key']].append('shared-source')
    allow=[x for x in rows if not reasons[x['key']]]
    for f in fields:require(len({x[f] for x in allow if x[f]})==len(allow),f)
    def one(x):
        k=x['key']
        a,b,i=k.split('/')
        reg=mq/a/'Reg'/b/i
        sums={p.lstrip('*'):h for h,p in [l.split(maxsplit=1) for l in (reg/'SHA256SUMS').read_text().splitlines()]}
        files={'Reg':['OT128.pcap','angles.csv','fire.csv'],'Cal':['rgb.mp4'],'GT':['gt.json']}
        hashes={f:sums[f'{area}/{b}/{i}/{f}'] for area,fs in files.items() for f in fs}
        require(hashes['OT128.pcap']==x['pcap_sum'] and hashes['rgb.mp4']==x['rgb_sum'],k)
        if b==inv.L:
            qa=reg.parent/'QA'
            c=inv.js(qa/f'case-{i}.json')
            m=inv.js(qa/f'ingest-{i}.json')
            hashes['camera.json']=m[f'Reg/{b}/{i}/camera.json']
            require(c['airport']==a and c['id']==i and c['frames']==900 and str(c['stand'])==x['stand'],k)
            require(all(m[f'{area}/{b}/{i}/{f}']==hashes[f] for area,fs in files.items() for f in fs),k)
        else:require(hashes['gt.json']==previous[k]['gt'],k)
        return dict(key=k,id=k.replace('/','__'),airport=a,batch=b,number=i,stand=x['stand'],model=x['model'],
                    seed=int(x['seed']),hashes=hashes,asset=previous.get(k,{}).get('asset'),camera=bool(x['camera']))
    with ThreadPoolExecutor(6) as pool:train=list(pool.map(one,allow))
    require(len(set(t['hashes']['gt.json'] for t in train))==len(train),'duplicate GT')
    random.Random(261230).shuffle(train)
    # Start with examples from every eligible batch for smoke checks and first optimizer updates.
    first={}
    for t in train:first.setdefault(t['batch'],t)
    train=list(first.values())+[t for t in train if t!=first[t['batch']]]
    classes=sorted({x['model'] for x in train})
    info=dict(run='joint-261230-v2',accepted_at=snap['start'],scanned=snap['end'],count=len(rows),
              split_sha256=sha((tests/'split.json').read_bytes()),legacy_sha256=sha(splitfile.read_bytes()),
              classes=classes,train=train)
    blob=json.dumps(info,ensure_ascii=False,sort_keys=True).encode()
    for d in (out,W):
        p=d/'manifest.json'
        require(not p.exists() or p.read_bytes()==blob,'frozen')
        p.write_bytes(blob)
    with (out/'audit.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['key','stand','previous','decision','reasons'])
        for x in rows:
            r=reasons[x['key']]
            w.writerow([x['key'],x['stand'],x['original'],'exclude' if r else 'train',','.join(r)])
    counts=Counter(x['batch'] for x in train)
    print(sha(blob),len(train),classes,counts,Counter(r[0] for r in reasons.values() if r))
    (W/'lock.py').write_text(f"HASH={sha(blob)!r}\nCOUNT={len(train)}\nRUN='joint-261230-v2'\n")
if __name__=='__main__':freeze()
