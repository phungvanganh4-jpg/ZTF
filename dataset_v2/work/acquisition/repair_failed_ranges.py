"""One bounded retry per failed HATS range; reuse all other saved chunks."""
import argparse,json,time
import hats_acquire as h
ap=argparse.ArgumentParser();ap.add_argument('--watch',action='store_true');ap.add_argument('--minutes',type=float,default=120);args=ap.parse_args()
log=h.R/'range_repair_attempts.jsonl';attempted=set()
if log.exists():attempted={(x['url'],x['a'],x['b']) for x in map(json.loads,log.read_text(encoding='utf8').splitlines())}
end=time.time()+args.minutes*60
while True:
    metas={}
    for p in (h.CACHE/'ranges').glob('*/metadata_*.json'):
        x=json.loads(p.read_text());fi=int(p.stem.split('_')[-1]);metas[x['url']]=p.parent/f'file{fi}'
    receipts=[]
    if h.RECEIPTS.exists():
        for s in h.RECEIPTS.read_text(encoding='utf8').splitlines():
            try:receipts.append(json.loads(s))
            except json.JSONDecodeError:pass
    h.SPENT=sum(x.get('download_bytes',0) for x in receipts)
    for x in receipts:
        a=x.get('range_start');b=x.get('range_end_exclusive');url=x.get('url')
        key=(url,a,b)
        if x.get('status')!='FAILED' or a is None or b is None or key in attempted or url not in metas:continue
        path=metas[url]/f'range_{a}_{b}.bin'
        if path.exists():continue
        attempted.add(key);rec={'url':url,'a':a,'b':b,'status':'STARTED'}
        try:h.get(url,path,a,b);rec['status']='COMPLETE';print('RANGE_REPAIRED',a,b,flush=True)
        except Exception as e:rec.update(status='FAILED',error=repr(e));print('RANGE_REPAIR_FAILED',repr(e),flush=True)
        h.append(log,rec)
    if not args.watch or time.time()>end or (h.R/'STOP_REPAIR').exists():break
    time.sleep(30)
