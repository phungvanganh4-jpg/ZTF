"""Read official ZTF HATS row groups once, cache HTTP ranges, emit actual epochs.

No statistical-summary substitutions. Remote catalogs are read-only. The raw
compressed selected row groups are cached for subsequent targets in the same sky.
"""
import argparse, concurrent.futures, io, json, os, pathlib, struct, sys, threading, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
R = pathlib.Path(__file__).resolve().parent
ROOT = R.parents[1]
sys.path.insert(0, str(ROOT/'_deps'))
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests

CACHE = ROOT/'cache'/'hats'
CACHE.mkdir(parents=True, exist_ok=True)
BASE = 'https://ipac-irsa-ztf.s3.amazonaws.com/'
PREFIX = 'ztf/enhanced/dr24/lc/hats/ztf_dr24_lc-hats/dataset/'
LOCK = threading.Lock()
RECEIPTS = R/'hats_http.jsonl'
MANIFEST = R/'hats_batches.jsonl'
STOP = R/'STOP_HATS'
MAX_BYTES = 20*1024**3
SPENT = 0
RESERVED = 0
COLS = ['objectid','filterid','fieldid','rcid','objra','objdec','nepochs','lightcurve']

def append(path, obj):
    with LOCK:
        with path.open('a', encoding='utf8') as f:
            f.write(json.dumps(obj, ensure_ascii=False)+'\n')

def get(url, path, start=None, end=None, limit=32*1024**2):
    """Stream an exact HTTP range; resume a partial range without resetting ledger."""
    global SPENT, RESERVED
    if path.exists():
        return path
    partial = path.with_suffix(path.suffix+'.part')
    previous = partial.stat().st_size if partial.exists() and start is not None else 0
    headers = {'Accept-Encoding':'identity'}
    if start is not None:
        headers['Range'] = f'bytes={start+previous}-{end-1}'
        expected = end-start-previous
    else:
        expected = limit
    with LOCK:
        if SPENT+RESERVED+expected > MAX_BYTES:
            raise RuntimeError('CURRENT_BATCH_SOFT_BUDGET_REACHED')
        RESERVED += expected
    rec={'url':url,'range_start':start,'range_end_exclusive':end,'resume_bytes':previous,
         'utc':datetime.now(timezone.utc).isoformat(),'download_bytes':0}
    t=time.monotonic()
    response=None
    try:
        with requests.get(url, headers=headers, stream=True, timeout=(15,90)) as q:
            response=q
            rec['http_status']=q.status_code
            q.raise_for_status()
            if start is not None and q.status_code != 206:
                raise ValueError('SERVER_IGNORED_HTTP_RANGE')
            if start is not None:
                cr=q.headers.get('Content-Range','')
                if not cr.startswith(f'bytes {start+previous}-{end-1}/'):
                    raise ValueError('CONTENT_RANGE_MISMATCH:'+cr)
            with partial.open('ab' if previous else 'wb') as f:
                for block in q.iter_content(1024*1024):
                    if not block: continue
                    rec['download_bytes'] += len(block)
                    if rec['download_bytes']>expected:
                        raise ValueError('RESPONSE_LARGER_THAN_EXPECTED')
                    f.write(block)
            if start is not None and rec['download_bytes'] != expected:
                raise ValueError('INCOMPLETE_RANGE')
            rec['content_range']=q.headers.get('Content-Range')
            rec['content_length']=q.headers.get('Content-Length')
        partial.replace(path)
        rec['status']='COMPLETE'
        return path
    except Exception as exc:
        rec['cached_response_bytes']=rec['download_bytes']
        if response is not None:
            try:rec['download_bytes']=max(rec['download_bytes'],int(response.raw.tell()))
            except Exception:pass
        rec.update(status='FAILED',error=repr(exc))
        raise
    finally:
        rec['elapsed_s']=time.monotonic()-t
        with LOCK:
            SPENT+=rec['download_bytes']; RESERVED-=expected
        append(RECEIPTS,rec)

class RangeFile(io.RawIOBase):
    def __init__(self,url,folder,size):
        self.url,self.folder,self.size,self.pos=url,folder,int(size),0
        folder.mkdir(parents=True,exist_ok=True)
        self.ranges=[]
        for f in folder.glob('range_*_*.bin'):
            _,a,b=f.stem.split('_');self.ranges.append((int(a),int(b),f))
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self,offset,whence=0):
        self.pos=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset
        return self.pos
    def ensure(self,a,b):
        for x,y,p in self.ranges:
            if x<=a and b<=y:return x,y,p
        pos=a
        while pos<b:
            ends=[y for x,y,p in self.ranges if x<=pos<y]
            if not ends:break
            pos=max(ends)
        if pos>=b:return a,b,None
        if b-a>8*1024**2:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                jobs=[pool.submit(self.ensure,x,min(b,x+8*1024**2)) for x in range(a,b,8*1024**2)]
                for job in jobs:job.result()
            return a,b,None
        dest=self.folder/f'range_{a}_{b}.bin'
        get(self.url,dest,a,b)
        v=(a,b,dest);self.ranges.append(v);return v
    def read(self,n=-1):
        a=self.pos;b=self.size if n<0 else min(self.size,a+n);self.pos=b
        if a>=b:return b''
        x,y,p=self.ensure(a,b)
        if p is not None:
            with p.open('rb') as f:f.seek(a-x);return f.read(b-a)
        result=bytearray();pos=a
        while pos<b:
            covers=[(x,y,p) for x,y,p in self.ranges if x<=pos<y]
            x,y,p=max(covers,key=lambda v:v[1]);end=min(y,b)
            with p.open('rb') as f:f.seek(pos-x);result.extend(f.read(end-pos))
            pos=end
        return bytes(result)

