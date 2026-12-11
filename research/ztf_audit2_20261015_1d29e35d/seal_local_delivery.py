"""Resume the local seal after correcting two transcribed range byte counts.
Does not touch any server file or reread any original scientific data.
"""
import pathlib,json,csv,hashlib,datetime,zipfile,ast
from rules_engine import selftest
B=pathlib.Path(__file__).resolve().parent
def load(n):return json.loads((B/n).read_text(encoding='utf-8'))
def js(n,o):
    with (B/n).open('x',encoding='utf-8') as f:json.dump(o,f,ensure_ascii=False,indent=2,allow_nan=False)
def txt(n,s):
    with (B/n).open('x',encoding='utf-8',newline='') as f:f.write(s)
obs=load('observed_summary.json');headers=obs['headers'];samples=obs['samples']
js('LOCAL_SUMMARY_CORRECTION.json',dict(reason='Pre-delivery total-range invariant caught two screenshot transcription errors',corrections=[{'header_index':1,'before':3102528,'after':3110528},{'header_index':18,'before':3104000,'after':3110400}],verification='Recomputed full-row/page-rounded ranges from verified NAXIS2/NAXIS1/header length; corrected sum equals server-measured 24871424. No server changes.'))
for s in samples:
    h=headers[s['header_index']];n=h['rows'];width=h['row_width'];size=17280+((n*width+2879)//2880)*2880
    ranges=[[0,20480]]+[[((17280+a*width)//4096)*4096,min(size,((17280+b*width+4095)//4096)*4096)] for a,b in s['windows']]
    merged=[]
    for a,b in sorted(ranges):
        if merged and a<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],b)
        else:merged.append([a,b])
    assert sum(b-a for a,b in merged)==s['conservative_range_bytes']
source=(B/'create_local_delivery.py').read_text(encoding='utf-8')
marker='# Validate task-package input hashes and executable contracts before sealing local deliverables.'
assert source.count(marker)==1
exec(compile(source.split(marker,1)[1],str(B/'create_local_delivery.py')+' (seal only)','exec'))
