from pathlib import Path
import ast
HERE=Path(__file__).resolve().parent
SRC=HERE.parent/'s18cal_v12_20261016_9b27d4ac'
s=(SRC/'cal_finish.py').read_text(encoding='utf-8')
s=s.replace('from scipy.spatial import Delaunay','from scipy.spatial import Delaunay\nfrom run_budget import checkpoint\ncheckpoint()')
a=s.index('dim_pool=');b=s.index('associations={}',a)
s=s[:a]+'''frozen=json.load((P/'state/CONTROL_SELECTION.json').open())
defs=frozen['controls']
assert len(defs)==120 and [s['control_id'] for s in defs]==list(range(120))
selected=[s['reference_index'] for s in defs if s['role']=='ZEROPOINT']
dims=[s['reference_index'] for s in defs if s['role']=='DIM_CHECK_ONLY']
assert len(selected)==100 and len(dims)==20
for ss in defs:
    r=ref[ss['reference_index']]
    assert r['NUMBER']==ss['reference_number'] and abs(r['XWIN_WORLD']-ss['ra'])<1e-10 and abs(r['YWIN_WORLD']-ss['dec'])<1e-10,'FROZEN_REFERENCE_MISMATCH'
shutil.copyfile(P/'state/CONTROL_SELECTION.json',P/'products/CONTROL_SELECTION.json')
# Astrometric anchor rule reuses the same previously measured reference quality set;
# it does not select or supplement any photometric controls.
''' +s[b:]
a=s.index('counts0=');b=s.index('nf=len(selected)',a);s=s[:a]+s[b:]
a=s.index('# Visual review');b=s.index('# Save actual raw numbers',a)
s=s[:a]+'''review=json.load((P/'state/VISUAL_REVIEW.json').open())
for v,t in enumerate(targets):
    evidence=review['windows'].get(str(v),{})
    t['STAMP_REVIEW']=evidence.get('finding','NOT_REVIEWED')
    t['extraction_status']=states[v]['status'] if v in states else 'NOT_COMPLETED'
    t['seeing_status']=states[v]['seeing']['status'] if v in states else None
    if t['F_raw'] is None:t['IDENTITY_STATUS']='NO_UNIQUE_LOCAL_TARGET' if v in states else 'NOT_COMPLETED'
    elif evidence.get('local_feature_consistent') and associations[v]['registration_status'] in ['REFERENCE','LOCAL_RESIDUAL_SUPPORTED']:
        t['IDENTITY_STATUS']='ACCEPTED_LOCAL'
    if v in states:
        j,d1,d2=nearest(states[v]['catalog'],SEED)
        unique=j is not None and d1<=.8 and d2>max(.8,2*d1)
        r=states[v]['catalog'][j] if unique else {}
    else:r={};d1=None;d2=None
    t.update(candidate_F_raw=r.get('FLUX_AUTO'),candidate_sigma_formal=r.get('FLUXERR_AUTO'),candidate_f_cal_diagnostic=None,candidate_sigma_formal_scaled=None,candidate_sigma_cal_component=None,candidate_FLAGS=r.get('FLAGS'),candidate_number=r.get('NUMBER'),candidate_first_arcsec=d1,candidate_second_arcsec=d2,candidate_MAG_rule_valid=r.get('mag_valid'),candidate_aperture_support=r.get('aperture_support'),candidate_segmentation_clean=r.get('segmentation_clean'),candidate_isolation_pass=r.get('isolation_pass'),candidate_role='SAME_AS_ACCEPTED_RAW' if t['F_raw'] is not None else 'WCS_CANDIDATE_ONLY' if r else 'NONE')
    if r and t['F_raw'] is None:
        t['IDENTITY_STATUS']='UNRESOLVED_LOW_SNR_CENTROID_UNCERTAINTY'
        t['TARGET_TRANSFER_STATUS']='UNSUPPORTED_TARGET_ASSOCIATION'
dump('products/IDENTITY_REVIEW.json',review)

''' +s[b:]
s=s.replace("states[v]['seeing']['status']!='SEEING_MEASURED'", "states[v]['seeing']['status'] not in ['SEEING_MEASURED','SEEING_MEASURED_LOCAL_CELLS']")
s=s.replace("if v not in states:m['CAL_STATUS']='NOT_RUN_PIXEL_READ_QUOTA'", "if v in states and states[v]['status']!='MEASURED' and v!=2:m['CAL_STATUS']=states[v]['status']\n    if v not in states:m['CAL_STATUS']='NOT_COMPLETED'\n    m['failure_reasons']=[]\n    if v!=2:\n        if not counts:m['failure_reasons'].append('COMMON_CONTROLS_OR_FOLDS_BELOW_MINIMUM')\n        for key,lim in [('scatter_mag',.03),('SE_z',.005),('oof_bias_95_upper',.01)]:\n            if m.get(key) is not None and m[key]>lim:m['failure_reasons'].append(key+'>'+str(lim))\n        if m.get('group_medians') is not None and any(abs(x)>.01 for x in m['group_medians']):m['failure_reasons'].append('GROUP_MEDIAN_ABS>0.01')\n        if m['CAL_STATUS'] not in ['PASS_NUMERICAL_CALIBRATION','FAIL_PRECISION_OR_PREDICTION','FAIL_INSUFFICIENT_CONTROLS_OR_FOLDS']:m['failure_reasons'].append(m['CAL_STATUS'])")
s=s.replace("if v==2:t['TARGET_TRANSFER_STATUS']='REFERENCE_NOT_A_TRANSFER_TEST';continue", "if v==2:t['TARGET_TRANSFER_STATUS']='REFERENCE_NOT_A_TRANSFER_TEST';m['TARGET_TRANSFER_STATUS']=t['TARGET_TRANSFER_STATUS'];continue")
s=s.replace("if z is None or t['F_raw'] is None:continue", "if z is None or t['F_raw'] is None:\n        if t['F_raw'] is None:t['TARGET_TRANSFER_STATUS']='UNSUPPORTED_TARGET_ASSOCIATION'\n        m['TARGET_TRANSFER_STATUS']=t['TARGET_TRANSFER_STATUS'];continue")
# Resampling for target response uses the same fixed identity draws, not per-window draws.
s=s.replace("fold=np.array([s['fold'] for s in defs if s['role']=='ZEROPOINT'],int)","fold=np.array([s['fold'] for s in defs if s['role']=='ZEROPOINT'],int)\ncheck_indices=rng.randint(nf,len(defs),size=(1000,len(dims)))")
s=s.replace("sampled=rng.randint(0,len(ids),size=len(ids));xb=X[sampled];yb=[]", "joint_ids=np.r_[indices[bz],check_indices[bz]]\n                sampled=np.array([mapid[int(sid)] for sid in joint_ids if int(sid) in mapid],int);xb=X[sampled];yb=[]\n                if len(sampled)<X.shape[1]:continue")
s=s.replace("# Status is computed from independent requirements; TIME_UNKNOWN does not erase z or f_cal.","""if t['z'] is not None and t['candidate_F_raw'] is not None and t['candidate_MAG_rule_valid']:
        a=10**(.4*t['z']);t['candidate_f_cal_diagnostic']=t['candidate_F_raw']*a;t['candidate_sigma_formal_scaled']=t['candidate_sigma_formal']*a;t['candidate_sigma_cal_component']=.4*math.log(10)*abs(t['candidate_f_cal_diagnostic'])*t['SE_z']
    # Status is computed from independent requirements; TIME_UNKNOWN does not erase z or f_cal.""")