def new_targets():
    path=ROOT/'work'/'labels'/'new_ztf_matches.csv'
    if not path.exists():return pd.DataFrame()
    try:
        d=pd.read_csv(path,dtype={'oid':str,'primary_ztf_oid':str})
        if 'association_usable' in d:d=d[d.association_usable.astype(str).str.lower().eq('true')]
        if 'primary_ztf_oid' not in d:d['primary_ztf_oid']=d['oid']
        return d
    except Exception:return pd.DataFrame()

def emit(table,targets,batch_name,url,row_group):
    lookup={str(x.primary_ztf_oid):x.object_id for x in targets.itertuples()}
    mask=pc.is_in(table['objectid'],value_set=pa.array([int(k) for k in lookup],type=pa.int64()))
    chosen=table.filter(mask)
    records=[]; objects=[]
    for row in chosen.to_pylist():
        oid=str(row['objectid']);obj=lookup[oid];lc=row['lightcurve'];n=len(lc['hmjd'])
        flags=np.asarray([65535 if x is None else x for x in lc['catflags']],dtype=np.int64)
        m=np.asarray(lc['mag'],dtype=float);e=np.asarray(lc['magerr'],dtype=float);t=np.asarray(lc['hmjd'],dtype=float)
        good=np.isfinite(t)&np.isfinite(m)&(m<=50)&np.isfinite(e)&(e>0)&((flags&32768)==0)
        clean=good&(flags==0)
        objects.append({'object_id':obj,'ztf_oid':oid,'n_rows':n,'n_valid':int(good.sum()),
                        'n_distinct_valid_epochs':int(np.unique(t[good]).size),
                        'n_catflags_zero':int(clean.sum()),'band':{1:'g',2:'r',3:'i'}.get(row['filterid'],'UNKNOWN'),
                        'fieldid':row['fieldid'],'rcid':row['rcid'],'time_kind':'HMJD','row_group':row_group})
        for i in range(n):
            records.append({'object_id':obj,'ztf_oid':oid,'band':{1:'g',2:'r',3:'i'}.get(row['filterid'],'UNKNOWN'),
                'time_value':lc['hmjd'][i],'hmjd':lc['hmjd'][i],'time_kind':'HMJD',
                'mag':lc['mag'][i],'magerr':lc['magerr'][i],'catflags':lc['catflags'][i],
                'clrcoeff':lc['clrcoeff'][i],'fieldid':row['fieldid'],'rcid':row['rcid'],
                'ccdid':row['rcid']//4+1,'qid':row['rcid']%4+1,
                'objra':row['objra'],'objdec':row['objdec'],'source_segment':f'ZTF_DR24_HATS:{oid}',
                'source_file':url,'source_url':url,'release':'DR24','partition':batch_name.rsplit('_f',1)[0],
                'source_row_group':row_group,'source_epoch_index':i,
                'measurement_kind':'ZTF_NATIVE_PSF_MAG','basic_valid':bool(good[i]),'catflags_zero':bool(clean[i])})
    if not records:return {'rows':0,'objects':0}
    dest=CACHE/f'epochs_batch_{batch_name}.parquet'
    # Atomic batch delivery; never use an output's existence as proof of completion.
    temp=dest.with_suffix('.tmp.parquet');pq.write_table(pa.Table.from_pylist(records),temp,compression='zstd');temp.replace(dest)
    csv_dest=dest.with_suffix('.csv.gz');csv_tmp=csv_dest.with_suffix('.tmp.gz')
    pd.DataFrame(records).to_csv(csv_tmp,index=False,compression='gzip');csv_tmp.replace(csv_dest)
    rec={'status':'COMPLETE','batch':batch_name,'file':str(dest.relative_to(ROOT)),
         'objects':len({x['object_id'] for x in objects}),'segments':len(objects),'rows':len(records),'object_details':objects,
         'source_url':url,'source_row_group':row_group,'time_kind':'HMJD',
         'utc':datetime.now(timezone.utc).isoformat()}
    append(MANIFEST,rec)
    return rec

