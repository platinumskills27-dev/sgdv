"""Redis adapter. A caller supplies a client scoped to the requested namespace."""
import json
class RedisSink:
    def __init__(self,client,airport,stand,run,*,production=False):
        if not all(x.replace('-','').replace('_','').isalnum() for x in [airport,stand,run]):raise ValueError('invalid key')
        pair='{'+airport+':'+stand+'}'
        self.prefix=f'vdgs:prod:{pair}' if production else f'vdgs:test:{pair}:{run}'
        self.client=client
        self.key=(run,airport,stand)
        self.last=-1
    def publish(self,row):
        if (row['run_id'],row['airport_id'],row['stand_id'])!=self.key:raise ValueError('wrong run')
        if row['seq']<=self.last:return False
        text=json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        pipe=self.client.pipeline(transaction=True)
        pipe.set(self.prefix+':latest',text,px=600)
        pipe.xadd(self.prefix+':results',{'payload':text},maxlen=30000,approximate=True)
        pipe.execute()
        self.last=row['seq']
        return True
