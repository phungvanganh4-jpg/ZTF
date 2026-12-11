from pathlib import Path
import requests,json
out=Path(__file__).resolve().parent
q="SELECT table_name,description FROM TAP_SCHEMA.tables WHERE table_name LIKE '%ztf%'"
r=requests.get('https://irsa.ipac.caltech.edu/TAP/sync',params={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv','QUERY':q},timeout=45)
print(r.status_code, r.text[:20000])
if r.ok:(out/'irsa_tap_ztf_table_metadata.csv').write_bytes(r.content)
q="SELECT column_name,description,datatype FROM TAP_SCHEMA.columns WHERE table_name='ztf_objects_dr24'"
r=requests.get('https://irsa.ipac.caltech.edu/TAP/sync',params={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv','QUERY':q},timeout=45)
print(r.status_code,r.text[:20000])
if r.ok:(out/'irsa_tap_ztf_columns_metadata.csv').write_bytes(r.content)
r=requests.get('https://irsa.ipac.caltech.edu/ibe/queries.html',timeout=45)
if r.ok:(out/'irsa_tap_official_doc.html').write_bytes(r.content)