s=s.replace("target_good=t['FLAGS']==0", "target_good=t['FLAGS'] is not None and (int(t['FLAGS'])&255)==0")
# Same-plane detection is not by itself evidence of independently sampled observation epochs.
s=s.replace("summary.update(pixel_read_budget=", "summary.update(final_extractions_completed=sum(st['status']=='MEASURED' for st in states.values()),new_final_extractions=sum(v not in [0,1,2,4] and st['status']=='MEASURED' for v,st in states.items()),reused_final_windows=[0,1,2,4],new_candidate_raw_values=sum(t['candidate_F_raw'] is not None for t in targets),candidate_only_raw_values=sum(t['F_raw'] is None and t['candidate_F_raw'] is not None for t in targets),target_raw_quality_pass=sum(t['F_raw'] is not None and t['target_measurement_quality_pass'] and t['IDENTITY_STATUS']=='ACCEPTED_LOCAL' for t in targets),scientifically_usable_values=sum(t['L1_window'] for t in targets),cumulative_original_pixel_bytes=budget_record['billable_baseline_bytes']+read_record['new_original_pixel_bytes'],pixel_read_budget=")
a=s.index("with (P/'products/RESULT.md')");b=s.index("print('FINAL_SUMMARY'",a)
s=s[:a]+"checkpoint(save=True)\n"+s[b:]
s += "\nnp.save(str(P/'products/JOINT_Z_BOOTSTRAP.npy'),Zboot)\nnp.save(str(P/'products/JOINT_IDENTITY_DRAWS.npy'),indices)\nnp.save(str(P/'products/JOINT_CHECK_DRAWS.npy'),check_indices)\n"
ast.parse(s);(HERE/'cal_finish.py').write_text(s,encoding='utf-8')
stamp=(SRC/'review_stamps.py').read_text(encoding='utf-8')
stamp=stamp.replace("states={v:json.load((P/('state/window_%02d_s2049.json'%v)).open()) for v in range(5)}", "states={v:json.load((P/('state/window_%02d_s2049.json'%v)).open()) for v in range(21) if (P/('state/window_%02d_s2049.json'%v)).exists()}")
stamp=stamp.replace("fig,axes=plt.subplots(1,5,figsize=(15,4),layout='constrained')", "fig,axes=plt.subplots(3,7,figsize=(21,11),layout='constrained')")
stamp=stamp.replace('for v,ax in enumerate(axes):','for v,ax in enumerate(axes.flat):\n    if v not in states:ax.set_title("var%d NOT_COMPLETED"%v);ax.axis("off");continue')
stamp=stamp.replace("fig.savefig(str(P/'products/TARGET_STAMP_REVIEW.png'),dpi=130);plt.close(fig)", "fig.savefig(str(P/'products/TARGET_STAMP_REVIEW.png'),dpi=130);plt.close(fig)")
(HERE/'review_stamps.py').write_text(stamp,encoding='utf-8')
print('FROZEN_FINISH_BUILT')
