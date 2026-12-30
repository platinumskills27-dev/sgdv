"""Send a text-only final report once, after the batch and shared volume checks."""
import batch as b
from collections import Counter
from pathlib import Path
import csv,io
def report():
 p=b.read(b.Q/'progress.json')
 q=b.read(b.Q/'summary.json')
 assert p['state']=='finished' and p['verified']==200 and p['notified']==list(range(10,201,10))
 assert q['groups']==200 and q['roles']=={'passenger':60,'cargo':140} and q['feishu_notifications']==20
 assert q['files']=={'.pcap':200,'.mp4':400,'gt.json':200,'lines.csv':200,'rays.csv':200}
 assert b'verified 200 cases' in b.mqget(b.Q/'verify.log')
 assert b'PASS.' in b.mqget(b.Q/'volume-review.log')
 old=b.read(b.BASE/'Reg/Fleet100_20261223/QA/locked.json')
 new=b.read(b.Q/'locked.json')
 assert b.digest(b.mqget(b.Q/'locked.json'))=='e0f35db58e121e57c20ab620cfbb34017b1d20b42909b4a0c77c310e6bf9158c'
 assert Counter(x['model'] for x in list(old.values())*2)==Counter(q['models'])
 rows=list(csv.DictReader(io.StringIO(b.mqget(b.Q/'preflight-200.csv').decode('utf-8-sig'))))
 assert [x['id'] for x in rows]==p['ids']==[str(i) for i in range(101,301)]
 assert [int(x['seed']) for x in rows]==list(range(261224101,261224301))
 receipts={b.read(b.Q/f'feishu-{i}.json')['message_id'] for i in p['notified']}
 assert len(receipts)==20
 dst=b.Q/'feishu-final.json'
 if b.present(dst):
  assert b.read(dst)['message_id'] not in receipts
  print('Already confirmed')
  return
 msg=(f"VDGS {b.B} 最终验收汇报\n"
      f"新增 200/200 组全部通过，编号 101–300。客机 60 组（10 型各 6 组），货机 140 组（A350F 56、MD-11F 42、B757-200F 42）。\n"
      f"400 段 90 秒 720p 视频、200 份 OT128 仿真 PCAP、200 份逐帧 GT 及机位线，清单约 {q['bytes_total']/1e9:.2f} GB。\n"
      f"原定 200 个种子和验收阈值保持不变，{q['accepted_rays']:,} 条抽检射线通过。货机位使用 6 米设备立杆。雷达为通用校正参数仿真，A350F 借用 A350-900 停位线。\n"
      f"共享盘索引和校验记录已复核，20 条进度通知回执已确认。\n~/MQ/VDGS/ZBAA/index.html\n~/MQ/VDGS/ZBAA/Reg/{b.B}/QA/summary.json")
 target=__import__('os').environ['VDGS_FEISHU_USER_ID']
 chat=b.read(b.BASE/'Reg/Blind10B/01/QA/rgb.receipt.json')['data']['chat_id']
 args=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--text',msg,'--idempotency-key',f'vdgs-{b.B}-final']
 for i in range(5):
  try:
   r=b.json.loads(b.sp.run(args,capture_output=True,timeout=60,check=True).stdout)
   assert r['ok'] and r['data']['chat_id']==chat and r['data']['message_id'] and r['data']['message_id'] not in receipts
   b.write(dst,dict(message_id=r['data']['message_id'],create_time=r['data']['create_time'],text=msg))
   assert b.read(dst)['message_id']==r['data']['message_id']
   print('Final receipt confirmed',b.read(dst)['message_id'])
   return
  except (ValueError,KeyError,b.sp.SubprocessError):
   if i==4:raise
   b.time.sleep(10*(i+1))
if __name__=='__main__':report()
