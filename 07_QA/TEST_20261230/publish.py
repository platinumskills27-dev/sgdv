from common import *
import re,csv,datetime,collections
assert not dst.exists() and not (D/'.TEST数据-20261230.partial').exists()
assert 'complete 380 ' in (j/'mqcopy2.log').read_text()
hashes=rd(j/'original_hashes.json')
ids=[s['id'] for s in samples];stands={s['stand'] for s in samples}
assert len(ids)==len(set(ids))==10 and len(stands)==9
assert len(hashes)==380
assert (tmp/'selected.json').read_bytes()==(j/'selected.json').read_bytes()
maps=rd(src/'GT'/b/'mounts.json')
put(tmp/'GT'/b/'mounts.json',dump({k:maps[k] for k in sorted(stands)}))
offsets=(src/'GT'/b/'offsets.csv').read_text().splitlines()
keep=[s for s in offsets[1:] if s.split(',')[0] in stands]
assert len(keep)==len(stands)
put(tmp/'GT'/b/'offsets.csv','\r\n'.join([offsets[0]]+keep)+'\r\n')
manifest=io.StringIO()
w=csv.writer(manifest)
w.writerow(['airport','batch','id','stand','model','role','seed','route','mast_lateral_m','pcap_sha256'])
links=[]
for a in samples:
 i=a['id'];h=rd(tmp/'Reg'/b/'QA'/f'ingest-{i}.json')
 v=rd(tmp/'Reg'/b/i/'verified.json')
 cfg=rd(tmp/'CONFIG'/b/i/'config.json')
 gt=rd(tmp/'GT'/b/i/'gt.json')
 m=rd(tmp/'Reg'/b/'QA'/f'case-{i}.json')
 assert a==dict(m,pcap_sha256=h[f'Reg/{b}/{i}/OT128.pcap'])
 assert gt['seed']==a['seed'] and gt['model']==a['model']==v['model'] and gt['stand']==cfg['stand']==a['stand']==v['stand']
 assert len(gt['frames'])==v['frames']==900 and v['rays']==v['matched']==a['rays']
 assert [t['id'] for t in cfg['stop_lines'] if t['target']]==[a['bar']]
 assert (tmp/'Reg'/b/i/'OT128.pcap').stat().st_size==712800024
 for t in ('Cal','GT','Reg','CONFIG'):
  assert (tmp/t/b/i).is_dir()
 for line in (tmp/'Reg'/b/i/'SHA256SUMS').read_text().splitlines():
  sha,rel=line.split(None,1); assert h[rel]==sha
 w.writerow(['ZHEC',b,i,a['stand'],a['model'],a['role'],a['seed'],a['route'],a['mast_lateral_m'],a['pcap_sha256']])
 role='货机' if a['role']=='freighter' else '客机'
 links.append(f"| {i} | {a['stand']} | {a['model']} | {role} | {a['route']} | {a['mast_lateral_m']:+.2f} | [RGB](Cal/{b}/{i}/rgb.mp4) · [点云](Cal/{b}/{i}/lidar.mp4) · [PCAP](Reg/{b}/{i}/OT128.pcap) · [配置](CONFIG/{b}/{i}/config.json) · [真值](GT/{b}/{i}/gt.json) · [线表](GT/{b}/{i}/lines.csv) |")
put(tmp/'test.csv','\ufeff'+manifest.getvalue())
for _ in range(6):
 progress=rd(qa/'progress.json')
 names={x.name for x in qa.iterdir()}
 accepted=sorted(x[5:9] for x in names if re.fullmatch(r'case-\d{4}\.json',x))
 if len(accepted)==progress['accepted'] and all(f'ingest-{i}.json' in names for i in accepted):break
 time.sleep(1)
else:raise RuntimeError('unstable checkpoint')
train=sorted(set(accepted)-set(ids))
assert len(train)+10==len(accepted) and not set(train).intersection(ids)
pcaps=rd(j/'pcap_snapshot.json')
for i in accepted:
 if i not in pcaps:pcaps[i]=rd(qa/f'ingest-{i}.json')[f'Reg/{b}/{i}/OT128.pcap']
