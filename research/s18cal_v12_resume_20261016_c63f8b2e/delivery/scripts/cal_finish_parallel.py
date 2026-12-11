from cal_core import *
from scipy.spatial import Delaunay
from run_budget import checkpoint
checkpoint()
import warnings
warnings.filterwarnings('ignore',message='All-NaN slice encountered')
plan=json.load((P/'state/REFERENCE_PLAN.json').open());LEVEL=plan['scale']
states={}
for v in range(21):
    f=P/('state/window_%02d_s%d.json'%(v,LEVEL))
    if f.exists():states[v]=json.load(f.open())
ref=states[2]['catalog'];refsky=sky(ref)
def nearest(cat,coord):
    if len(cat)<2:return None,None,None
    cc=sky(cat);ds=sep(cc[:,0],cc[:,1],coord[0],coord[1]);ii=np.argsort(ds)[:2]
    return int(ii[0]),float(ds[ii[0]]),float(ds[ii[1]])
rt,rd,rs=nearest(ref,SEED);assert rd<=.8 and rs>2*rd,'REFERENCE_TARGET_NOT_UNIQUE'
target_ref=ref[rt]
zero_pool=[i for i,r in enumerate(ref) if r['zero_quality']]
frozen=json.load((P/'state/CONTROL_SELECTION.json').open())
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
associations={};astrom=[]
for v,st in states.items():
    cat=st['catalog'];cc=sky(cat)
    if v==2:
        associations[v]={'shift_arcsec':[0,0],'radius_arcsec':.8,'registration_status':'REFERENCE','cat':cat}
        astrom.append({'var':v,'anchors':len(zero_pool),'shift_x_arcsec':0,'shift_y_arcsec':0,'residual_95_arcsec':0,'match_radius_arcsec':.8,'status':'REFERENCE'})
        continue
    offsets=[]
    for i in zero_pool:
        j,d1,d2=nearest(cat,refsky[i])
        if j is not None and d1<=1.5 and d2>max(1.5,2*d1) and cat[j]['basic_snr']>20 and cat[j]['quality_geometry']:
            offsets.append([(cc[j,0]-refsky[i,0])*COS*3600,(cc[j,1]-refsky[i,1])*3600])
    if len(offsets)>=10:
        off=np.array(offsets);shift=np.median(off,axis=0);rr=np.linalg.norm(off-shift,axis=1);r95=float(np.percentile(rr,95));radius=max(.3,3*float(1.4826*np.median(np.abs(rr-np.median(rr))))+float(np.median(rr)))
        status='LOCAL_RESIDUAL_SUPPORTED' if radius<=1.5 else 'REGISTRATION_UNRESOLVED'
        radius=min(1.5,radius)
    else:shift=np.array([0.,0.]);r95=None;radius=.8;status='INSUFFICIENT_REGISTRATION_ANCHORS'
    associations[v]={'shift_arcsec':shift,'radius_arcsec':radius,'registration_status':status,'cat':cat}
    astrom.append({'var':v,'anchors':len(offsets),'shift_x_arcsec':shift[0],'shift_y_arcsec':shift[1],'residual_95_arcsec':r95,'match_radius_arcsec':radius,'status':status})
def match(i,v):
    aa=associations.get(v)
    if aa is None:return None,None,None,'NO_NEW_MEASUREMENT'
    coord=refsky[i]+np.array([aa['shift_arcsec'][0]/COS,aa['shift_arcsec'][1]])/3600
    j,d1,d2=nearest(aa['cat'],coord)
    unique=j is not None and d1<=aa['radius_arcsec'] and d2>max(aa['radius_arcsec'],2*d1)
    return (j if unique else None),d1,d2,('UNIQUE_LOCAL_CANDIDATE' if unique else 'NO_UNIQUE_CORRESPONDENCE')
def usable(i,v):
    j,_,_,_=match(i,v)
    return j is not None and states[v]['catalog'][j]['zero_quality'] and associations[v]['registration_status'] in ['REFERENCE','LOCAL_RESIDUAL_SUPPORTED']
