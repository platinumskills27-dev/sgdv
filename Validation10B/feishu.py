from pathlib import Path
import subprocess,json,sys,time
base=Path(__file__).resolve().parent
chat=json.loads((base.parent/'08_Exports/Fleet30/01/rgb.receipt.json').read_text())['data']['chat_id']
assert chat==__import__('os').environ['VDGS_FEISHU_CHAT_ID']
tag=sys.argv[1]
out=base/'receipts'/(tag+'.json')
if out.exists():
 print(out.read_text()[:250])
 sys.exit()
for attempt in range(3):
 r=subprocess.run(['lark-cli','im','+messages-send','--as','bot','--chat-id',chat,'--idempotency-key','vdgs-blind10b-1223-'+tag,*sys.argv[2:]],capture_output=True,text=True,cwd=base,timeout=160)
 try:
  msg=json.loads(r.stdout)
  if msg.get('ok') and msg['data']['chat_id']==chat and msg['data']['message_id']:
   out.write_text(json.dumps(dict(data=msg['data'],args=sys.argv[2:]),ensure_ascii=False,indent=2))
   print(msg['data'])
   break
 except ValueError: pass
 print(r.stdout[:450],r.stderr[:350])
 time.sleep(3)
else: raise RuntimeError(tag)
