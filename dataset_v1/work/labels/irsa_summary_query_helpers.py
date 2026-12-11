"""Build bounded queries for actual published DR24 lightcurve summaries.

No network requests and no label-derived predictors. All names below were
obtained from IRSA TAP_SCHEMA.columns for ztf_objects_dr24 on 2026-10-17.
The main agent owns downloads and byte accounting.
"""
import re
TAP_URL='https://irsa.ipac.caltech.edu/TAP/sync'

IDENTITY_COLUMNS=['oid','ra','dec','field','ccdid','qid','fid','filtercode']
COUNT_COLUMNS=['nobs','nobsrel','ngoodobs','ngoodobsrel']
SUMMARY_COLUMNS=['meanmag','medianmag','magrms','medianabsdev','medmagerr',
                 'chisq','weightedmeanmag','weightedmagrms','minmag','maxmag',
                 'percentiles_05','percentiles_10','percentiles_25',
                 'percentiles_75','percentiles_90','percentiles_95',
                 'skewness','smallkurtosis','vonneumannratio','stetsonj',
                 'stetsonk','lineartrend','maxslope']
ALL_COLUMNS=IDENTITY_COLUMNS+COUNT_COLUMNS+SUMMARY_COLUMNS

def summary_tap_request(oids,maxrec=None):
    values=list(dict.fromkeys(str(x).strip() for x in oids))
    if not values:raise ValueError('No OIDs supplied')
    if len(values)>1000:raise ValueError('Use bounded batches of <=1000 OIDs')
    if any(not re.fullmatch(r'[0-9]{1,19}',x) for x in values):
        raise ValueError('OID must be preserved integer text, never floating/scientific notation')
    query='SELECT '+','.join(ALL_COLUMNS)+' FROM ztf_objects_dr24 WHERE oid IN ('+','.join(values)+')'
    data={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv',
          'MAXREC':str(maxrec or (len(values)+1)),'QUERY':query}
    return TAP_URL,data

def coordinate_summary_query(existing_query):
    """Alternative only: append stats to an already-generated TAP upload query.

    Prefer oid IN batches from metadata already downloaded, to avoid repeating
    the spatial match. The caller still must send the original upload file.
    """
    select_tail=', '+','.join('z.'+c for c in SUMMARY_COLUMNS)
    marker='\nFROM TAP_UPLOAD.targets'
    if marker not in existing_query:raise ValueError('Unexpected upload query form')
    return existing_query.replace(marker,select_tail+marker,1)
