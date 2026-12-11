import json,hashlib
from pathlib import Path
m=json.load(open('manifest.json'))
for f in m['files']:
 p=Path(f['path']);b=p.read_bytes();assert len(b)==f['bytes'] and hashlib.sha256(b).hexdigest()==f['sha256']
print('MANIFEST_VERIFIED',len(m['files']),m['total_listed_bytes'])
print(Path('manifest.sha256').read_text().strip())
s=json.load(open('SUMMARY.json'))
for f in s['files']:
 print('CCD',f['ccd'],'FLUX',json.dumps(f['negative_flux'],sort_keys=True))
 print('ERRORS',json.dumps(f['error_diagnostics_nonzero'],sort_keys=True))
 for k,v in sorted(f['anomaly_fields'].items()):print('CANDIDATE',k,json.dumps(v,sort_keys=True))
 for k,v in f['flags'].items(): print(k,json.dumps(v['raw_frequencies'],sort_keys=True))
for f in m['files']:
 if f['path'].endswith('_thin.csv'):print('CSV_HASH',f['path'],f['bytes'],f['sha256'])
print('FILES_TOTAL_WITH_MANIFEST',m['total_listed_bytes']+Path('manifest.json').stat().st_size+Path('manifest.sha256').stat().st_size)
