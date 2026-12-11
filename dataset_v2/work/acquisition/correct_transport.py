import json,re,pathlib
r=pathlib.Path('dataset_v2/work/acquisition');fix=[]
for line in (r/'hats_http.jsonl').read_text(encoding='utf8').splitlines():
 x=json.loads(line);m=re.search(r'IncompleteRead\((\d+) bytes read, (\d+) more expected',x.get('error',''))
 if not m:continue
 read,remaining=map(int,m.groups());expected=x['range_end_exclusive']-x['range_start']-x.get('resume_bytes',0)
 if read+remaining==expected and read>x['download_bytes']:
  fix.append({'url':x['url'],'utc':x['utc'],'range_start':x['range_start'],'range_end_exclusive':x['range_end_exclusive'],'logged_yielded_body_bytes':x['download_bytes'],'underlying_http_body_bytes_read':read,'additional_received_body_bytes':read-x['download_bytes'],'evidence':x['error']})
o={'purpose':'Preserve original receipts; add explicitly observed bytes buffered by urllib3 before an IncompleteRead failure and not yielded to the 1MiB disk writer.','additional_received_body_bytes':sum(x['additional_received_body_bytes'] for x in fix),'corrections':fix,'historical_H':'UNKNOWN'}
(r/'TRANSFER_CORRECTIONS.json').write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(o,ensure_ascii=False))
