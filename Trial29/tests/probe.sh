#!/bin/bash
set -eu
d=$(mktemp -d /dev/shm/probe-XXXXXX)
trap 'rm -rf "$d"' EXIT
cp viewer/* "$d"
mkdir -p "$d"/data/probe
wellocean 'cd ~/mingqi_workspace/VDGS/Trial29; export PYTHONPATH=/data/AVFusion~/源码/0e3efe387348a39774459abdeb6328763861eeb6; ../Calibration/current/.venv/bin/python -B -' < tests/map_probe.py > "$d/probe"
.venv/bin/python - "$d" <<'PY'
from playwright.sync_api import sync_playwright
import json,sys
from pathlib import Path
root=Path(sys.argv[1]);g,f=json.loads((root/'probe').read_bytes())
(root/'catalog.js').write_text('window.catalog='+json.dumps([g]))
(root/'data/probe/0.js').write_text('ipsPut("probe/0",'+json.dumps([f])+')')
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=str(next(Path.home().glob('.cache/ms-playwright/chromium_headless_shell-1259/*/chrome-headless-shell'))),args=['--no-sandbox'])
 page=b.new_page(viewport=dict(width=1500,height=790))
 page.on('pageerror',lambda err:print(err))
 page.goto((root/'index.html').as_uri());page.wait_for_timeout(1000);print(page.evaluate('getViewerState()'),page.locator('#loading').text_content());page.click('#project');page.screenshot(path='/dev/shm/testmap29.png');b.close()
PY