nf=len(selected);D=np.full((nf,21),np.nan);control_rows=[];measure={}
for s in defs:
    i=s['reference_index'];sid=s['control_id']
    for v in range(21):
        j,d1,d2,status=match(i,v);r=states[v]['catalog'][j] if j is not None else {}
        q=bool(r and (r['zero_quality'] if s['role']=='ZEROPOINT' else r['check_quality']) and associations[v]['registration_status'] in ['REFERENCE','LOCAL_RESIDUAL_SUPPORTED'])
        entry={'control_id':sid,'role':s['role'],'fixed_fold':s['fold'],'window_var':v,'reference_number':s['reference_number'],'catalog_number':r.get('NUMBER'),'F_raw':r.get('FLUX_AUTO'),'sigma_formal':r.get('FLUXERR_AUTO'),'MAG_AUTO':r.get('MAG_AUTO'),'MAG_rule_valid':r.get('mag_valid'),'FLAGS':r.get('FLAGS'),'CLASS_STAR_quality_only':r.get('CLASS_STAR'),'SNR_WIN':r.get('SNR_WIN'),'FLUX_SNR':r.get('basic_snr'),'a_auto_pix':r.get('a_pix'),'b_auto_pix':r.get('b_pix'),'aperture_support':r.get('aperture_support'),'segmentation_clean':r.get('segmentation_clean'),'isolation_pass':r.get('isolation_pass'),'nearest_detection_pixels':r.get('nearest_detection_pixels'),'reference_x':r.get('reference_x'),'reference_y':r.get('reference_y'),'edge_distance_pix':r.get('edge_distance_pix'),'FWHM_IMAGE':r.get('FWHM_IMAGE'),'association_first_arcsec':d1,'association_second_arcsec':d2,'association_status':status,'eligible_for_role':q,'unclipped_oof_residual_mag':None}
        entry.update(quality_geometry=r.get('quality_geometry'),same_continuous_coverage=r.get('same_continuous_coverage'),in_search=r.get('in_search'),target_or_associated_neighbour=r.get('target_or_associated_neighbour'),profile_screen=r.get('profile_screen'),zero_quality=r.get('zero_quality'),check_quality=r.get('check_quality'))
        control_rows.append(entry);measure[(sid,v)]=entry
        if s['role']=='ZEROPOINT' and q:D[sid,v]=-2.5*math.log10(r['FLUX_AUTO']/ref[i]['FLUX_AUTO'])
old_target=json.load((OLD/'products/TARGET18_VALUES.json').open());targets=[]
for v in range(21):
    j,d1,d2,status=match(rt,v);r=states[v]['catalog'][j] if j is not None else {};old=old_target[v]
    targets.append({'source_id':18,'window_var':v,'reference_var':2,'old_version':'current18_20261016_8ac7d290','old_F_raw':old['flux_auto_raw'],'old_sigma_formal':old['fluxerr_auto_formal'],'old_FLAGS':old['flags_bitmask'],'new_version':'S18-CAL-v1.2_parent_grid_GLOBAL_s%d'%LEVEL if r else None,'new_catalog':states[v]['name'] if v in states else None,'F_raw':r.get('FLUX_AUTO'),'sigma_formal':r.get('FLUXERR_AUTO'),'MAG_AUTO':r.get('MAG_AUTO'),'MAG_rule_valid':r.get('mag_valid'),'FLAGS':r.get('FLAGS'),'a_auto_pix':r.get('a_pix'),'b_auto_pix':r.get('b_pix'),'theta_deg':r.get('theta_deg'),'aperture_support':r.get('aperture_support'),'weight_valid_fraction':r.get('weight_valid_fraction'),'segmentation_clean':r.get('segmentation_clean'),'isolation_pass':r.get('isolation_pass'),'edge_distance_pix':r.get('edge_distance_pix'),'FWHM_IMAGE':r.get('FWHM_IMAGE'),'reference_x':r.get('reference_x'),'reference_y':r.get('reference_y'),'association_first_arcsec':d1,'association_second_arcsec':d2,'association_status':status,'association_version':'NEW_RECOVERED_CANDIDATE' if r and old['flux_auto_raw'] is None else 'NEW_SAME_SEED_CANDIDATE','n_controls':0,'z':None,'SE_z':None,'z_estimate_diagnostic':None,'f_cal':None,'sigma_formal_scaled':None,'sigma_cal_component':None,'sigma_total':None,'TOTAL_ERROR_STATUS':'UNVERIFIED_CORRELATED_PIXEL_AND_SHARED_EXPOSURE_NOISE','CAL_STATUS':'NOT_ESTIMATED','TARGET_TRANSFER_STATUS':'NOT_EVALUATED','IDENTITY_STATUS':'LOCAL_ASSOCIATION_UNCERTIFIED','t_start':None,'t_end':None,'t_eff':None,'time_system':None,'TIME_STATUS':'TIME_UNKNOWN','planned_start_jd_NOT_OBSERVED':old['planned_start_jd_NOT_OBSERVED'],'planned_end_jd_NOT_OBSERVED':old['planned_end_jd_NOT_OBSERVED'],'L1_window':False})

