import json,pathlib
r=pathlib.Path('dataset_v2/work/acquisition');ls=[]
for s in (r/'http_receipts.jsonl').read_text().splitlines():ls.append(json.loads(s))
print('prototype logged',len(ls),sum(x['bytes'] for x in ls))
for n in ['list.xml','footer.bin']:print(n,(r/n).stat().st_size)
print('HATS',sum(json.loads(s).get('download_bytes',0) for s in (r/'hats_http.jsonl').read_text().splitlines()))
