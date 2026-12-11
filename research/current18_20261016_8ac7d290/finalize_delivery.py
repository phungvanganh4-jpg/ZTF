"""Summarize and present the completed local measurements; no remeasurement."""
import os, json, csv, math, time, resource
from pathlib import Path
P=Path('REDACTED_LOCAL_PATH/ztf_current18_20261016_8ac7d290')
for k,sub in [('TMPDIR','tmp'),('XDG_CONFIG_HOME','config'),('XDG_CACHE_HOME','cache'),('MPLCONFIGDIR','config')]:
    os.environ[k]=str(P/sub)
import numpy as np
from astropy.io import fits
from scipy.spatial import cKDTree
from astropy.config import set_temp_config, set_temp_cache
c=set_temp_config(str(P/'config'),delete=False);c.__enter__()
d=set_temp_cache(str(P/'cache'),delete=False);d.__enter__()
t0=time.monotonic()
t=json.load((P/'products/TARGET18_VALUES.json').open())
ex=json.load((P/'target_exclusions.json').open())
meta=json.load((P/'products/MEASUREMENT_INPUTS.json').open())
ref=fits.getdata(str(P/'catalogs/window_02.auto.fits'),1)
cosdec=math.cos(math.radians(51.06927109844103))
pos=np.c_[ref['XWIN_WORLD']*cosdec,ref['YWIN_WORLD']]*3600
nn=cKDTree(pos).query(pos,k=2)[0][:,1]
def base_gate(a):
    return (np.isfinite(a['MAG_AUTO'])&(a['MAG_AUTO']<=50)&np.isfinite(a['FLUX_AUTO'])&(a['FLUX_AUTO']>0)&np.isfinite(a['FLUXERR_AUTO'])&(a['FLUXERR_AUTO']>0)&(a['FLUX_AUTO']/a['FLUXERR_AUTO']>20)&(a['SNR_WIN']>20)&(a['CLASS_STAR']>=.7)&((a['FLAGS'].astype(int)&255)==0))
base=base_gate(ref)
definitions=[]
for i in np.flatnonzero(base):
    r=ref[i]
    radius=max(3.5,2.5*float(r['KRON_RADIUS'])*float(r['A_IMAGE']))*meta['cropinfo']['2']['pixel_scale_arcsec']
    dist=min(math.hypot((r['XWIN_WORLD']-e['ra'])*cosdec,r['YWIN_WORLD']-e['dec'])*3600 for e in ex)
    if dist < max(10.,2*radius):continue
    definitions.append({'candidate_id':len(definitions),'reference_number':int(r['NUMBER']),'ra':float(r['XWIN_WORLD']),'dec':float(r['YWIN_WORLD']),'nearest_detection_arcsec':float(nn[i]),'support_radius_arcsec':radius,'isolation_gate':bool(nn[i]>=2*radius),'status':'REJECTED_OR_UNVERIFIED_CONTROL_NOT_USED_FOR_CALIBRATION'})
rows=[]
for v in range(21):
    a=fits.getdata(str(P/('catalogs/window_%02d.auto.fits'%v)),1)
    for s in definitions:
        dist=np.hypot((a['XWIN_WORLD']-s['ra'])*cosdec,a['YWIN_WORLD']-s['dec'])*3600
        ids=np.flatnonzero(np.isfinite(dist)&(dist<=.8))
        r=a[ids[0]] if len(ids)==1 else None
        rows.append({'candidate_id':s['candidate_id'],'reference_number':s['reference_number'],'window_var':v,'flux_auto':float(r['FLUX_AUTO']) if r is not None else None,'fluxerr_auto_formal':float(r['FLUXERR_AUTO']) if r is not None else None,'mag_auto_raw_zp0':float(r['MAG_AUTO']) if r is not None else None,'flags_bitmask':int(r['FLAGS']) if r is not None else None,'class_star_quality_only':float(r['CLASS_STAR']) if r is not None else None,'snr_win':float(r['SNR_WIN']) if r is not None else None,'candidate_count_0p8arcsec':len(ids),'accepted_calibrator':False,'status':s['status']})
with (P/'products/CONTROL_CANDIDATE_VALUES.csv').open('x',newline='') as f:
    fields=list(rows[0]) if rows else ['candidate_id','window_var','accepted_calibrator','status']
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
quality={'reference_detected':len(ref),'mag_pass':int(np.sum(np.isfinite(ref['MAG_AUTO'])&(ref['MAG_AUTO']<=50))),'positive_flux_snr_gt20':int(np.sum((ref['FLUX_AUTO']>0)&(ref['FLUXERR_AUTO']>0)&(ref['FLUX_AUTO']/ref['FLUXERR_AUTO']>20))),'snr_and_class_pass':int(np.sum((ref['FLUX_AUTO']/ref['FLUXERR_AUTO']>20)&(ref['SNR_WIN']>20)&(ref['CLASS_STAR']>=.7))),'basic_gate_pass_before_isolation_and_footprint':int(base.sum()),'after_target_neighbour_exclusions':len(definitions),'accepted_controls':0,'minimum_required':30,'reference_seeing_config_arcsec':1.2,'seeing_value_unvalidated':True,'definitions':definitions}
with (P/'products/CONTROL_GATE_COUNTS.json').open('x') as f:json.dump(quality,f,indent=2)
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42})
fig,ax=plt.subplots(figsize=(10,5.7),layout='constrained')
groups=[('No listed flag; valid weight support','#225c86','o',lambda r:r['flags_bitmask']==0 and r['aperture_support_box_all_valid']),('Flagged / incomplete support; diagnostic only','#bd633b','D',lambda r: r['flags_bitmask']!=0 or not r['aperture_support_box_all_valid'])]
for label,col,marker,test in groups:
    rr=[r for r in t if r['flux_auto_raw'] is not None and r['mag_rule_valid'] and test(r)]
    if rr:ax.errorbar([r['window_var'] for r in rr],[r['flux_auto_raw'] for r in rr],yerr=[r['fluxerr_auto_formal'] for r in rr],fmt=marker,color=col,ecolor=col,ms=6,capsize=3,label=label)