review=json.load((P/'state/VISUAL_REVIEW_PARALLEL.json').open())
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

# Save actual raw numbers before statistical steps, so a later failure loses no measurements.
table('products/SOURCE18_NEW_RAW.csv',targets)
table('products/ASTROMETRY.csv',astrom)
table('products/CONTROL_MEASUREMENTS_RAW.csv',control_rows)
rng=np.random.RandomState(180212);indices=rng.randint(0,nf,size=(1000,nf)) if nf else np.empty((1000,0),int)
fold=np.array([s['fold'] for s in defs if s['role']=='ZEROPOINT'],int)
check_indices=rng.randint(nf,len(defs),size=(1000,len(dims)))
Zboot=np.full((1000,21),np.nan);Z=np.full(21,np.nan);metrics=[];resid=np.full_like(D,np.nan)
for v in range(21):
    good=np.isfinite(D[:,v]);n=int(good.sum());fc=[int(np.sum(good&(fold==g))) for g in range(3)]
    counts=n>=30 and all(c>=5 and n-c>=20 for c in fc)
    m={'window_var':v,'n_controls':n,'fold_counts':fc,'CAL_STATUS':'FAIL_INSUFFICIENT_CONTROLS_OR_FOLDS','z':None,'SE_z':None,'z_estimate_diagnostic':None,'scatter_mag':None,'oof_bias_95_upper':None,'group_medians':None,'group_intervals':None,'transfer_bound_95':None,'TARGET_TRANSFER_STATUS':'NOT_EVALUATED','additive_response_bound_95':None,'bootstrap_draws':1000}
    if v==2:
        Z[v]=0;Zboot[:,v]=0;m.update(CAL_STATUS='REFERENCE_SCALE_ONLY',z=0.,SE_z=0.,z_estimate_diagnostic=0.)
    elif counts:
        zz=float(np.median(D[good,v]));Z[v]=zz;Zboot[:,v]=np.nanmedian(D[indices,v],axis=1);se=float(np.std(Zboot[:,v],ddof=1));scatter=float(1.4826*np.median(np.abs(D[good,v]-zz)))
        meds=[];groupboot=[[],[],[]];oofboot=[]
        for g in range(3):
            train=good&(fold!=g);test=good&(fold==g);resid[test,v]=D[test,v]-np.median(D[train,v]);meds.append(float(np.median(resid[test,v])))
        for ids in indices:
            vals=D[ids,v];ff=fold[ids];rr=np.full(nf,np.nan)
            for g in range(3):
                tr=np.isfinite(vals)&(ff!=g);te=np.isfinite(vals)&(ff==g)
                if np.any(tr) and np.any(te):rr[te]=vals[te]-np.median(vals[tr]);groupboot[g].append(float(np.median(rr[te])))
            oofboot.append(float(np.nanmedian(rr)))
        ci=np.percentile(oofboot,[2.5,97.5]);bound=float(np.max(np.abs(ci)))
        numerics=scatter<=.03 and se<=.005 and bound<=.01 and all(abs(a)<=.01 for a in meds)
        m.update(CAL_STATUS='PASS_NUMERICAL_CALIBRATION' if numerics else 'FAIL_PRECISION_OR_PREDICTION',z=zz,SE_z=se,z_estimate_diagnostic=zz,scatter_mag=scatter,oof_bias_95_upper=bound,group_medians=meds,group_intervals=[np.percentile(x,[2.5,97.5]) for x in groupboot],oof_outlier_fraction=float(np.mean(np.abs(resid[good,v])>.03)))
        for sid in np.flatnonzero(good):measure[(int(sid),v)]['unclipped_oof_residual_mag']=resid[sid,v]
        # A declared simple inverse-brightness check; significant additive response blocks the scalar correction.
        fref=np.array([ref[selected[s]]['FLUX_AUTO'] for s in np.flatnonzero(good)])
        xx=1/fref;xx=(xx-np.median(xx))/max(np.ptp(xx),1e-12);yy=D[good,v]
        slopes=[];gids=np.flatnonzero(good)
        for ids in indices:
            use=ids[np.isfinite(D[ids,v])];ffr=np.array([ref[selected[s]]['FLUX_AUTO'] for s in use]);xxx=(1/ffr-np.median(1/fref))/max(np.ptp(1/fref),1e-12)
            if len(use)>=3:slopes.append(float(np.linalg.lstsq(np.c_[np.ones(len(use)),xxx],D[use,v],rcond=None)[0][1]))
        sci=np.percentile(slopes,[2.5,97.5]);m['additive_response_bound_95']=float(np.max(np.abs(sci)));m['inverse_flux_slope_ci']=sci
        if (sci[0]>0 or sci[1]<0) and min(abs(sci))>.01:m['CAL_STATUS']='FAIL_SIGNIFICANT_BRIGHTNESS_OR_ADDITIVE_RESPONSE';m['z']=None;m['SE_z']=None
    if v in states and states[v]['seeing']['status'] not in ['SEEING_MEASURED','SEEING_MEASURED_LOCAL_CELLS'] and v!=2:m['CAL_STATUS']=states[v]['seeing']['status']
    if v in states and states[v]['status']!='MEASURED' and v!=2:m['CAL_STATUS']=states[v]['status']
    if v not in states:m['CAL_STATUS']='NOT_COMPLETED'
    m['failure_reasons']=[]
    if v!=2:
        if not counts:m['failure_reasons'].append('COMMON_CONTROLS_OR_FOLDS_BELOW_MINIMUM')
        for key,lim in [('scatter_mag',.03),('SE_z',.005),('oof_bias_95_upper',.01)]:
            if m.get(key) is not None and m[key]>lim:m['failure_reasons'].append(key+'>'+str(lim))
        if m.get('group_medians') is not None and any(abs(x)>.01 for x in m['group_medians']):m['failure_reasons'].append('GROUP_MEDIAN_ABS>0.01')
        if m['CAL_STATUS'] not in ['PASS_NUMERICAL_CALIBRATION','FAIL_PRECISION_OR_PREDICTION','FAIL_INSUFFICIENT_CONTROLS_OR_FOLDS']:m['failure_reasons'].append(m['CAL_STATUS'])
    metrics.append(m)
    print('CALIBRATION',v,'N',n,m['CAL_STATUS'],'Z',m['z'],'SE',m['SE_z'],flush=True)

