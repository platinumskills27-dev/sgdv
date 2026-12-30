set -euo pipefail
p=06_Scripts/airports/ZHEC346
tar cf - --exclude='__pycache__' "$p" | wellocean 'cd ~/mingqi_workspace/VDGS && tar xmf -'
