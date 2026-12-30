from playwright.sync_api import sync_playwright
import os,json,sys
from pathlib import Path
D=Path(os.environ['D']);L=Path(os.environ['L'])
d=json.loads((L/'report.json').read_text())
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=str(next(Path.home().glob('.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell'))),args=['--no-sandbox'])
 page=b.new_page(viewport=dict(width=1340,height=955))
 page.set_default_timeout(3200)
 errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(Path(sys.argv[1]).absolute().as_uri())
 page.wait_for_timeout(240)
 print('errors',errors,page.locator('#metrics').inner_text())
 assert not errors
 page.screenshot(path=str(L/'preview.png'))
 def fit():
  assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
 fit()
 assert page.locator('#batchlist tbody tr').count()==14
 page.click('#tabs button[value="ZBAA"]')
 assert page.locator('#batchlist tbody tr').count()==7
 page.click('[data-batch="Fleet30"]')
 assert len(page.evaluate('visible'))==30
 page.click('#seeDup')
 assert len(page.evaluate('visible'))==10
 with page.expect_download() as v:page.click('#download')
 assert len(v.value.path().read_text().splitlines())==11
 page.click('#reset');page.select_option('#unique','new')
 assert len(page.evaluate('visible'))==len(d['rows'])-10
 page.click('#next')
 page.fill('#q','ZHEC 346')
 print('346',len(page.evaluate('visible')))
 assert len(page.evaluate('visible'))>=200
 page.click('#reset');page.select_option('#city','ZHEC')
 page.select_option('#batch','ZHEC_Lateral_20261228')
 assert len(page.evaluate('visible'))==d['progress']['accepted']
 print(page.locator('#standNote').inner_text(),page.locator('#airportnote').inner_text())
 urls=page.locator('a').evaluate_all('els=>els.map(e=>e.href)')
 bad=[u for u in set(urls) if not Path(u.split('#')[0].removeprefix('file://')).is_file()]
 print('broken',bad[:2]);assert not bad
 page.set_viewport_size({'width':390,'height':844});fit()
 page.evaluate("window.scrollTo(0,0)");page.screenshot(path=str(L/'mobile.png'))
 print('OK');b.close()