# Target transfer is separate from zero-point estimation. A lack of edge/faint support is a real missing bound.
for v,m in enumerate(metrics):
    t=targets[v];z=m['z'];se=m['SE_z'];t['n_controls']=m['n_controls'];t['CAL_STATUS']=m['CAL_STATUS'];t['z']=z;t['SE_z']=se;t['z_estimate_diagnostic']=m['z_estimate_diagnostic']
    if v==2:t['TARGET_TRANSFER_STATUS']='REFERENCE_NOT_A_TRANSFER_TEST';m['TARGET_TRANSFER_STATUS']=t['TARGET_TRANSFER_STATUS'];continue
    if z is None or t['F_raw'] is None:
        if t['F_raw'] is None:t['TARGET_TRANSFER_STATUS']='UNSUPPORTED_TARGET_ASSOCIATION'
        m['TARGET_TRANSFER_STATUS']=t['TARGET_TRANSFER_STATUS'];continue
    ids=[];responses=[];design=[];near_dim=[]
    for s in defs:
        sid=s['control_id'];r=measure[(sid,v)];r0=measure[(sid,2)]
        if not (r['eligible_for_role'] and r0['eligible_for_role']):continue
        i=s['reference_index'];rf=ref[i]
        response=resid[sid,v] if s['role']=='ZEROPOINT' else -2.5*math.log10(r['F_raw']/r0['F_raw'])-z
        if not finite(response):continue
        design.append([1,(rf['reference_x']-target_ref['reference_x'])/512,(rf['reference_y']-target_ref['reference_y'])/512,math.log(rf['FLUX_AUTO']/target_ref['FLUX_AUTO']),(rf['edge_distance_pix']-target_ref['edge_distance_pix'])/256,(rf['a_pix']/rf['FWHM_IMAGE']-target_ref['a_pix']/target_ref['FWHM_IMAGE'])])
        ids.append(sid);responses.append(response)
        if s['role']=='DIM_CHECK_ONLY' and .5<=rf['FLUX_AUTO']/target_ref['FLUX_AUTO']<=2 and math.hypot(rf['reference_x']-target_ref['reference_x'],rf['reference_y']-target_ref['reference_y'])<=512 and abs(rf['edge_distance_pix']-target_ref['edge_distance_pix'])<=128:near_dim.append(sid)
    m['nearby_similar_dim_checks']=len(near_dim)
    m['transfer_model']='OOF linear local response in x,y,log reference flux,edge distance,AUTO radius/FWHM; no extrapolation outside observed brightness/edge/aperture range or spatial convex hull'
    if len(ids)<10:status='INSUFFICIENT_TRANSFER_RESIDUALS'
    elif not all(min(row[k] for row in design)<=0<=max(row[k] for row in design) for k in [3,4,5]):status='UNSUPPORTED_TARGET_BRIGHTNESS_EDGE_OR_APERTURE_RANGE'
    else:
        X=np.array(design);Y=np.array(responses);positions=np.array([[ref[defs[s]['reference_index']]['reference_x'],ref[defs[s]['reference_index']]['reference_y']] for s in ids]);inside=False
        try:inside=bool(Delaunay(positions).find_simplex([[target_ref['reference_x'],target_ref['reference_y']]])[0]>=0)
        except Exception:pass
        if not inside or np.linalg.matrix_rank(X)<X.shape[1]:status='UNSUPPORTED_SPATIAL_OR_DESIGN_RANK'
        else:
            # Resample identity vectors and re-estimate training-fold offsets, not independent residuals.
            boot=[];allids=np.array(ids);mapid={sid:j for j,sid in enumerate(ids)}
            for bz in range(1000):
                joint_ids=np.r_[indices[bz],check_indices[bz]]
                sampled=np.array([mapid[int(sid)] for sid in joint_ids if int(sid) in mapid],int);xb=X[sampled];yb=[]
                if len(sampled)<X.shape[1]:continue
                for ix in sampled:
                    sid=ids[ix];r=measure[(sid,v)];r0=measure[(sid,2)]
                    if sid<nf:
                        trains=indices[bz];tr=trains[(fold[trains]!=fold[sid])&np.isfinite(D[trains,v])];yb.append(D[sid,v]-np.median(D[tr,v]))
                    else:yb.append(-2.5*math.log10(r['F_raw']/r0['F_raw'])-Zboot[bz,v])
                if np.linalg.matrix_rank(xb)==X.shape[1]:boot.append(float(np.linalg.lstsq(xb,np.array(yb),rcond=None)[0][0]))
            if len(boot)<950:status='TRANSFER_BOOTSTRAP_UNRESOLVED'
            else:
                ci=np.percentile(boot,[2.5,97.5]);bound=float(np.max(np.abs(ci)));m['transfer_bound_95']=bound;m['transfer_target_ci']=ci
                status='PASS' if bound<=.01 else 'FAIL_TRANSFER_PRECISION'
    m['TARGET_TRANSFER_STATUS']=status;t['TARGET_TRANSFER_STATUS']=status

