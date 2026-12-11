"""Retain real candidate values without changing any calibration/identity gate."""
from cal_core import *
rows=json.load((P/'products/SOURCE18_CALIBRATED.json').open())
summary=json.load((P/'products/RESULT.json').open())
review=json.load((P/'products/TARGET_STAMP_REVIEW.json').open())
for t in rows:
    v=t['window_var']
    t.update(candidate_F_raw=None,candidate_sigma_formal=None,candidate_f_cal_diagnostic=None,candidate_sigma_formal_scaled=None,candidate_sigma_cal_component=None,candidate_FLAGS=None,candidate_number=None,candidate_role='NONE')
    if v>=5:continue
    ev=review[v]
    if not ev['unique_seed_candidate']:continue
    st=json.load((P/('state/window_%02d_s2049.json'%v)).open())
    r=next(r for r in st['catalog'] if r['NUMBER']==ev['number'])
    t.update(candidate_F_raw=r['FLUX_AUTO'],candidate_sigma_formal=r['FLUXERR_AUTO'],candidate_FLAGS=r['FLAGS'],candidate_number=r['NUMBER'],candidate_role='SAME_AS_ACCEPTED_RAW' if t['F_raw'] is not None else 'WCS_AND_VISUAL_CANDIDATE_ONLY_OUTSIDE_CONTROL_RESIDUAL_RADIUS')
    if t['F_raw'] is None:
        t['IDENTITY_STATUS']='UNRESOLVED_LOW_SNR_CENTROID_UNCERTAINTY'
        t['TARGET_TRANSFER_STATUS']='UNSUPPORTED_TARGET_ASSOCIATION'
    if t['z'] is not None and r['mag_valid']:
        a=10**(.4*t['z']);t['candidate_f_cal_diagnostic']=r['FLUX_AUTO']*a;t['candidate_sigma_formal_scaled']=r['FLUXERR_AUTO']*a;t['candidate_sigma_cal_component']=.4*math.log(10)*abs(r['FLUX_AUTO']*a)*t['SE_z']
for name in ['SOURCE18_CALIBRATED.json','SOURCE18_CALIBRATED.csv','RESULT.json','RESULT.md']:
    src=P/'products'/name;shutil.copyfile(src,P/'products'/('PRE_CANDIDATE_RETENTION_'+name))
with (P/'products/SOURCE18_CALIBRATED.json').open('w',encoding='utf-8') as f:json.dump(clean(rows),f,indent=2,ensure_ascii=False)
with (P/'products/SOURCE18_CALIBRATED.csv').open('w',newline='',encoding='utf-8') as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader()
    for r in rows:writer.writerow(clean(r))
summary['new_candidate_raw_values']=sum(r['candidate_F_raw'] is not None for r in rows)
summary['candidate_only_raw_values']=sum(r['F_raw'] is None and r['candidate_F_raw'] is not None for r in rows)
summary['candidate_only_corrected_diagnostic_values']=sum(r['f_cal'] is None and r['candidate_f_cal_diagnostic'] is not None for r in rows)
with (P/'products/RESULT.json').open('w') as f:json.dump(clean(summary),f,indent=2)
with (P/'products/RESULT.md').open('a',encoding='utf-8') as f:
    f.write('\n另保留4个真实WCS候选原始值，其中var1、var4在图上孤立且候选唯一，但超出由亮控制星决定的定位残差半径；低S/N目标的完整位置误差未验证。因此不降低关联门槛，F_raw/f_cal资格列仍保持原判定，另以candidate_*列保留实际测量及var4候选校正诊断值。图中候选空心符号不代表科学资格通过。联合bootstrap与留星统计未重算。\n')
print('CANDIDATE_VALUES_RETAINED',summary['new_candidate_raw_values'],'CANDIDATE_ONLY',summary['candidate_only_raw_values'],'CANDIDATE_CORRECTIONS',summary['candidate_only_corrected_diagnostic_values'],flush=True)
