#!/usr/bin/env bash
set -euo pipefail
case "$PWD" in /data/AVFusion|/data/AVFusion~) ;; *) exit 1;; esac
test -w .
test "$(findmnt -n -o TARGET -T .)" = /data
mkdir -p 算法/{Model/{Centerpoint/{整机,鼻轮},YOLO/{飞机检测,机型分类},派生标签},ModelResult,环境} 测试验证/{结果,用例} 管理
export YOLO_CONFIG_DIR="$PWD/算法/环境/yolo" MPLCONFIGDIR="$PWD/算法/环境/mpl"
export PYTHONDONTWRITEBYTECODE=1
py="$HOME/mingqi_workspace/AB/09_YOLO26/.venv/bin/python"
"$py" - <<'PY'
from pathlib import Path
import tempfile,torch,importlib.metadata as m, json, io
root=Path('算法/环境')
x=torch.tensor([[1.,2.],[3.,4.]],device='cuda')
with tempfile.TemporaryDirectory(dir=root) as tmp:
 p=Path(tmp)/'check.pt'
 torch.save({'tensor':x.T.contiguous()},p)
 a=torch.load(p,weights_only=True)['tensor']
 assert torch.equal(a,x.T) and (a@x)[0,0]==10
info=dict(gpu=torch.cuda.get_device_name(),cuda=torch.version.cuda,packages={k:m.version(k) for k in ['torch','torchvision','ultralytics','numpy','scipy','opencv-python']})
print(info)
(root/'preflight.json').write_text(json.dumps(info,indent=2))
PY
