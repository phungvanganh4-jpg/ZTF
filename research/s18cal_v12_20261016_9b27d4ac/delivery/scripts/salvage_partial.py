from cal_pipeline import *
v=3;level=2049;key='v03_s2049';name=key+'_pilot'
dest=P/'state/window_03_s2049.json'
assert not dest.exists()
inf=json.load((P/('state/'+key+'_region.json')).open())
command=json.load((P/('state/'+name+'_command.json')).open())
assert command['returncode']==0
cat=catread(P/('catalogs/'+name+'.fits'))
cat=enrich(v,level,name,cat,inf)
for r in cat:r['zero_quality']=False;r['check_quality']=False
failures=json.load((P/'state/window_failures.json').open())
reason=next(e['error'] for e in failures if e['var']==v)
# The timeout record preserves the actual seeing supplied to the failed run.
# The sample/interval evidence was not persisted before that timeout, so it is
# not promoted to a qualified seeing determination and CLASS_STAR stays absent.
import re
match=re.search("'\\-SEEING_FWHM', '([0-9.]+)'",reason)
see={'status':'SEEING_EVIDENCE_INCOMPLETE_FINAL_EXTRACTION_TIMEOUT','seeing_arcsec':float(match.group(1)) if match else None,'n':None,'ci95':[None,None],'samples':[],'source':'actual failed command; full sample evidence not persisted','reason':reason}
out={'var':v,'scale':level,'name':name,'region':inf,'seeing':see,'catalog':cat,'n_zero_candidates':0,'n_dim_candidates':0,'status':'PILOT_RAW_RECOVERED_FINAL_EXTRACTION_TIMEOUT','raw_photometry_configuration':'Same AUTO/GLOBAL/background grid; pilot omitted CLASS_STAR; no incomplete final catalog used'}
dump('state/window_03_s2049.json',out)
print('SALVAGED_PILOT_RAW',len(cat),'FINAL_CLASSIFIER_UNAVAILABLE',flush=True)