# Reuse the completed scoped time lookup; no repeated directory inspection.
time_evidence=json.load((P/'state/TIME_LOOKUP.json').open());time_rows=[]
for v,ev in enumerate(time_evidence):
    ss=states[v]['seeing'] if v in states else json.load((P/('state/initial_seeing_%02d.json'%v)).open())
    row={'window_var':v,'measurement_version':'FINAL_REGION' if v in states else 'INITIAL_CACHED_REGION_ONLY','seeing_status':ss['status'],'seeing_arcsec':ss.get('seeing_arcsec'),'seeing_n':ss.get('n',0),'seeing_scatter':ss.get('scatter_arcsec'),'seeing_ci95_low':ss.get('ci95',[None,None])[0],'seeing_ci95_high':ss.get('ci95',[None,None])[1],'TIME_STATUS':'TIME_UNKNOWN','t_start':None,'t_end':None,'t_eff':None,'time_system':None,'time_source':ev['reason'],'creation_DATE_NOT_OBSERVATION':PRODUCTS[v]['science']['selected'].get('DATE'),'EXPTIME_NOT_EPOCH':PRODUCTS[v]['science']['selected'].get('EXPTIME'),'planned_start_jd_NOT_OBSERVED':old_target[v]['planned_start_jd_NOT_OBSERVED'],'planned_end_jd_NOT_OBSERVED':old_target[v]['planned_end_jd_NOT_OBSERVED']}
    time_rows.append(row)
