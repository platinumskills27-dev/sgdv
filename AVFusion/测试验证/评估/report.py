from .compare import OUT,samples,stats,json,csv,np
from pathlib import Path

def table(rows):
    lines=['|实验|雷达斜距 m|应评|拟合候选|候选率|双轴合格|合格占应评|X/Y P50 cm|X/Y P95 cm|X/Y 最大 cm|','|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name,data in rows.items():
        for lo,hi in [(0,9999),(0,20),(20,40),(40,60),(60,100),(100,9999)]:
            s=stats([r for r in data if lo<=float(r['dist_m'])<hi])
            n,v,b=s['total'],s['valid'],s['both']
            if not n: continue
            metrics=[' / '.join(map(str,p)) for p in s['cm']] if v else ['—']*3
            band='全程' if lo==0 and hi==9999 else f'≥{lo}' if hi==9999 else f'[{lo},{hi})'
            lines.append(f'|{name}|{band}|{n}|{v}|{v/n:.1%}|{b}|{b/n:.1%}|'+ '|'.join(metrics)+'|')
    return lines

def main():
    rows={m:list(csv.DictReader((OUT/f'{m}.csv').open())) for m in 'ABCD'}
    assert all(len(d)==1157 for d in rows.values())
    assert len({tuple((r['id'],r['sec']) for r in d) for d in rows.values()})==1
    for m,data in rows.items():
        assert stats(data)==json.loads((OUT/f'stats-{m}.json').read_text())
    lines=['# P1 · 北京仿真数据鼻轮定位诊断','',
    '**现有方法未能稳定满足两轴各 5 cm 的目标。** 先复核外参、稀疏点下的轮胎拟合及模型自带鼻轮参考点。此处只做开发诊断，不判定正式验收。','',
    '样本取 ZBAA Fleet200_20261223 训练分区，每种机型取首个架次。每架取第 1 至 89 秒，每秒一次，每个时刻使用结束前的完整扫描。全程 1,157 个时刻。没有 20 m 以内的样本。距离为雷达到参考点的三维斜距。','',
    'A 使用真值外参。B 改用现有 RGB mapping。C 在 B 基础上向搜索窗加入每轴 ±0.35 m 和方向 ±6° 的均匀扰动。D 与 C 共用扰动，合并最近三圈。四项均采用真值辅助裁剪、运动补偿与方向，以局部水平道面和轮胎圆弧拟合估计位置，参考为原始 nosewheel_m。只验证局部几何可行性，无法代替独立轮轴投影真值和完整 5 Hz 回放。','',
    '## 分段结果','',*table(rows),'',
    '误差分布只统计有候选的周期。双轴合格要求绝对误差各自不超过 0.05 m。标定失败、点数不足及地面不可信的周期均保留在应评数内。','',
    '## 独立标定与共同候选','',
    '下表对比 A、B 均有拟合候选的时刻，外参单项为把同一真值参考点经过独立标定链后与原坐标比较。','',
    '|编号|机型|共同候选|A 的 X/Y P95 cm|B 的 X/Y P95 cm|外参单项 X/Y P95 cm 或失败原因|','|---|---|---:|---|---|---|']
    for rel in samples():
        pairs=[(a,b) for a,b in zip(rows['A'],rows['B']) if a['id']==rel.name and a['state']==b['state']=='fit_candidate']
        meta=json.loads((OUT/f'truth-{rel.name}.json').read_text())
        mapdata=json.loads((OUT/f'mapping-{rel.name}.json').read_text())
        def metric(index,keys):
            if not pairs:return '—'
            vals=np.array([[float(pair[index][k]) for k in keys] for pair in pairs])
            return ' / '.join(f'{v:.2f}' for v in np.percentile(abs(vals)*100,95,axis=0))
        keys=['dx_m','dy_m']
        lines.append('|{}|{}|{}|{}|{}|{}|'.format(rel.name,meta['model'],len(pairs),metric(0,keys),metric(1,keys),mapdata.get('error',metric(1,['cal_x_m','cal_y_m']))))
    lines+=['','## 复现','',
    '在本地工程根目录使用锁定的 Python 环境，设置 OPENBLAS_NUM_THREADS=1，按以下顺序运行。临时目录为 /dev/shm/avfusion-p1，含真值信息，不供模型推理读取。','',
    '```bash','for op in ray truth mapping; do .venv/bin/python -B -m 测试验证.评估.pilot "$op" || exit 1; done','.venv/bin/python -m 测试验证.评估.sample','for m in A B C D; do .venv/bin/python -m 测试验证.评估.compare "$m" || exit 1; done','.venv/bin/python -m 测试验证.评估.report','```','']
    (OUT/'P1.md').write_text('\n'.join(lines))

if __name__=='__main__': main()
