"""Pure request builders for the parent download controller; no requests executed.

Metadata checked 2026-10-17 against official TAP_SCHEMA. Caller owns every
response byte, timeout, retry, global budget and the 90-minute collection stop.
"""
import io
import numpy as np
from astropy.table import Table

TAP_URL='https://irsa.ipac.caltech.edu/TAP/sync'
LC_URL='https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves'

def tap_request(candidates,radius_arcsec=1.0,maxrec=50000):
    """Return (url, data, files) suitable for requests.post(..., stream=True).

    candidates: iterable of dicts with object_rowid, ra_deg, dec_deg.
    About 300--1000 positions per request is a starting batch size, not a
    demonstrated throughput claim. No measurement rows are obtained here.
    """
    rows=list(candidates)
    # IRSA upload parser rejects VOTable unicodeChar. This is our small local
    # SQLite integer row key, never a Gaia/SDSS astronomical catalogue ID.
    table=Table({'target_id':np.asarray([int(r['object_rowid']) for r in rows],dtype=np.int64),
                 'ra':np.asarray([float(r['ra_deg']) for r in rows]),
                 'dec':np.asarray([float(r['dec_deg']) for r in rows])})
    memory=io.BytesIO();table.write(memory,format='votable')
    radius=float(radius_arcsec)/3600.0
    query=f'''SELECT t.target_id,z.oid,z.ra,z.dec,z.filtercode,z.fid,z.field,z.ccdid,z.qid,z.nobs,z.nobsrel,z.ngoodobsrel,z.medianmag,z.medmagerr
FROM TAP_UPLOAD.targets AS t, ztf_objects_dr24 AS z
WHERE CONTAINS(POINT(z.ra,z.dec),CIRCLE(t.ra,t.dec,{radius:.16g}))=1'''
    data={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv','MAXREC':str(maxrec),
          'UPLOAD':'targets,param:table','QUERY':query}
    files={'table':('targets.vot',memory.getvalue(),'application/x-votable+xml')}
    return TAP_URL,data,files

def lc_params(oids,bad_catflags_mask=32768,time_range=None):
    """Repeated ID parameters are documented; no POS or BAND with ID.

    Filter/fid selection is done before this call using TAP metadata.
    Sequential batches of 20--100 IDs keep URL and payloads manageable;
    tune only against observed request latency and remaining byte allowance.
    """
    params=[('ID',str(oid)) for oid in dict.fromkeys(oids)]
    params.extend([('COLLECTION','ztf_dr24'),('FORMAT','CSV'),
                   ('BAD_CATFLAGS_MASK',str(bad_catflags_mask))])
    if time_range is not None:params.append(('TIME',str(time_range)))
    return params

def or_cone_query(candidates,radius_arcsec=1.0):
    """Fallback for an upload rejection, deliberately no automatic fallback.

    Returned coordinates must be locally rematched to the supplied target
    coordinates; overlapping cones may produce duplicate candidates.
    """
    radius=float(radius_arcsec)/3600.0
    terms=[f'CONTAINS(POINT(ra,dec),CIRCLE({float(r["ra_deg"]):.12f},{float(r["dec_deg"]):.12f},{radius:.16g}))=1' for r in candidates]
    return 'SELECT oid,ra,dec,filtercode,fid,field,ccdid,qid,nobs,nobsrel,ngoodobsrel,medianmag,medmagerr FROM ztf_objects_dr24 WHERE ('+' OR '.join(terms)+')'
