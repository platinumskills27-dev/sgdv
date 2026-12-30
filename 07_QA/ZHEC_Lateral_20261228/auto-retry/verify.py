"""Read-only integrity check of prior receipts and newly accepted groups."""
import batch as b, hashlib, json, sys
def receipts(n):
    h=hashlib.sha256()
    for i in list(b.plan)[:n]:
        for key in ['case','ingest']:
            d=(b.QA/f'{key}-{i}.json').read_bytes()
            h.update(d)
            if key=='case':
                x=json.loads(d)
                assert x['id']==i and x['seed']==b.plan[i]['seed']
    return h.hexdigest()
print('through 1009',receipts(1009),flush=True)
p=b.get(b.QA/'progress.json')
print(p)
if len(sys.argv)>1:
    for i in sys.argv[1:]:
        receipt=b.get(b.QA/f'ingest-{i}.json')
        row=b.get(b.QA/f'case-{i}.json')
        assert all(row[k]==b.plan[i][k] for k in ['stand','model','seed'])
        v=b.get(b.REG/i/'verified.json')
        assert v['matched']==v['rays']>=384 and v['frames']==900
        for path,h in receipt.items():
            assert b.digest(b.M/path)==h,path
        print(i,'files verified:',len(receipt),'rays',v['matched'],'seed',row['seed'],flush=True)