def process_partition(rec,old):
    order,pix=int(rec.norder),int(rec.npix);name=f'o{order}_p{pix}'
    folder=CACHE/'ranges'/name;folder.mkdir(parents=True,exist_ok=True)
    prefix=f'{PREFIX}Norder={order}/Dir={pix//10000*10000}/Npix={pix}/'
    lp=folder/'listing.xml'
    get(BASE+'?list-type=2&prefix='+prefix+'&max-keys=100',lp,limit=1024*1024)
    tree=ET.fromstring(lp.read_bytes());ns={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
    if tree.findtext('s:IsTruncated',namespaces=ns)=='true':raise ValueError('PARTITION_LIST_TRUNCATED')
    entries=[(x.findtext('s:Key',namespaces=ns),int(x.findtext('s:Size',namespaces=ns))) for x in tree.findall('s:Contents',ns)]
    needed=old[(old.norder==order)&(old.npix==pix)]
    new=new_targets();targets=pd.concat([needed,new],ignore_index=True) if len(new) else needed
    oids=set(targets.primary_ztf_oid.astype(str)); found=0
    for file_i,(key,size) in enumerate(entries):
        if not key.endswith('.parquet'):continue
        url=BASE+key;remote=RangeFile(url,folder/f'file{file_i}',size)
        pf=pq.ParquetFile(remote,pre_buffer=False)
        (folder/f'metadata_{file_i}.json').write_text(json.dumps({'url':url,'size':size,'schema':str(pf.schema_arrow),'row_groups':pf.metadata.num_row_groups}))
        for rg in range(pf.metadata.num_row_groups):
            batch=f'{name}_f{file_i}_rg{rg}'
            if (CACHE/f'epochs_batch_{batch}.parquet').exists():continue
            ids=pf.read_row_group(rg,columns=['objectid'],use_threads=False)['objectid'].to_numpy()
            match=np.isin(ids,np.fromiter((int(x) for x in oids),dtype=np.int64))
            if not match.any():continue
            group=pf.metadata.row_group(rg)
            chunks=[group.column(i) for i in range(group.num_columns) if group.column(i).path_in_schema.split('.')[0] in COLS]
            starts=[min(x.data_page_offset,x.dictionary_page_offset) if x.dictionary_page_offset is not None else x.data_page_offset for x in chunks]
            a=min(starts);b=max(s+c.total_compressed_size for s,c in zip(starts,chunks))
            # One contiguous range per selected row group amortizes HTTP latency.
            remote.ensure(a,b)
            table=pf.read_row_group(rg,columns=COLS,use_threads=False)
            out=emit(table,targets,batch,url,rg);found+=out['objects']
            print('BATCH',batch,'objects',out['objects'],'epochs',out['rows'],'http_bytes',SPENT,flush=True)
            del table,ids
            if STOP.exists():return found
    append(R/'partition_status.jsonl',{'norder':order,'npix':pix,'status':'COMPLETE','objects':found})
    return found

def main():
    global SPENT,MAX_BYTES
    ap=argparse.ArgumentParser();ap.add_argument('--workers',type=int,default=2);ap.add_argument('--gib',type=float,default=20);ap.add_argument('--partitions',type=int,default=1000);a=ap.parse_args()
    MAX_BYTES=int(a.gib*1024**3)
    if RECEIPTS.exists():SPENT=sum(json.loads(s).get('download_bytes',0) for s in RECEIPTS.read_text(encoding='utf8').splitlines() if s.strip())
    old=pd.read_csv(R/'old_missing_hats_plan.csv',dtype={'primary_ztf_oid':str})
    plan=pd.read_csv(R/'partition_priority.csv').head(a.partitions)
    done=set()
    status=R/'partition_status.jsonl'
    if status.exists():done={(int(x['norder']),int(x['npix'])) for x in map(json.loads,status.read_text(encoding='utf8').splitlines()) if x['status']=='COMPLETE'}
    queue=iter([x for x in plan.itertuples() if (int(x.norder),int(x.npix)) not in done]);active={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        while True:
            while len(active)<a.workers and not STOP.exists() and SPENT<MAX_BYTES:
                item=next(queue,None)
                if item is None:break
                active[pool.submit(process_partition,item,old)]=item
            if not active:break
            finished,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in finished:
                item=active.pop(fut)
                try:print('PARTITION_DONE',item.norder,item.npix,fut.result(),flush=True)
                except Exception as exc:
                    append(status,{'norder':int(item.norder),'npix':int(item.npix),'status':'FAILED','error':repr(exc)})
                    print('PARTITION_FAILED',item.norder,item.npix,repr(exc),flush=True)
                    if 'BUDGET' in str(exc):STOP.write_text('First-batch transfer soft target reached; preserve completed ranges/results.')
    print('HATS_STOPPED',SPENT,flush=True)

if __name__=='__main__':main()