dump('products/TIME_EVIDENCE.json',time_evidence)
if any(e['reason']=='RECORDS_REQUIRE_OUTPUT_BINDING_REVIEW' for e in time_evidence):print('TIME_RECORDS_FOUND_REVIEW_REQUIRED',flush=True)

for v,t in enumerate(targets):
    if t['z'] is not None and t['F_raw'] is not None and t['MAG_rule_valid']:
        a=10**(.4*t['z']);t['f_cal']=t['F_raw']*a;t['sigma_formal_scaled']=t['sigma_formal']*a;t['sigma_cal_component']=.4*math.log(10)*abs(t['f_cal'])*t['SE_z']
    if t['z'] is not None and t['candidate_F_raw'] is not None and t['candidate_MAG_rule_valid']:
        a=10**(.4*t['z']);t['candidate_f_cal_diagnostic']=t['candidate_F_raw']*a;t['candidate_sigma_formal_scaled']=t['candidate_sigma_formal']*a;t['candidate_sigma_cal_component']=.4*math.log(10)*abs(t['candidate_f_cal_diagnostic'])*t['SE_z']
    # Status is computed from independent requirements; TIME_UNKNOWN does not erase z or f_cal.
    target_good=t['FLAGS'] is not None and (int(t['FLAGS'])&255)==0 and t['aperture_support'] is True and t['segmentation_clean'] is True and t['isolation_pass'] is True and t['MAG_rule_valid'] is True
    t['target_measurement_quality_pass']=target_good
    t['L1_window']=bool(t['CAL_STATUS']=='PASS_NUMERICAL_CALIBRATION' and t['TARGET_TRANSFER_STATUS']=='PASS' and target_good and t['IDENTITY_STATUS']=='ACCEPTED_LOCAL' and t['TIME_STATUS']!='TIME_UNKNOWN' and t['TOTAL_ERROR_STATUS']=='VERIFIED')
cz=np.full((21,21),np.nan);estimated=np.flatnonzero(np.all(np.isfinite(Zboot),axis=0))
if len(estimated)>1:
    cc=np.cov(Zboot[:,estimated],rowvar=False);full=np.full((21,21),np.nan);full[np.ix_(estimated,estimated)]=cc
