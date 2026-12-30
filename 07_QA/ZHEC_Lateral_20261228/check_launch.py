from batch import *
guard(M)
rows=get(REG/'cases.json')
assert len(rows)>=12 and list(get(REG/'stands.json'))[:12]==pilos
assert [r['id'] for r in rows][:12]==pilos
assert get(QA/'progress.json')['accepted']>=12 and (QA/'pilot-approved').is_file() and (QA/'cargo-approved').is_file()
page=(REG/'index.html').read_text()
for i in pilos:
 chk=get(QA/f'pilot-check-{i}.json')
 assert get(QA/f'review-{i}.json')['verified']==get(REG/i/'verified.json')
 assert chk['stand']==plan[i]['stand'] and chk['model']==plan[i]['model']
 for key in [f'../../Cal/{B}/{i}/rgb.mp4',f'../../Cal/{B}/{i}/lidar.mp4',f'{i}/OT128.pcap',f'../../GT/{B}/{i}/gt.json',f'../../GT/{B}/{i}/lines.csv',f'../../CONFIG/{B}/{i}/config.json',f'{i}/verified.json',f'{i}/QA/stages.jpg']:
  assert f'href="{key}"' in page and Network(os.path.normpath(str(REG/key))).is_file(),key
assert sum(get(QA/f'pilot-check-{i}.json')['rays'] for i in pilos)==9216
for ext in ['md','html']:
 link=f'Reg/{B}/index.html'
 assert link in (M/f'index.{ext}').read_text()
 p=Path(M).parent/f'index.{ext}'
 before=p.read_text()
 url='ZHEC/'+link; label='ZHEC · 3 号货机坪 · 正式训练集 · 计划 1200 组 · '+B
 if url in before:continue
 if ext=='md':after=before.rstrip()+f'\n- [{label}]({url})\n'
 else:
  assert before.count('</main>')==1
  after=before.replace('</main>',f'<a class="batch" href="{url}">{label}</a></main>')
 tmp=p.with_name('.'+uuid.uuid4().hex+'.part')
 with tmp.open('x') as f:
  f.write(after);f.flush();os.fsync(f.fileno())
 assert tmp.read_text()==after and p.read_text()==before
 os.replace(tmp,p)
 assert p.read_text()==after
print('MQ verified',len(rows),'cases, 12 pilots, 96 links and both indexes',now())
