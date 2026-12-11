"""S18-METHOD-v1.3 single-process coordinator. Existing caches read-only."""
import os,sys,time,json,csv,math,pickle,gzip,resource,signal,traceback,copy
from pathlib import Path
P=Path(__file__).resolve().parent
for k,d in [('TMPDIR','tmp'),('MPLCONFIGDIR','config'),('XDG_CONFIG_HOME','config'),('XDG_CACHE_HOME','cache')]:os.environ[k]=str(P/d)
for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS']:os.environ[k]='1'
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import numpy as np
from astropy.config import set_temp_config,set_temp_cache
_cfg=set_temp_config(str(P/'config'),delete=False);_cfg.__enter__()
_cac=set_temp_cache(str(P/'cache'),delete=False);_cac.__enter__()
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial import cKDTree
from scipy.optimize import minimize,linprog
from scipy.ndimage import maximum_filter,label
from photometry import prepare_stamp,aperture,build_epsf,psf_measure,evaluate_psf,build_injection_template,inject_stamp,circular_weights

B=P/'baseline';MAN=json.load((P/'state/INPUT_MANIFEST.json').open())
DEF=json.load((B/'CONTROL_SELECTION.json').open())['controls']
SEED=np.array([219.11771411648263,51.06927109844103]);COS=np.cos(np.deg2rad(SEED[1]))
def rows(path):
 with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
OLDCTRL={(int(r['control_id']),int(r['window_var'])):r for r in rows(B/'CONTROL_MEASUREMENTS.csv')}
OLDTARGET={int(r['window_var']):r for r in rows(B/'SOURCE18_CALIBRATED.csv')}
ASTRO={int(r['var']):r for r in rows(B/'ASTROMETRY.csv')}
SEE={int(r['window_var']):r for r in rows(B/'SEEING_TIME.csv')}
LEDGER=json.load((P/'state/RESOURCE_LEDGER.json').open());CPU_PRIOR=LEDGER['new_cpu_used_s'];CPU0=time.process_time()
def clean(o):
 if isinstance(o,dict):return {str(k):clean(v) for k,v in o.items()}
 if isinstance(o,(list,tuple,np.ndarray)):return [clean(v) for v in o]
 if isinstance(o,np.bool_):return bool(o)
 if isinstance(o,np.integer):return int(o)
 if isinstance(o,(float,np.floating)):return float(o) if np.isfinite(o) else None
 return o