missing=[r['window_var'] for r in t if r['flux_auto_raw'] is None]
ax.plot(missing,[.035]*len(missing),'x',color='#a34444',ms=8,transform=ax.get_xaxis_transform(),label='No unique candidate (no value substituted)')
ax.axhline(0,color='.75',lw=.7)
ax.set_xticks(range(21));ax.set_xlim(-.5,20.5);ax.grid(axis='y',alpha=.2)
ax.set_xlabel('Fixed window index — actual observation times are UNKNOWN')
ax.set_ylabel('New AUTO flux (instrumental image units)')
ax.set_title('Source 18 candidate: 20 measured values / 21 fixed windows\nDIAGNOSTIC ONLY — no relative calibration; error bars are formal only',loc='left',fontsize=12)
ax.legend(loc='best',fontsize=8)
fig.savefig(str(P/'products/TARGET18_DIAGNOSTIC.png'),dpi=180)
fig.savefig(str(P/'products/TARGET18_DIAGNOSTIC.pdf'));plt.close(fig)
result=json.load((P/'products/RESULT.json').open())
delivery={'target_csv_rows':len(t),'target_measured':sum(r['flux_auto_raw'] is not None for r in t),'target_mag_valid':sum(r['mag_rule_valid'] for r in t),'missing_windows':missing,'flagged_windows':[r['window_var'] for r in t if r['flags_bitmask'] not in (0,None)],'valid_support_windows':sum(r['aperture_support_box_all_valid'] is True for r in t),'diagnostic_control_candidates':len(definitions),'control_candidate_measured_rows':sum(r['flux_auto'] is not None for r in rows),'accepted_controls':0,'relative_offsets_estimated':0,'verified_actual_time_windows':0,'scientific_use':'NO: diagnostic image measurements only, no scientific light curve qualification','plot':'TARGET18_DIAGNOSTIC.png','csv':'TARGET18_VALUES.csv','no_scientific_method_change':True,'original_files_written':False,'new_download_bytes':0,'H':'UNKNOWN','resource_history':{'history_retained_no_reset':True,'historical_reserved_cpu_s':650,'historical_reserved_wall_s':1125,'historical_read_upper_bytes':23621559,'preceding_raw_exposure_attempt_reserved_cpu_s':150,'preceding_raw_exposure_attempt_reserved_wall_s':230,'existing_image_measurement_actual':result,'this_cached_finalize_wall_s':time.monotonic()-t0,'current_step_cpu_cap_s':30,'current_step_wall_cap_s':45}}
with (P/'products/DELIVERY.json').open('x') as f:json.dump(delivery,f,indent=2)
text='18号源现有星图局部测量\n\n交付：TARGET18_DIAGNOSTIC.png 与 TARGET18_VALUES.csv（21行，20个实测点，var0无唯一检出，保留为空）。\n科学使用：目前只能作诊断测量，不能作为科学光变。实际观测时间未知，相对校准未成立，身份和总误差仍未认证。\n21份输入均是现有SWarp叠加图，DATE为2026-02-14生成时间，不是观测时间；计划JD单列且不能当实际历元。\n沿用AUTO方法与原始MAG>50规则；本次20个目标点均未被该MAG规则屏蔽。带标志或不完整权重支持的点在图中单独显示。误差棒只表示SExtractor形式误差。\n参考局部检测673项；满足S/N与CLASS_STAR等基本门的仅6项，完整筛选后0颗合格控制星，未达到30颗下限，不放宽门槛。附近被拒绝/未认证候选的实际值另存CONTROL_CANDIDATE_VALUES.csv，不当作校准星。\n原文件未改；未训练、未新增科学下载、未哈希、未打包。历史下载H仍为UNKNOWN。\n'
with (P/'products/DELIVERY_README.txt').open('x',encoding='utf-8') as f:f.write(text)
print('DELIVERY_SUMMARY '+json.dumps({k:v for k,v in delivery.items() if k!='resource_history'}),flush=True)
print('DELIVERY_FILES '+json.dumps([(n,(P/'products'/n).stat().st_size) for n in ['TARGET18_DIAGNOSTIC.png','TARGET18_VALUES.csv','CONTROL_CANDIDATE_VALUES.csv','DELIVERY_README.txt']]),flush=True)
