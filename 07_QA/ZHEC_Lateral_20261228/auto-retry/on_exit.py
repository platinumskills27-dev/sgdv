"""systemd ExecStopPost hook. Only abnormal exits send text, once per checkpoint."""
from delivery import *
import traceback

def report(result,status):
    if result=='success':
        return
    qa=M/'Reg'/B/'QA'
    run_dir=Path('/run/user')/str(os.getuid())
    lock=open(run_dir/(B+'.lock'),'a')
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        return  # A different instance currently owns the same batch.
    count=None
    try:
        guard(M)
        if (qa/'progress.json').exists() and get(qa/'progress.json').get('state')=='finished':
            return
        accepted=sorted(p.name for p in qa.iterdir() if re.fullmatch(r'case-\d{4}\.json',p.name))
        assert accepted==[f'case-{i:04}.json' for i in range(1,len(accepted)+1)]
        count=len(accepted)
        write(qa/'progress.json',dict(batch=B,accepted=count,total=1200,state='interrupted',
              updated=now(),service_result=result,exit_status=status))
    except Exception:
        traceback.print_exc()
    checkpoint=f'{count:04}' if count is not None else 'unknown'
    key='zhec-lateral-20261228-stop-'+checkpoint
    receipt=qa/f'interruption-{checkpoint}.json'
    temp=run_dir/(key+'.json')
    if count is not None and receipt.exists():
        return
    target=__import__('os').environ['VDGS_FEISHU_USER_ID']
    info=f'已验收 {count}/1200 组。' if count is not None else '暂时无法读取 MQ 进度。'
    message=f'鄂州花湖 ZHEC · {B} 生成异常中断。{info}服务退出状态 {result} ({status})。系统将按重试策略尝试恢复。'
    if temp.exists():
        data=get(temp)
    else:
        cmd=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--text',message,'--idempotency-key',key]
        res=sp.run(cmd,capture_output=True,text=True,timeout=50,check=True)
        data=json.loads(res.stdout)
        assert data['ok'] and data['data']['message_id'].startswith('om_')
        temp.write_text(json.dumps(data))
    assert data['ok'] and data['data']['chat_id']==__import__('os').environ['VDGS_FEISHU_CHAT_ID']
    if count is not None:
        write(receipt,dict(key=key,data=data['data'],ok=True,accepted=count,text=message,updated=now()))
        assert get(receipt)['data']==data['data']
        temp.unlink()

if __name__=='__main__':
    report(os.environ.get('SERVICE_RESULT','success'),os.environ.get('EXIT_STATUS','unknown'))