def dump(path,obj):
 q=P/path;tmp=q.with_name(q.name+'.writing');tmp.write_text(json.dumps(clean(obj),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(q)
def check(where=''):
 u=resource.getrusage(resource.RUSAGE_SELF);cpu=CPU_PRIOR+u.ru_utime+u.ru_stime
 LEDGER.update(new_cpu_used_s=cpu,new_peak_rss_bytes=max(LEDGER['new_peak_rss_bytes'],int(u.ru_maxrss*1024)),wall_used_s=time.time()-LEDGER['start_unix'],last_checkpoint=where)
 dump('state/RESOURCE_LEDGER.json',LEDGER)
 if cpu>=7150 or LEDGER['wall_used_s']>=10750 or u.ru_maxrss*1024>=2147483648:raise RuntimeError('RESOURCE_STOP '+where)
def alarm(signum,frame):raise RuntimeError('RESOURCE_STOP_HARD_TIMER')
signal.signal(signal.SIGALRM,alarm);signal.alarm(max(1,int(10800-(time.time()-LEDGER['start_unix']))))
resource.setrlimit(resource.RLIMIT_AS,(2147483648,2147483648))
resource.setrlimit(resource.RLIMIT_CPU,(max(1,int(7200-CPU_PRIOR)),max(2,int(7200-CPU_PRIOR)+1)))
def savepickle(path,obj):
 with gzip.open(P/path,'wb',compresslevel=3) as f:pickle.dump(obj,f,protocol=4)
def getpickle(path):
 with gzip.open(P/path,'rb') as f:return pickle.load(f)
def num(r,k,default=np.nan):
 try:return float(r[k])
 except (KeyError,ValueError,TypeError):return default
def truth(v):return v is True or str(v).lower()=='true'
def load_window(v):
 m=MAN[v];s=json.load(open(m['state']));a={}
 for k,path in m['paths'].items():
  if not m['readable'][k]:
   if k=='background':a[k]=None;continue
   raise RuntimeError('INPUT_MISSING '+path)
  with fits.open(path,memmap=True) as h:
   a[k]=np.array(h[0].data,copy=True)
   if k=='image':a['wcs']=WCS(h[0].header)
 a['state']=s;a['catalog']=s['catalog'];a['catxy']=np.array([[r['X_IMAGE']-1,r['Y_IMAGE']-1] for r in s['catalog']]);a['tree']=cKDTree(a['catxy']);a['bynum']={int(r['NUMBER']):r for r in s['catalog']}
 a['scale']=float(np.sqrt(abs(np.linalg.det(a['wcs'].pixel_scale_matrix)))*3600);a['fwhm']=float(SEE[v]['seeing_arcsec'])/a['scale'];return a
def worldxy(a,ra,dec,v):
 sh=ASTRO[v];return np.array(a['wcs'].all_world2pix(float(ra)+float(sh['shift_x_arcsec'])/COS/3600,float(dec)+float(sh['shift_y_arcsec'])/3600,0),float)
def stamp_at(a,x,y,segid=0):
 ids=a['tree'].query_ball_point([x,y],6*a['fwhm']+3)
 ns=[dict(x=a['catxy'][i,0],y=a['catxy'][i,1],label=int(a['catalog'][i]['NUMBER'])) for i in ids if int(a['catalog'][i]['NUMBER'])!=int(segid)]
 return prepare_stamp(a['image'],a['weight'],a['background'],a['segmentation'],x,y,a['fwhm'],int(segid),neighbors=ns)
def original_quality(sid,v):
 rr=OLDCTRL[sid,v];profile=rr.get('profile_screen','')
 # Preserve actual saturation/FLAGS, CLASS_STAR, association, continuity and known pollution evidence.
 flags=num(rr,'FLAGS');cls=num(rr,'CLASS_STAR_quality_only');snr=num(rr,'SNR_WIN')
 passed=bool(np.isfinite(flags) and (int(flags)&255)==0 and cls>=.7 and rr.get('association_status')=='UNIQUE_LOCAL_CANDIDATE' and truth(rr.get('same_continuous_coverage')) and truth(rr.get('in_search')) and not truth(rr.get('target_or_associated_neighbour')))
 if "'ok': False" in profile:passed=False
 # Original geometry-only failures may be rejudged by the actual new support. Missing profile is not asserted stellar truth.
 return passed,('ORIGINAL_SAFETY_RETAINED_NEW_APERTURE_SUPPORT_REJUDGED' if passed else 'ORIGINAL_FLAGS_CLASS_ASSOCIATION_COVERAGE_OR_PROFILE_FAILED'),snr
def summarize_stamp(st):
 b=st['local_background'];r=np.hypot(st['dx'],st['dy']);m=r<=1.5*st['fwhm'];w=st['weight'][m&st['valid']]
 return dict(x=st['x'],y=st['y'],local_background=b['coefficients'][0] if b['valid'] else None,background_sigma=b.get('sigma'),background_n=b.get('n_used'),background_clipped=b.get('n_clipped'),background_quadrants=b.get('quadrants'),weight_fraction=float(np.mean(st['valid'][m])) if m.any() else 0,median_weight=float(np.median(w)) if len(w) else None,edge_distance=min(st['x'],st['y'],st['original_shape'][1]-1-st['x'],st['original_shape'][0]-1-st['y']),background_path=st['background_path'])
def resultrow(v,method,obj,role,fold,mf,st,result,old,quality=True,reason=''):
 d=dict(window=v,method=method,object_id=obj,role=role,fold=fold,model_fold=mf,flux=result.get('flux'),sigma_formal=result.get('sigma_formal'),valid=result['valid'],measurement_reason=result['reason'],original_quality_pass=quality,original_quality_reason=reason,snr_win=num(old,'SNR_WIN'),old_AUTO_flux=num(old,'F_raw'),old_AUTO_a_pix=num(old,'a_auto_pix'),old_AUTO_b_pix=num(old,'b_auto_pix'),old_FLAGS=old.get('FLAGS'),old_CLASS_STAR=old.get('CLASS_STAR_quality_only'),ap_small=result.get('flux') if method!='P1' else None,ap_large=result.get('growth_flux'),ap_valid=result.get('growth_valid',False),position_status='FIXED_REFERENCE_CONTROL_POSITION',sigma_total_status='SOURCE_POISSON_LOCAL_GAIN_AND_SHARED_EXPOSURE_UNKNOWN',supports_target_conditions=False)
 d.update(summarize_stamp(st));d.update({k:result.get(k) for k in ['magnitude','magnitude_status','chi2','reduced_chi2','n_neighbors','variance_pixel_independent','variance_plane_estimation','growth_reason','flux_unit']});return d
def prep_window(v):
 path='models/window%02d.pkl.gz'%v
 if (P/path).exists():print('REUSE_PREP',v,flush=True);return
 check('prepare %d'%v);a=load_window(v);stamps={};info={};aps={};defs={s['control_id']:s for s in DEF}
 for s in DEF:
  sid=s['control_id'];old=OLDCTRL[sid,v];x,y=worldxy(a,s['ra'],s['dec'],v);cid=num(old,'catalog_number',0)
  try:st=stamp_at(a,x,y,int(cid) if np.isfinite(cid) else 0)
  except Exception as e:info[sid]={'error':str(e)};continue
  stamps[sid]=st;q,why,snr=original_quality(sid,v);info[sid]=dict(quality=q,why=why,snr_win=snr)
  aps[sid]={'A1':aperture(st,False),'A2':aperture(st,True)}
 train=[sid for sid in range(100) if sid in stamps and info[sid]['quality'] and info[sid]['snr_win']>20 and original_quality(sid,2)[0] and original_quality(sid,2)[2]>20 and aps[sid]['A2']['valid'] and aps[sid]['A2']['flux']/aps[sid]['A2']['sigma_formal']>20]
 models={};out=[]
 for mf in ['ALL','0','1','2']:
  ids=[sid for sid in train if mf=='ALL' or defs[sid]['fold']!=int(mf)]
  models[mf]=build_epsf([stamps[sid] for sid in ids],ids,fwhm=a['fwhm'])
  check('PSF window=%d fold=%s'%(v,mf))
 for s in DEF:
  sid=s['control_id'];role='ZEROPOINT' if sid<100 else 'CHECK'
  if sid not in stamps:
   for method in ['A1','A2','P1']:out.append(dict(window=v,method=method,object_id=sid,role=role,fold=s['fold'],model_fold='ALL',valid=False,measurement_reason=info[sid]['error'],original_quality_pass=False))
   continue
  st=stamps[sid];old=OLDCTRL[sid,v]
  for method in ['A1','A2']:out.append(resultrow(v,method,sid,role,s['fold'],'ALL',st,aps[sid][method],old,info[sid]['quality'],info[sid]['why']))
  for mf in (['ALL','0','1','2'] if sid<100 else ['ALL']):
   out.append(resultrow(v,'P1',sid,role,s['fold'],mf,st,psf_measure(st,models[mf]),old,info[sid]['quality'],info[sid]['why']))
 x,y=worldxy(a,*SEED,v);old=OLDTARGET[v];cid=num(old,'candidate_number',0);target=stamp_at(a,x,y,int(cid) if np.isfinite(cid) else 0)
 held=[sid for sid in train if defs[sid]['fold']==0][:30]
 inj=build_injection_template([stamps[sid] for sid in held],held,fwhm=a['fwhm'],recovery_training_ids=models['0'].get('training_ids',[]))
 ratios=[num(OLDCTRL[sid,v],'F_raw')/num(OLDCTRL[sid,2],'F_raw') for sid in range(100) if truth(OLDCTRL[sid,v].get('eligible_for_role')) and num(OLDCTRL[sid,2],'F_raw')>0]
 diag=float(np.median(ratios)) if ratios else np.nan
 cache=dict(window=v,models=models,injection_template=inj,stamps=stamps,info=info,target_seed_stamp=target,fwhm=a['fwhm'],pixel_scale=a['scale'],wcs=a['wcs'],diagnostic_old_count_scale=diag,control_rows=out)
 savepickle(path,cache)
 dump('state/window%02d_prepared.json'%v,dict(status='COMPLETED',window=v,controls_measured=len(stamps),PSF={k:{kk:vv for kk,vv in m.items() if kk!='grid'} for k,m in models.items()},injection_template={k:val for k,val in inj.items() if k!='grid'},diagnostic_old_count_scale=diag))
 print('PREPARED',v,'train',len(train),'PSF',[models[k].get('n_stars') for k in models],flush=True);check('prepared %d'%v)

def response(model,dx,dy):
 p=evaluate_psf(model,dx,dy);p[np.hypot(dx,dy)>model['support_radius']]=0;norm=p.sum();return p/norm if norm>0 else p*np.nan
def sky_jacobian(wcs,x,y):
 # Complete local TPV projection, not CD multiplied by cos(dec) twice.
 q=np.asarray(wcs.all_pix2world([[x+.5,y],[x-.5,y],[x,y+.5],[x,y-.5],[x,y]],0));co=np.cos(np.deg2rad(q[4,1]))
 def delta(i,j):return np.array([((q[i,0]-q[j,0]+180)%360-180)*co,q[i,1]-q[j,1]])*3600
 return np.column_stack([delta(0,1),delta(2,3)])
def positional_scene(st,model,scale,wcs):
 # Constant support across candidate-position likelihood, so changing support cannot select a noisy edge.
 mask=(np.hypot(st['dx'],st['dy'])<model['support_radius']+1.5/scale)&st['valid']&~st['foreign']
 if not st['local_background']['valid'] or mask.sum()<10:return None
 sig=st['data']-st['local_background']['plane'];var=st['variance'];mat=sky_jacobian(wcs,st['x'],st['y']) if wcs is not None else np.eye(2)
 return dict(st=st,model=model,mask=mask,signal=sig[mask],weight=1/var[mask],arcsec_to_pixel=np.linalg.inv(mat),scale=scale)
def scene_likelihood(sc,offset):
 pix=sc['arcsec_to_pixel']@np.asarray(offset);st=sc['st'];ps=response(sc['model'],st['dx']-pix[0],st['dy']-pix[1])[sc['mask']]
 X=np.column_stack([ps,np.ones(len(ps)),st['dx'][sc['mask']],st['dy'][sc['mask']]])
 sw=np.sqrt(sc['weight']);beta=np.linalg.lstsq(X*sw[:,None],sc['signal']*sw,rcond=None)[0]
 return float(np.sum(((sc['signal']-X@beta)*sw)**2))
def solve_position():
 if (P/'products/POSITION_SOLUTION.json').exists():return json.load((P/'products/POSITION_SOLUTION.json').open())
 scenes={};initial={}
 for v in range(21):
  if not (P/('models/window%02d.pkl.gz'%v)).exists():continue
  c=getpickle('models/window%02d.pkl.gz'%v);m=c['models']['ALL'];initial[v]=summarize_stamp(c['target_seed_stamp'])
  if m.get('valid'):
   sc=positional_scene(c['target_seed_stamp'],m,c['pixel_scale'],c['wcs'])
   if sc is not None:scenes[v]=sc
 def obj(p,exclude=None):
  if np.linalg.norm(p)>1.5:return 1e9+1e6*(np.linalg.norm(p)-1.5)**2
  return sum(scene_likelihood(s,p) for v,s in scenes.items() if v!=exclude)
 if not scenes:sol=dict(status='FORCED_AT_CANDIDATE_POSITION',reason='NO_VALID_EMPIRICAL_PSF_SCENE',common_offset_arcsec=[0,0],loo={str(v):[0,0] for v in range(21)},position_bias_validated=False)
 else:
  fit=minimize(obj,[0.,0.],method='Nelder-Mead',options={'maxiter':150,'xatol':1e-4,'fatol':1e-4});pos=fit.x
  # A finite likelihood map diagnoses multiple supported solutions, not a tuning grid of methods.
  axis=np.linspace(-1.5,1.5,25);surface=np.array([[obj([x,y]) for x in axis] for y in axis]);iy,ix=np.unravel_index(np.argmin(surface),surface.shape)
  if surface[iy,ix]<fit.fun:
   fit=minimize(obj,[axis[ix],axis[iy]],method='Nelder-Mead',options={'maxiter':150,'xatol':1e-4,'fatol':1e-4});pos=fit.x
  support=np.isfinite(surface)&(surface<=float(fit.fun)+5.991);labs,ncomponent=label(support)
  h=.025;e1=np.array([h,0]);e2=np.array([0,h]);f0=obj(pos)
  H=np.array([[(obj(pos+e1)-2*f0+obj(pos-e1))/h**2,(obj(pos+e1+e2)-obj(pos+e1-e2)-obj(pos-e1+e2)+obj(pos-e1-e2))/(4*h*h)],[0,(obj(pos+e2)-2*f0+obj(pos-e2))/h**2]]);H[1,0]=H[0,1]
  cov=2*np.linalg.inv(H) if np.all(np.linalg.eigvalsh(H)>0) else np.full((2,2),np.nan)
  loo={};loo_status={};individual={}
  for v in range(21):
   if v not in scenes:loo[str(v)]=pos.tolist();loo_status[str(v)]='COMMON_FROM_OTHER_IMAGES';continue
   f=minimize(lambda pp:obj(pp,v),pos,method='Nelder-Mead',options={'maxiter':100,'xatol':1e-4,'fatol':1e-4});good=bool(f.success and np.linalg.norm(f.x)<1.49);loo[str(v)]=f.x.tolist() if good else [0.,0.];loo_status[str(v)]='LOO_OPTIMIZER_SUCCESS' if good else 'LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL'
   one=minimize(lambda pp:scene_likelihood(scenes[v],pp) if np.linalg.norm(pp)<=1.5 else 1e9,pos,method='Nelder-Mead',options={'maxiter':80,'xatol':.002});individual[str(v)]=dict(offset_arcsec=one.x,chi2=one.fun,chi2_at_common=scene_likelihood(scenes[v],pos),success=one.success)
   check('position LOO %d'%v)
  xx,yy=np.meshgrid(axis,axis);boundary=bool(np.any(support&(np.hypot(xx,yy)>=1.5-(axis[1]-axis[0]))))
  unique=bool(fit.success and not boundary and np.linalg.norm(pos)<1.5 and ncomponent==1 and np.all(np.isfinite(cov)))
  # Empirical validation from fixed real checks/injection remains separate; no ideal sigma formula certifies identity.
  sol=dict(status='UNIQUE_LOCAL_PROFILE_POSITION;EMPIRICAL_ERROR_SEPARATE' if unique else 'FORCED_AT_CANDIDATE_POSITION',common_offset_arcsec=pos,loo=loo,loo_status=loo_status,profile_95_touches_search_boundary=boundary,common_formal_covariance_arcsec2=cov,likelihood_axis_arcsec=axis,likelihood_delta_chi2=surface-f0,profile_components_95=ncomponent,common_fit_success=fit.success,individual=individual,position_bias_validated=False,profile_unique=unique,used_windows=list(scenes),initial=initial,shared_exposure_position_covariance='UNKNOWN;LEAVE_IMAGE_NOT_LEAVE_EXPOSURE',fit_definition='Joint empirical PSF profile likelihood; per-image signed flux and plane free; radius<=1.5 arcsec; constant scene support',identity_scope='Local candidate association only; no external classification. Empirical position error/response and shared exposure covariance are separate.')
 sol.update(version='S18-METHOD-v1.3-LOO',seed_icrs_deg=SEED,search_radius_arcsec=1.5,TIME_STATUS='TIME_UNKNOWN')
 dump('products/POSITION_SOLUTION.json',sol);return clean(sol)

def empirical_centroid(st,model):
 if not model.get('valid') or not st['local_background']['valid']:return None
 # Diagnostic light-centre fit only, never replaces the fixed position of measured production flux.
 sc=positional_scene(st,model,1.,None)
 if sc is None:return None
 fit=minimize(lambda pp:scene_likelihood(sc,pp) if np.linalg.norm(pp)<=1.5 else 1e9,[0.,0.],method='Nelder-Mead',options={'initial_simplex':np.array([[0.,0.],[.25,0.],[0.,.25]]),'maxiter':90,'xatol':.002,'fatol':.002})
 return dict(dx=fit.x[0],dy=fit.x[1],r=float(np.linalg.norm(fit.x)),success=bool(fit.success and np.linalg.norm(fit.x)<1.49),optimizer_success=bool(fit.success),boundary=bool(np.linalg.norm(fit.x)>=1.49),nit=fit.nit,nfev=fit.nfev)
def linear_position_response(bs,template,model,shift):
 # Same known injected pixel template and linear measurement operator. No extra scene or photometric extraction.
 if np.linalg.norm(shift)+template['support_radius']>=3*bs['fwhm']:
  return {'A1':None,'A2':None,'P1':None},'SHIFT_REACHES_BACKGROUND_RING'
 p0=response(template,bs['dx'],bs['dy']);p1=response(template,bs['dx']-shift[0],bs['dy']-shift[1]);a=circular_weights(bs['dx'],bs['dy'],1.5*bs['fwhm'])
 den=float(np.sum(a*p0));ratio=float(np.sum(a*p1)/den) if den else None;out={'A1':ratio,'A2':ratio,'P1':None}
 if model.get('valid'):
  m=np.hypot(bs['dx'],bs['dy'])<=model['support_radius'];p=response(model,bs['dx'],bs['dy']);coef=p[m]/bs['variance'][m];d=float(np.sum(coef*p0[m]));out['P1']=float(np.sum(coef*p1[m])/d) if d else None
 return out,'ANALYTIC_LINEAR_OPERATOR_ON_SAME_INDEPENDENT_TEMPLATE'
def measurements(v,position):
 outfile='state/window%02d_measured.pkl.gz'%v
 if (P/outfile).exists():print('REUSE_MEAS',v,flush=True);return
 c=getpickle('models/window%02d.pkl.gz'%v);a=load_window(v);seedst=c['target_seed_stamp'];off=np.array(position['loo'].get(str(v),[0,0]));mat=sky_jacobian(a['wcs'],seedst['x'],seedst['y']);dp=np.linalg.solve(mat,off);x,y=np.array([seedst['x'],seedst['y']])+dp
 st=stamp_at(a,x,y,seedst['seg_id']);allrows=c['control_rows'];trows=[];old=OLDTARGET[v]
 loo=np.array(list(position['loo'].values()));scatter=np.std(loo,axis=0);anch=float(ASTRO[v]['residual_95_arcsec'])
 for method in ['A1','A2','P1']:
  mfset=['ALL','0','1','2'] if method=='P1' else ['ALL']
  for mf in mfset:
   r=psf_measure(st,c['models'][mf]) if method=='P1' else aperture(st,method=='A2')
   rr=resultrow(v,method,'TARGET','TARGET',None,mf,st,r,old,True,'NEW_FIXED_POSITION_SUPPORT;OLD_FLAGS_RETAINED_AS_PROVENANCE')
   rr.update(position_status='ACCEPTED_LOCAL_POSITION' if position.get('profile_unique') and position.get('loo_status',{}).get(str(v))!='LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL' and r['valid'] and r.get('n_neighbors',0)==0 else 'FORCED_AT_CANDIDATE_POSITION',position_solution_version=position['version'],loo_offset_x_arcsec=off[0],loo_offset_y_arcsec=off[1],loo_spread_arcsec=scatter.tolist(),anchor_residual_95_arcsec=anch,position_bias_validated=False,position_systematic_bound_flux=None,model_systematic_bound_flux=None,empirical_centroid_diagnostic=None,supports_target_conditions=False,detected=False,detection_status='FORCED_FLUX_NOT_NEW_DETECTION')
   trows.append(rr)
 # Fixed fold template variation is a nonzero model-systematic diagnostic.
 pvals=[r['flux'] for r in trows if r['method']=='P1' and r['valid'] and r['model_fold']!='ALL']
 for r in trows:
  if r['method']=='P1' and r['valid'] and pvals:r['model_systematic_bound_flux']=float(max(abs(np.asarray(pvals)-r['flux'])))
 allrows.extend(trows)
 checkcent=[]
 for sid in range(100,120):
  if sid in c['stamps']:
   cent=empirical_centroid(c['stamps'][sid],c['models']['ALL']);checkcent.append(dict(object_id=sid,window=v,centroid=cent,role='REAL_CHECK_NOT_USED_FOR_TRAINING'))
 # Blank positions are selected from actual support/segmentation and weight, never flux sign.
 rng=np.random.RandomState(180213+v);blanks=[];injections=[];centroids=[];selected=[];blankstamps={};attempts=0
 targetdiag=summarize_stamp(st);tw=targetdiag['median_weight'];tn=targetdiag['background_sigma'];fr=c['fwhm'];radius=2.5*fr;template=c['injection_template'];model=c['models']['0'];maxtry=16000
 while len(selected)<128 and attempts<maxtry:
  attempts+=1;bx=x+rng.uniform(-512,512);by=y+rng.uniform(-512,512)
  if math.hypot(bx-x,by-y)>512 or min(bx,by,a['image'].shape[1]-1-bx,a['image'].shape[0]-1-by)<6*fr+2:continue
  if a['tree'].query([bx,by])[0]<6*fr:continue
  if selected and min(math.hypot(bx-p[0],by-p[1]) for p in selected)<2*radius+1:continue
  try:bs=stamp_at(a,bx,by,0)
  except ValueError:continue
  if not bs['local_background']['valid']:continue
  # All sources excluded from science core, not merely a catalogue centroid distance.
  core=np.hypot(bs['dx'],bs['dy'])<=radius+1
  if np.any(core&(~bs['valid']|bs['foreign'])):continue
  bsdiag=summarize_stamp(bs);bw=bsdiag['median_weight'];bn=bsdiag['background_sigma']
  # Matching prioritization by finite local weight/noise and the same connected image footprint.
  if tw and bw and not (.5<=bw/tw<=2.):continue
  if tn and bn and not (.5<=bn/tn<=2.):continue
  selected.append((bx,by));bid=len(selected)-1;blankstamps[bid]=bs;block='%d_%d'%(math.floor((bx-x)/128),math.floor((by-y)/128))
  bm={'A1':aperture(bs,False),'A2':aperture(bs,True),'P1':psf_measure(bs,model)}
  supported=bool(tw and tn and .8<=bw/tw<=1.25 and .8<=bn/tn<=1.25 and abs(bsdiag['edge_distance']-targetdiag['edge_distance'])<=128)
  for method,r in bm.items():blanks.append(dict(window=v,method=method,blank_id=bid,spatial_block=block,model_fold='0',flux=r.get('flux'),sigma_formal=r.get('sigma_formal'),valid=r['valid'],reason=r['reason'],supports_target_conditions=supported,x=bx,y=by,noise=bn,weight=bw,edge_distance=bsdiag['edge_distance']))
  if not template.get('valid') or not np.isfinite(c['diagnostic_old_count_scale']):continue
  for level,anchor in enumerate([55.45855,110.91710,221.83420]):
   amplitude=anchor*c['diagnostic_old_count_scale'];ins=inject_stamp(bs,template,amplitude)
   ir={'A1':aperture(ins,False),'A2':aperture(ins,True),'P1':psf_measure(ins,model)}
   # Actual empirical centroid error across injected real backgrounds, not ideal FWHM/SNR.
   ic=empirical_centroid(ins,model);centroids.append(dict(window=v,blank_id=bid,spatial_block=block,level=level,centroid=ic,input_flux=ins['injection']['actual_pixel_sum'],supports_target_conditions=supported))
   for method,r in ir.items():injections.append(dict(window=v,method=method,blank_id=bid,spatial_block=block,model_fold='0',level=level,old_reference_anchor=anchor,diagnostic_old_count_scale=c['diagnostic_old_count_scale'],input_flux=ins['injection']['actual_pixel_sum'],recovered_flux=r.get('flux'),blank_flux=bm[method].get('flux'),sigma_formal=r.get('sigma_formal'),valid=r['valid'],reason=r['reason'],independent_template=not bool(set(template['training_ids'])&set(model.get('training_ids',[]))),supports_target_conditions=supported,position_offset_pix=0,centroid_error_pix=ic['r'] if ic else None,injection_template_ids=template['training_ids'],recovery_template_ids=model.get('training_ids',[]),x=bx,y=by))
  if bid%16==0:check('injection window=%d blanks=%d'%(v,bid+1))
 # Use a different spatial block's actual weak-source centroid error for this scene's analytical position-response probe.
 probes={}
 for cc in centroids:
  donors=[q for q in centroids if q['level']==cc['level'] and q['spatial_block']!=cc['spatial_block'] and q['supports_target_conditions']]
  donor=donors[cc['blank_id']%len(donors)] if donors else None
  cent=donor.get('centroid') if donor else None
  if cent and cent['success']:
   shift=np.array([cent['dx'],cent['dy']]);pr,why=linear_position_response(blankstamps[cc['blank_id']],template,model,shift)
  else:shift=[None,None];pr={'A1':None,'A2':None,'P1':None};why='POSITION_PROBE_MISSING_CENSORED_OR_BOUNDARY'
  probes[cc['blank_id'],cc['level']]=(pr,why,shift,donor['blank_id'] if donor else None)
 for r in injections:
  pr,why,shift,donor=probes[r['blank_id'],r['level']];ratio=pr[r['method']]
  r.update(position_response_ratio=ratio,position_response_supported=bool(r['supports_target_conditions'] and ratio is not None and np.isfinite(ratio)),position_response_reason=why,position_probe_dx=shift[0],position_probe_dy=shift[1],position_probe_donor_blank_id=donor,position_probe_source='OTHER_SPATIAL_BLOCK_INJECTION_CENTROID_ERROR')
 # All censored/failed centres remain in evidence; success-only percentiles below are explicitly descriptive.
 empirical=[q['centroid']['r'] for q in centroids if q['centroid'] and q['centroid']['success'] and q['level']==1 and q['supports_target_conditions']]
 real=[q['centroid']['r'] for q in checkcent if q['centroid'] and q['centroid']['success']]
 position_evidence=dict(injection_centroids=centroids,real_check_centroids=checkcent,matched_position_samples=len(empirical),injection_centroid_95_success_only_descriptive_pix=float(np.percentile(empirical,95)) if empirical else None,real_check_centroid_95_success_only_descriptive_pix=float(np.percentile(real,95)) if real else None,n_censored_or_failed=sum(not q['centroid'] or not q['centroid']['success'] for q in centroids),position_bias_status='ANALYTIC_RESPONSE_TO_INDEPENDENT_BLOCK_EMPIRICAL_OFFSETS;CERTIFICATION_IN_JOINT_STATISTICS')
 savepickle(outfile,dict(window=v,measurements=allrows,blanks=blanks,injections=injections,position_evidence=position_evidence,blank_attempts=attempts,blank_count=len(selected),injection_scenes=len(injections)//3,status='COMPLETED'))
 dump('state/window%02d_completed.json'%v,dict(window=v,status='COMPLETED',blank_count=len(selected),injection_scenes=len(injections)//3,target={r['method']:r['flux'] for r in trows if r['model_fold']=='ALL'},position_samples=len(empirical)))
 print('MEASURED',v,'blanks',len(selected),'scenes',len(injections)//3,'target',[(r['method'],r['flux']) for r in trows if r['model_fold']=='ALL'],flush=True);check('completed window %d'%v)

def condition_support(meas,blanks,position,pe):
 """Actual frozen-check support in position/brightness/noise/weight/edge space.

 This is an interpolation-domain test only, not the <=.01 mag certification.
 No check is chosen for a small residual and no identity is replaced.
 """
 for r in meas:
  if r.get('object_id')=='TARGET':
   v=r['window'];r['position_status']='ACCEPTED_LOCAL_POSITION' if position.get('profile_unique') and position.get('loo_status',{}).get(str(v))!='LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL' and r.get('valid') and (r.get('n_neighbors') or 0)==0 else 'FORCED_AT_CANDIDATE_POSITION'
   continue
  sid=int(r['object_id']);v=r['window'];old=OLDCTRL[sid,v];ref=OLDCTRL[sid,2]
  av,bv,ar,br=[num(rr,kk) for rr,kk in [(old,'a_auto_pix'),(old,'b_auto_pix'),(ref,'a_auto_pix'),(ref,'b_auto_pix')]]
  r.update(a_auto_pix=av,b_auto_pix=bv,reference_a_auto_pix=ar,reference_b_auto_pix=br,log_auto_area_ratio=float(np.log(av*bv/(ar*br))) if min(av,bv,ar,br)>0 else None)
 lookup={(r['window'],r['method'],str(r['object_id'])):r for r in meas if r.get('model_fold')=='ALL'};records=[]
 for method in ['A1','A2','P1']:
  for v in range(21):
   t=lookup.get((v,method,'TARGET'));tr=lookup.get((2,method,'TARGET'))
   if not t or not tr:continue
   def features(r,ref):
    vals=[num(ref,'flux'),num(r,'background_sigma'),num(r,'median_weight')]
    if min(vals)<=0 or not np.all(np.isfinite(vals)):return None
    return np.array([np.log(vals[0]),num(r,'x'),num(r,'y'),np.log(vals[1]),np.log(vals[2]),num(r,'edge_distance')])
   tf=features(t,tr);cr=[];ids=[]
   for sid in range(100,120):
    r=lookup.get((v,method,str(sid)),{});rr=lookup.get((2,method,str(sid)),{})
    if not (r.get('valid') and rr.get('valid') and r.get('original_quality_pass') and rr.get('original_quality_pass')):continue
    f=features(r,rr)
    if f is not None and np.all(np.isfinite(f)):cr.append(f);ids.append(sid)
   bounds_ok=False;hull_ok=False;weights=[];reason='NO_ACTUAL_TARGET_OR_REAL_CHECK_FEATURE_SUPPORT';failed=[]
   if tf is not None and len(cr)>=2 and np.all(np.isfinite(tf)):
    f=np.array(cr);lo=f.min(axis=0);hi=f.max(axis=0);scale=np.maximum(hi-lo,1e-9);failed=[['reference_brightness','x','y','background_noise','effective_weight','edge_distance'][j] for j in range(6) if tf[j]<lo[j]-1e-8 or tf[j]>hi[j]+1e-8];bounds_ok=not failed
    if bounds_ok:
     # Pure feasibility, no fitting to residual/target lightcurve; use single-thread legacy interior point.
     with np.errstate(all='ignore'):
      opt=linprog(np.zeros(len(cr)),A_eq=np.vstack([(f-tf).T/scale[:,None],np.ones(len(cr))]),b_eq=np.r_[np.zeros(6),1],bounds=(0,None),method='interior-point',options={'maxiter':100,'tol':1e-8})
     hull_ok=bool(opt.success);weights=opt.x.tolist() if opt.success else []
    reason='INSIDE_ACTUAL_CHECK_CONVEX_HULL' if hull_ok else ('OUTSIDE_ACTUAL_CHECK_RANGE:'+','.join(failed) if failed else 'OUTSIDE_JOINT_CHECK_CONVEX_HULL')
   actualbl=[r for r in blanks if r['window']==v and r['method']==method and r.get('valid') and r.get('supports_target_conditions')]
   supported=bool(hull_ok and len(set(r['spatial_block'] for r in actualbl))>=2)
   t['supports_target_conditions']=supported;t['condition_support_reason']=reason
   for sid in ids:
    r=lookup[v,method,str(sid)];r['supports_target_conditions']=hull_ok;r['condition_support_reason']='MEMBER_OF_FROZEN_REAL_CHECK_DOMAIN;'+reason
    r['noise_precision_compatible']=False;r['noise_precision_status']='FULL_SOURCE_POISSON_AND_SHARED_NOISE_NOT_VERIFIED;SEE_ACTUAL_RESIDUALS'
   records.append(dict(window=v,method=method,features=['log_reference_flux','x','y','log_background_noise','log_effective_weight','edge_distance'],target_features=tf,check_ids=ids,check_features=cr,range_pass=bounds_ok,convex_hull_pass=hull_ok,hull_weights=weights,target_conditions_supported=supported,reason=reason,n_matched_blanks=len(actualbl)))
 # The common sky location is distinct from response precision and from any external object label.
 position['condition_support_file']='TARGET_CONDITION_SUPPORT.json'
 position['position_response_certification']='FROM_INDEPENDENT_TEMPLATE_OFFSET_PROPAGATION_IN_NOISE_TRANSFER;NOT_IDEAL_FWHM_SNR'
 position['centroid_failures_retained']=True
 position['static_position_limit']='Individual offsets are marginal diagnostics. Unknown shared members prevent an independent-epoch motion test; no proper motion was fit.'
 dump('products/TARGET_CONDITION_SUPPORT.json',records)
 return meas,position

def refresh_target_only(v,d,position):
 """Numerical-position repair only; frozen controls, templates and experiments reused."""
 c=getpickle('models/window%02d.pkl.gz'%v);a=load_window(v);st0=c['target_seed_stamp'];off=np.array(position['loo'][str(v)]);dp=np.linalg.solve(sky_jacobian(a['wcs'],st0['x'],st0['y']),off);st=stamp_at(a,st0['x']+dp[0],st0['y']+dp[1],st0['seg_id'])
 out=[]
 for old in d['measurements']:
  if old.get('object_id')!='TARGET':out.append(old);continue
  r=dict(old);m=r['method'];res=psf_measure(st,c['models'][r['model_fold']]) if m=='P1' else aperture(st,m=='A2')
  r.update(summarize_stamp(st));r.update(flux=res.get('flux'),sigma_formal=res.get('sigma_formal'),valid=res['valid'],measurement_reason=res['reason'],ap_small=res.get('flux') if m!='P1' else None,ap_large=res.get('growth_flux'),ap_valid=res.get('growth_valid',False),n_neighbors=res.get('n_neighbors'),loo_offset_x_arcsec=off[0],loo_offset_y_arcsec=off[1],position_refresh='TARGET_ONLY_AFTER_NUMERICAL_POSITION_FIX')
  out.append(r)
 pv=[r['flux'] for r in out if r.get('object_id')=='TARGET' and r['method']=='P1' and r['model_fold']!='ALL' and r['valid']]
 for r in out:
  if r.get('object_id')=='TARGET' and r['method']=='P1' and r['valid'] and pv:r['model_systematic_bound_flux']=float(max(abs(np.asarray(pv)-r['flux'])))
 d=dict(d,measurements=out,target_only_position_refreshed=True)
 savepickle('state/window%02d_target_position_refreshed.pkl.gz'%v,d);check('target-only position refresh %d'%v)
 return d

def run():
 mode=sys.argv[1] if len(sys.argv)>1 else 'all'
 if mode in ['all','prepare']:
  for v in [2]+[i for i in range(21) if i!=2]:
   try:prep_window(v)
   except Exception as e:
    if 'RESOURCE_STOP' in str(e):raise
    dump('state/window%02d_prepare_error.json'%v,dict(error=str(e),traceback=traceback.format_exc()));print('PREP_ERROR',v,str(e),flush=True)
 if mode=='prepare':return
 position=solve_position()
 if mode in ['all','measure']:
  for v in range(21):
   if not (P/('models/window%02d.pkl.gz'%v)).exists():continue
   try:measurements(v,position)
   except Exception as e:
    if 'RESOURCE_STOP' in str(e):raise
    dump('state/window%02d_measure_error.json'%v,dict(error=str(e),traceback=traceback.format_exc()));print('MEAS_ERROR',v,str(e),flush=True)
 if mode=='measure':return
 from position_finalize import finalize_position
 if (P/'products/POSITION_FINALIZED.json').exists():
  position=json.load((P/'products/POSITION_FINALIZED.json').open());changed_windows=position.get('changed_windows',[])
 else:
  position,changed_windows=finalize_position(position,sys.modules[__name__]);dump('products/POSITION_FINALIZED.json',position)
 from statistics_v13 import run_statistics
 meas=[];bl=[];inj=[];pe={};completed=[]
 for v in range(21):
  if not (P/('state/window%02d_measured.pkl.gz'%v)).exists():continue
  d=getpickle('state/window%02d_measured.pkl.gz'%v)
  if v in changed_windows:
   updated='state/window%02d_target_position_refreshed.pkl.gz'%v;d=getpickle(updated) if (P/updated).exists() else refresh_target_only(v,d,position)
  meas.extend(d['measurements']);bl.extend(d['blanks']);inj.extend(d['injections']);pe[str(v)]=d['position_evidence'];completed.append(v)
 dump('products/POSITION_EMPIRICAL_EVIDENCE.json',pe)
 meas,position=condition_support(meas,bl,position,pe)
 # All raw signed scalars and source/template distinctions are archived before final statistics.
 savepickle('state/statistics_inputs.pkl.gz',dict(measurements=meas,injections=inj,blanks=bl))
 baseline={'target':rows(B/'SOURCE18_CALIBRATED.csv'),'control':rows(B/'CONTROL_MEASUREMENTS.csv'),'calibration':rows(B/'WINDOW_CALIBRATION.csv')}
 check('before joint bootstrap')
 result=run_statistics(meas,inj,bl,baseline,position,P/'products',seed=180213,execution_status='COMPLETE' if len(completed)==21 else 'INCOMPLETE_INPUT_OR_LOCAL_FAILURE')
 check('after joint bootstrap')
 rpath=P/'products/RESULT.json';r=json.load(rpath.open()) if rpath.exists() else result
 r.update(resource_ledger=LEDGER,completed_windows=completed,execution_status='COMPLETED' if len(completed)==21 else 'INCOMPLETE_INPUT_OR_LOCAL_FAILURE',H='UNKNOWN',result_transfer_status='PENDING_UNKNOWN_H',original_pixel_reads_this_batch=0,global_scope='S18_FIXED21_ONLY_NO_NEXT20_EXECUTION',blank_positions_total=len(set((b['window'],b['blank_id']) for b in bl)),injection_scenes_total=len(set((i['window'],i['blank_id'],i['level']) for i in inj)),recovery_measurements_total=len(inj),prior_catalogue_detection_count=20,new_source_detection_runs=0,forced_measurement_is_not_detection=True,position_finalization_changed_target_windows=changed_windows)
 dump('products/RESULT.json',r)
 for name in ['SEEING_TIME.csv','CONTROL_SELECTION.json']:
  (P/'products'/name).write_bytes((B/name).read_bytes())
 dump('products/BATCH_SCOPE.json',dict(science_spec='01_科学决策与Codex完整批次.md',reference=2,methods=['A0_REUSED','A1','A2','P1'],historical_original_pixel_bytes=1210786783,new_original_pixel_bytes=0,original_read_limit=2147483648,random_seed=180213,blank_stream_derivation='RandomState(180213 + fixed_window_id)',frozen_zero_candidates=100,frozen_checks=20,new_targets=0,psf_template_slots=84,training_runs=0,next20_executed=False,IRSA_queries=0,science_downloads_this_run=0,H='UNKNOWN'))
 from delivery_v13 import build_delivery
 print('DELIVERY',build_delivery(P,package=True),flush=True);check('final')
 print('BATCH_FINISHED',r.get('selected_method'),r.get('endpoint'),r.get('next20_decision'),flush=True)
if __name__=='__main__':
 try:run()
 except BaseException as e:
  dump('state/STOP.json',dict(reason=str(e),traceback=traceback.format_exc()));print(traceback.format_exc(),flush=True)
 finally:
  try:check('process exit')
  except Exception:pass
