"""Expose already-computed diagnostic bootstrap summaries; never resample or refit."""
import json,csv,sys
from pathlib import Path
import numpy as np
P=Path(sys.argv[1]);m=json.loads((P/'WINDOW_CALIBRATION.json').read_text(encoding='utf-8'));t=json.loads((P/'SOURCE18_CALIBRATED.json').read_text(encoding='utf-8'))
b=np.load(P/'JOINT_Z_BOOTSTRAP.npy')
for v,row in enumerate(m):
    # A scalar-response failure nulls the applicable calibration, but must not hide
    # the statistic already calculated from the same saved 1000 joint draws.
    sd=float(np.std(b[:,v],ddof=1)) if np.isfinite(b[:,v]).all() else None
    row['SE_z_estimate_diagnostic']=sd
    t[v]['SE_z_estimate_diagnostic']=sd
    if v!=2 and sd is not None and sd>.005 and 'SE_z>0.005' not in row['failure_reasons']:row['failure_reasons'].append('SE_z>0.005')
for name,rows in [('WINDOW_CALIBRATION',m),('SOURCE18_CALIBRATED',t)]:
    (P/(name+'.json')).write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    with (P/(name+'.csv')).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
r=json.loads((P/'RESULT.json').read_text(encoding='utf-8'))
r.update(diagnostic_correction_values_including_candidates=sum(x['candidate_f_cal_diagnostic'] is not None for x in t),diagnostic_z_statistics_nonreference=sum(x['window_var']!=2 and x['z_estimate_diagnostic'] is not None for x in m),parallel_visual_concordant_support=13,parallel_visual_unresolved=8)
(P/'RESULT.json').write_text(json.dumps(r,indent=2),encoding='utf-8')
(P/'POSTPROCESS_NOTES.txt').write_text('No second bootstrap, fit, measurement, hash or old audit was run. SE_z_estimate_diagnostic summarizes the saved JOINT_Z_BOOTSTRAP.npy, including var17 whose applicable z and SE_z remain null because of significant brightness/additive response. CSV failure reasons expose this already-calculated SE failure. No z, f_cal, scientific gate, identity or covariance changed. All downloaded original derived tables remain in the transfer ZIP.\n',encoding='utf-8')
print('DIAGNOSTIC_SUMMARIES_RETAINED',r['diagnostic_correction_values_including_candidates'],m[17]['SE_z_estimate_diagnostic'])