assert not {pcaps[i] for i in train}.intersection(a['pcap_sha256'] for a in samples)
assert all(pcaps[a['id']]==a['pcap_sha256'] for a in samples)
print('PCAP and ID split verified',len(accepted),len(train),len(ids),flush=True)
stamp=datetime.datetime.fromisoformat(progress['updated']).strftime('%Y-%m-%d %H:%M:%S')
put(tmp/'train.txt','\n'.join(train)+'\n')
put(tmp/'test.txt','\n'.join(ids)+'\n')
put(tmp/'split.json',dump(dict(airport='ZHEC',source_batch=b,as_of=progress['updated'],test_ids=ids,train_ids=train,exclude_from_training_pcap_sha256=[a['pcap_sha256'] for a in samples],test_stands=sorted(stands))))
total=sum((tmp/k).stat().st_size for k in hashes)
table='\n'.join(links)
doc=f"""# TEST数据 · 鄂州花湖机场 3 号货机坪

本目录从 [ZHEC 正式训练集](../ZHEC/Reg/{b}/index.html) 的已验收数据中选出 **10 组**，保留原编号与相对路径。10 种机型覆盖 9 个机位，波音和空客各 5 组，其中客机 9 组、货机 1 组。每组 90 秒，共 15 分钟。样本和原始回执约 {total/1e9:.2f} GB。

## 样本速查

| 编号 | 机位 | 机型 | 用途 | 进场路线 | 立杆横移（米） | 数据链接 |
|---|---|---|---|---|---:|---|
{table}

立杆横移以机位中轴为零，面向来机时左正右负。333 机位的两组采用不同机型及路线。抽样覆盖不同安装偏移、机型和机位，未按识别结果挑选。

## 训练与测试划分

- [测试编号](test.txt) 对应本目录 10 组。[测试清单](test.csv) 含机型、机位、种子、路线、立杆偏移和 PCAP 校验值。[原始选样记录](selected.json) 保留验收摘要。
- [训练编号](train.txt) 对应原批次截至 {stamp}（北京时间）已验收 {len(accepted)} 组中的其余 **{len(train)} 组**。文件每行一个四位编号，读取时保留前导零。训练数据仍在原批次内。直接遍历原批次会把测试样本一并读入。
- [划分清单](split.json) 记录训练、测试编号及须排除的点云校验值。后续新增组通过验收后，可从原批次的全部已验收编号中扣除这 10 个测试编号。跨批次合并时还需根据 PCAP 校验值防止重复。
- 这次按样本划分，训练和测试可能共享背景。若要评估未见过的机位，需要另外按机位隔离。如果此前已经用这些编号训练过模型，评估时应说明这一点。
- 旧批次 ZHEC_TEST10_20261228 与原训练集前十组点云重复，本次未选这些编号。旧批次不要单独作为独立测试集。

## 文件与校验

四个目录内都使用 `{b}/四位编号/`。Cal 提供相机与纯点云视频，Reg 提供雷达包、相机参数、射线表和验收资料。GT 下的 [安装位姿](GT/{b}/mounts.json) 与 [偏移表](GT/{b}/offsets.csv) 只含本次选中的机位。每组 GT 含 900 帧真值和机位线表，CONFIG 含每条停位线适用机型和目标标记。

盲测只向算法提供允许的输入。GT、CONFIG、验收资料、清单和带标签的文件名需隔离。原批次入库与验收回执位于 [Reg 批次 QA 目录](Reg/{b}/QA/)。

在本目录执行 `sha256sum -c files.sha256` 可核验除校验清单本身外的所有文件。复制时已用原始入库校验值回读核对每份样本文件。原批次没有移动或改写。
"""
put(tmp/'index.md',doc)
for k in ['index.md','train.txt','test.txt','test.csv','split.json','selected.json',f'GT/{b}/mounts.json',f'GT/{b}/offsets.csv']:
 hashes[k]=hashlib.sha256((tmp/k).read_bytes()).hexdigest()
assert all((tmp/path).exists() for path in re.findall(r'\]\(([^)]+)\)',doc) if not path.startswith('../'))
files={str(x.relative_to(tmp)) for x in tmp.rglob('*') if x.is_file()}
assert files-{'files.sha256'}==set(hashes),files.symmetric_difference(set(hashes))
put(tmp/'files.sha256',''.join(f'{v}  {k}\n' for k,v in sorted(hashes.items())))
(j/'split_snapshot.json').write_text(dump(dict(stamp=stamp,accepted=len(accepted),train=len(train),size=total)))
assert not dst.exists()
network.client().call('rename',share.path(tmp.rel()),share.path(dst.rel()))
assert (dst/'index.md').read_text()==doc and not tmp.exists()
print('PUBLISHED',len(hashes)+1,stamp,len(accepted),len(train),total,flush=True)
