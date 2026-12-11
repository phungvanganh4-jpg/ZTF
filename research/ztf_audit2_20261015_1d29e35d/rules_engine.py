"""Execute cleaning_rules_v1.json on an already extracted numeric record.
No source reading, calibration, matching, deletion, imputation, or training.
"""
import copy, math, json
def apply_rules(record, rules):
    raw=copy.deepcopy(record)
    view={}; reasons=[]; numeric={}
    for rule in rules['fields']:
        key=rule['output_column']; value=raw.get(key)
        valid=isinstance(value,(float,int)) and not isinstance(value,bool) and math.isfinite(value)
        local=[]
        if not valid: local.append('MISSING_OR_NONFINITE')
        elif rule['kind']=='magnitude' and value==99: local.append('MAG_99_CANDIDATE_SENTINEL'); valid=False
        elif rule['kind']=='magnitude_error' and (value==99 or value<0): local.append('MAGERR_SENTINEL_OR_NEGATIVE'); valid=False
        elif rule['kind']=='positive_error' and value<=0: local.append('NONPOSITIVE_UNCERTAINTY'); valid=False
        elif rule['kind']=='positive_shape' and value<=0: local.append('NONPOSITIVE_SHAPE'); valid=False
        elif rule['kind']=='snr' and abs(value)>=1e20: local.append('EXTREME_SNR_REVIEW'); valid=False
        elif rule['kind']=='flag':
            if value<0 or int(value)!=value: local.append('INVALID_FLAG_REPRESENTATION'); valid=False
            elif int(value)!=0: local.append('FLAG_BITS_PRESENT_MEANING_NOT_LINKED')
        if rule['kind']=='flux' and valid and value<0: local.append('NEGATIVE_FLUX_KEEP_RAW')
        view[key]=value if valid else None
        numeric[key]=valid
        reasons.extend(key+':'+x for x in local)
    if raw.get('FLUX_PSF')==0 and raw.get('FLUXERR_PSF')==0:
        reasons.append('PSF:ZERO_FLUX_AND_ERROR_UNAVAILABLE_CANDIDATE')
        view['FLUX_PSF']=None; numeric['FLUX_PSF']=False
    flags={}
    for key in ['FLAGS','FLAGS_WEIGHT']:
        v=raw.get(key)
        flags[key]=None if not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 or int(v)!=v else [i for i in range(16) if int(v)&(1<<i)]
    return dict(raw=raw,numerically_screened_measurement_view=view,numeric_valid=numeric,quality_reason=reasons,flag_bits=flags,valid_for_raw_storage=True,valid_for_scientific_measurement='UNKNOWN',valid_for_crossmatch=False,valid_for_supervised_training=False,label='UNLABELED',canonical_id=None)

def selftest(rules):
    r={f['output_column']:1. for f in rules['fields']}
    r.update(MAG_PSF=99.,MAGERR_PSF=99.,FLUX_PSF=0.,FLUXERR_PSF=0.,FLUX_AUTO=-3.,ERRTHETAWIN_IMAGE=-42.,FLAGS=17,FLAGS_WEIGHT=None,SNR_WIN=1e30,CLASS_STAR=.99)
    before=copy.deepcopy(r); o=apply_rules(r,rules)
    assert r==before and o['raw']==before
    assert o['numerically_screened_measurement_view']['MAG_PSF'] is None
    assert o['numerically_screened_measurement_view']['FLUX_AUTO']==-3.
    assert o['numerically_screened_measurement_view']['ERRTHETAWIN_IMAGE']==-42.
    assert o['numeric_valid']['FLUX_AUTO'] and not o['numeric_valid']['FLUX_PSF']
    assert o['flag_bits']['FLAGS']==[0,4] and o['flag_bits']['FLAGS_WEIGHT'] is None
    assert o['label']=='UNLABELED' and not o['valid_for_supervised_training']
    assert not any('ERRTHETAWIN_IMAGE' in s for s in o['quality_reason'])
    return {'status':'PASS','cases':['raw immutable','99 excluded from measurement view','PSF failure stays local','negative flux retained','negative angle retained','bitwise flag decode','unknown flags preserved','CLASS_STAR never truth','identity and training disabled']}

if __name__=='__main__':
    import sys
    with open(sys.argv[1]) as f: rules=json.load(f)
    print(json.dumps(selftest(rules),ensure_ascii=False))
