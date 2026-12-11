"""Reader for an already verified local thin package, not a network downloader.
The complete server DATA_CONTRACT.json is required, not the local reference view.
"""
import json
from pathlib import Path
import numpy as np

def chunks(package_directory,file_id,chunk_rows=4096):
    assert 1<=chunk_rows<=4096
    root=Path(package_directory)
    c=json.loads((root/'DATA_CONTRACT.json').read_text(encoding='utf-8'))
    assert 'files' in c,'Complete accepted server contract required'
    entry=c['files'][file_id]; assert entry['file_id']==file_id
    dtype=np.dtype([tuple(x) for x in entry['dtype']])
    stem='thin_%02d'%file_id
    specs={'raw':(dtype,1),'derived':(np.dtype('<f8'),48),'valid':(np.dtype('u1'),48),'reason':(np.dtype('<u2'),48)}
    files={}
    try:
        for key,(dt,width) in specs.items():
            p=root/(stem+'.'+key)
            assert p.stat().st_size==entry['rows']*dt.itemsize*width
            files[key]=p.open('rb')
        for start in range(0,entry['rows'],chunk_rows):
            count=min(chunk_rows,entry['rows']-start); result={'file_id':file_id,'source_path':entry['path'],'hdu':1,'row_start':start,'canonical_source_id':None,'label':'UNLABELED'}
            for key,(dt,width) in specs.items():
                values=np.frombuffer(files[key].read(count*dt.itemsize*width),dtype=dt)
                assert len(values)==count*width
                result[key]=values if key=='raw' else values.reshape(count,width)
            # finite validity is not physical validity, nor supervised-training permission.
            result['physical_validity']='UNKNOWN'; result['training_enabled']=False
            yield result
    finally:
        for f in files.values(): f.close()