else:full=np.full((21,21),np.nan)
full[2,2]=0
valid=[v for v,m in enumerate(metrics) if m['CAL_STATUS'] in ['PASS_NUMERICAL_CALIBRATION','REFERENCE_SCALE_ONLY']]
cz[np.ix_(valid,valid)]=full[np.ix_(valid,valid)]
np.save(str(P/'products/C_z.npy'),cz);np.save(str(P/'products/C_z_estimated_diagnostic.npy'),full)
table('products/SOURCE18_CALIBRATED.csv',targets);table('products/CONTROL_MEASUREMENTS.csv',control_rows);table('products/WINDOW_CALIBRATION.csv',metrics,fields=list(dict.fromkeys(k for r in metrics for k in r)));table('products/SEEING_TIME.csv',time_rows)
dump('products/SOURCE18_CALIBRATED.json',targets);dump('products/WINDOW_CALIBRATION.json',metrics)
dump('products/COVARIANCE_INFO.json',{'row_order':list(range(21)),'units':'mag^2','resampling_unit':'same star complete 21-image vector, fixed folds, common var2','draws':1000,'reference_fixed_zero':True,'failed_or_unestimated_elements':'NaN','C_z':'Numerically passed calibration cells only','C_z_estimated_diagnostic':'All count-eligible numerical estimates; not certified target covariance','sigma_total':None})
qualified_flux=[t['f_cal'] for t in targets if t['L1_window'] and t['f_cal'] is not None]
L1=len(qualified_flux)>=17
mean_flux_snr_verified=None  # No verified full target covariance is available in these inputs.
P12=bool(L1 and np.mean(qualified_flux)>0 and np.median(qualified_flux)>0 and mean_flux_snr_verified is not None and mean_flux_snr_verified>=5)
summary={'version':'S18-CAL-v1.2','final_search_scale':LEVEL,'windows_with_new_measurements':len(states),'new_target_measurements':sum(t['F_raw'] is not None for t in targets),'fixed_target_rows':21,'zero_candidates':nf,'dim_checks':len(dims),'calibration_pass_nonreference':sum(m['CAL_STATUS']=='PASS_NUMERICAL_CALIBRATION' for m in metrics),'z_estimated_nonreference':sum(v!=2 and m['z'] is not None for v,m in enumerate(metrics)),'f_cal_values':sum(t['f_cal'] is not None for t in targets),'transfer_pass':sum(t['TARGET_TRANSFER_STATUS']=='PASS' for t in targets),'time_verified':sum(t['TIME_STATUS']!='TIME_UNKNOWN' for t in targets),'L1_qualified_windows':sum(t['L1_window'] for t in targets),'opportunity_denominator_upper':21,'L1':L1,'P12':P12,'mean_flux_snr_verified':mean_flux_snr_verified,'H':'UNKNOWN','raw_exposure_downloads':0,'training':False,'hashes_run':False,'wall_seconds_finish':time.monotonic()-T0,'cpu_self_seconds_finish':time.process_time(),'maxrss_kib_finish':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
from cal_pipeline import region
budget_record=json.load((P/'state/READ_BUDGET.json').open())
read_record=json.load((P/'state/pixel_reads.json').open())
remaining_need=sum((q[1]-q[0])*(q[3]-q[2])*8 for v in range(21) if v not in states for q in [region(v,LEVEL)])
summary.update(final_extractions_completed=sum(st['status']=='MEASURED' for st in states.values()),new_final_extractions=sum(v not in [0,1,2,4] and st['status']=='MEASURED' for v,st in states.items()),reused_final_windows=[0,1,2,4],new_candidate_raw_values=sum(t['candidate_F_raw'] is not None for t in targets),candidate_only_raw_values=sum(t['F_raw'] is None and t['candidate_F_raw'] is not None for t in targets),target_raw_quality_pass=sum(t['F_raw'] is not None and t['target_measurement_quality_pass'] and t['IDENTITY_STATUS']=='ACCEPTED_LOCAL' for t in targets),scientifically_usable_values=sum(t['L1_window'] for t in targets),cumulative_original_pixel_bytes=budget_record['billable_baseline_bytes']+read_record['new_original_pixel_bytes'],pixel_read_budget=budget_record,original_pixels_read_this_run=read_record['new_original_pixel_bytes'],unmeasured_windows=[v for v in range(21) if v not in states],bytes_needed_for_remaining=remaining_need,additional_quota_to_finish=max(0,read_record['new_original_pixel_bytes']+remaining_need-budget_record['limit_bytes']),completion='PARTIAL_RESOURCE_STOP' if len(states)<21 else 'ALL_WINDOWS_ATTEMPTED')
dump('products/SEEING_EVIDENCE.json',{str(v):{'final':states[v]['seeing'] if v in states else None,'initial_reuse':json.load((P/('state/initial_seeing_%02d.json'%v)).open())} for v in range(21)})
dump('products/RESULT.json',summary)
checkpoint(save=True)
print('FINAL_SUMMARY',json.dumps(clean(summary)),flush=True)

np.save(str(P/'products/JOINT_Z_BOOTSTRAP.npy'),Zboot)
np.save(str(P/'products/JOINT_IDENTITY_DRAWS.npy'),indices)
np.save(str(P/'products/JOINT_CHECK_DRAWS.npy'),check_indices)
