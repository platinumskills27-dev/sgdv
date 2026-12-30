import json,hashlib,os,re,random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import Counter

W=Path(os.environ['WORK'])
mq=Path.home()/'MQ/VDGS'
batch='ZHEC_Lateral_20261228'
source=mq/'ZHEC'
qa=source/'Reg'/batch/'QA'
def require(flag,what):
    if not flag: raise ValueError(what)
def sha(data): return hashlib.sha256(data).hexdigest()
def freeze():
    root=mq/'TEST数据'
    raw=(root/'train.txt').read_bytes()
    spec=(root/'split.json').read_bytes()
    split=json.loads(spec)
    ids=raw.decode('utf-8-sig').splitlines()
    test=set(split['test_ids'])
    blacklist=set(split['exclude_from_training_pcap_sha256'])
    require(split['source_batch']==batch and split['airport']=='ZHEC' and len(test)==len(blacklist)==10,'domain')
    require(ids==split['train_ids'] and len(set(ids))==len(ids)==1110 and not test.intersection(ids),'split')
    require(all(re.fullmatch('[0-9]{4}',i) for i in ids),'id')
    def one(i):
        c=json.loads((qa/f'case-{i}.json').read_bytes())
        require(c['airport']=='ZHEC' and c['id']==i and c['frames']==900,i)
        reasons=[]
        if str(c['stand'])=='346': reasons.append('ZHEC346')
        if int(i)<=10:reasons.append('historical TEST10')
        if reasons:return dict(id=i,excluded=reasons)
        m=json.loads((qa/f'ingest-{i}.json').read_bytes())
        h={f:m[f'{a}/{batch}/{i}/{f}'] for a,f in [('Reg','OT128.pcap'),('Reg','angles.csv'),('Reg','fire.csv'),('Cal','rgb.mp4'),('Reg','camera.json'),('GT','gt.json')]}
        require(h['OT128.pcap'] not in blacklist,i)
        for line in (source/f'Reg/{batch}/{i}/SHA256SUMS').read_text().splitlines():
            digest,file=line.split(maxsplit=1)
            if Path(file).name in h:require(h[Path(file).name]==digest,i)
        require((source/f'Reg/{batch}/{i}/OT128.pcap').stat().st_size==712800024,i)
        return dict(id=i,stand=str(c['stand']),model=c['model'],seed=c['seed'],hashes=h)
    with ThreadPoolExecutor(6) as pool: records=list(pool.map(one,ids))
    train=[x for x in records if 'excluded' not in x]
    for f in ['rgb.mp4','OT128.pcap','gt.json']:
        require(len({x['hashes'][f] for x in train})==len(train),f)
    require(len({x['seed'] for x in train})==len(train),'seeds')
    random.Random(261230).shuffle(train)
    report=dict(airport='ZHEC',batch=batch,as_of=split['as_of'],train_txt_sha256=sha(raw),split_sha256=sha(spec),
        classes=sorted(set(x['model'] for x in train)),train=train,excluded=[x for x in records if 'excluded' in x])
    blob=json.dumps(report,ensure_ascii=False,sort_keys=True).encode()
    p=W/'manifest.json'
    if p.exists():require(p.read_bytes()==blob,'frozen manifest mismatch')
    else:p.write_bytes(blob)
    print('frozen',sha(blob),len(train),Counter(x['model'] for x in train),Counter(str(x['excluded']) for x in report['excluded']))
if __name__=='__main__':freeze()
