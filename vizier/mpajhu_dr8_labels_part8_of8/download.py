import urllib.request,urllib.parse,csv,io,time,gzip,json,pathlib,collections
P=pathlib.Path(__file__).parent
endpoint='https://skyserver.sdss.org/dr17/SkyServerWS/SearchTools/SqlSearch'
cols='s.specObjID,s.bestObjID,s.ra,s.dec,s.z,s.sciencePrimary,i.reliable,e.bptclass,l.h_alpha_flux,l.h_alpha_flux_err,l.h_beta_flux,l.h_beta_flux_err,l.oiii_5007_flux,l.oiii_5007_flux_err,l.nii_6584_flux,l.nii_6584_flux_err'
join=' from galSpecInfo i join galSpecExtra e on i.specObjID=e.specObjID join galSpecLine l on i.specObjID=l.specObjID join SpecObjAll s on i.specObjID=s.specObjID'
last=0; total=0; counts=collections.Counter(); reliable=collections.Counter(); header=None
with gzip.open(P/'mpajhu_dr8_via_dr17.csv.gz','wt',newline='') as f:
 w=csv.writer(f)
 while True:
  query='select top 50000 '+cols+join+(' where i.specObjID>'+str(last) if last else '')+' order by i.specObjID'
  if last==0 and (P/'test.csv').exists(): raw=(P/'test.csv').read_text()
  else:
   for attempt in range(4):
    try:
     url=endpoint+'?'+urllib.parse.urlencode({'cmd':query,'format':'csv'})
     raw=urllib.request.urlopen(url,timeout=180).read().decode('utf-8-sig')
     if not raw.startswith('#Table1\n') or 'specObjID' not in raw[:300]: raise ValueError(raw[:500])
     break
    except Exception as e:
     print('retry',attempt,str(e),flush=True)
     if attempt==3: raise
     time.sleep(5*(attempt+1))
  rows=list(csv.reader(io.StringIO(raw))); assert rows[0]==['#Table1']; h=rows[1]; data=rows[2:]
  if header is None: header=h; w.writerow(h)
  assert header==h
  for r in data:
   assert len(r)==len(header),(r,header)
   sid=int(r[0]); assert sid>last,(sid,last); last=sid
   assert 0<=float(r[2])<360 and -90<=float(r[3])<=90
   counts[r[7]]+=1; reliable[r[6]]+=1
  w.writerows(data); total+=len(data); f.flush()
  print('downloaded',total,'last',last,flush=True)
  if len(data)<50000: break
assert total==1460548,total
(P/'validation.json').write_text(json.dumps({'rows':total,'expected_join_count':1460548,'bptclass_counts':counts,'reliable_counts':reliable,'unique_sorted_specObjID':True,'coordinates_range_valid':True,'sql_endpoint':endpoint,'sql_query': 'select '+cols+join},indent=2))
print('COMPLETE',total,flush=True)
