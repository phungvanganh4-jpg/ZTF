"""New local AUTO measurements of existing images, always diagnostic here.
No old233 flux reuse, exposure search, input writes, hashing, downloads or training.
"""
import os, sys, json, csv, time, math, warnings, subprocess, resource
from pathlib import Path

RUN = Path('REDACTED_LOCAL_PATH/ztf_current18_20261016_8ac7d290')
BASE = Path('REDACTED_LOCAL_PATH/egs47/AGN-curve')
SEX = Path('REDACTED_LOCAL_PATH/miniconda3/envs/AGN-curve-39/bin/sex')
for key, sub in [('TMPDIR','tmp'),('XDG_CONFIG_HOME','config'),('XDG_CACHE_HOME','cache'),('MPLCONFIGDIR','config')]:
    os.environ[key] = str(RUN/sub)
for key in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
    os.environ[key] = '1'
T0 = time.monotonic()
C0 = time.process_time()
DEADLINE = T0 + 1000
READ_LIMIT = 256*1024*1024
read_bytes = 0
assert RUN.is_dir()
assert resource.getrlimit(resource.RLIMIT_AS)[0] <= 2000000000
assert not (RUN/'products/TARGET18_VALUES.csv').exists()

import numpy as np
from astropy.config import set_temp_config, set_temp_cache
_cfg = set_temp_config(str(RUN/'config'),delete=False); _cfg.__enter__()
_cac = set_temp_cache(str(RUN/'cache'),delete=False); _cac.__enter__()
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial import cKDTree
warnings.filterwarnings('ignore', category=RuntimeWarning, message='All-NaN slice encountered')


def clean(x):
    if isinstance(x,dict): return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)): return [clean(v) for v in x]
    if isinstance(x,np.ndarray): return clean(x.tolist())
    if isinstance(x,(np.integer,)): return int(x)
    if isinstance(x,(float,np.floating)): return float(x) if math.isfinite(x) else None
    if isinstance(x,np.bool_): return bool(x)
    return x


def dump(name, obj):
    with (RUN/name).open('x') as f: json.dump(clean(obj), f, indent=2, allow_nan=False)


def deadline():
    if time.monotonic() >= DEADLINE: raise RuntimeError('AUTHORIZED_RUNTIME_STOP')


def csv_write(name, rows, fields=None):
    fields = fields or list(rows[0])
    with (RUN/name).open('x', newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for row in rows: w.writerow({k:clean(row.get(k)) for k in fields})


def read_rectangle(meta, bounds):
    global read_bytes
    assert meta['bitpix'] == -32, 'ONLY_FLOAT32_PRIMARY_IMAGES_SUPPORTED'
    p=Path(meta['path']); st=p.stat()
    assert (st.st_size,st.st_mtime_ns)==(meta['bytes'],meta['mtime_ns']), 'INPUT_CHANGED'
    y0,y1,x0,x1=bounds; ny,nx=meta['shape']; n=(x1-x0)*4
    assert 0<=x0<x1<=nx and 0<=y0<y1<=ny
    assert read_bytes+n*(y1-y0)<=READ_LIMIT, 'LOCAL_PIXEL_READ_LIMIT'
    a=np.empty((y1-y0,x1-x0),dtype='float32')
    with p.open('rb',buffering=0) as f:
        for i,y in enumerate(range(y0,y1)):
            f.seek(meta['data_offset']+4*(y*nx+x0)); b=f.read(n);read_bytes+=len(b)
            assert len(b)==n,'SHORT_PIXEL_READ'
            a[i]=np.frombuffer(b,dtype='>f4')
    h=fits.Header.fromstring(meta['header_cards'],sep='')
    a*=float(h.get('BSCALE',1));a+=float(h.get('BZERO',0))
    return a,h


PARAMS=['NUMBER','X_IMAGE','Y_IMAGE','XWIN_IMAGE','YWIN_IMAGE','XWIN_WORLD','YWIN_WORLD',
        'FLUX_AUTO','FLUXERR_AUTO','MAG_AUTO','MAGERR_AUTO','FLUX_WIN','FLUXERR_WIN',
        'SNR_WIN','CLASS_STAR','FLAGS','FWHM_IMAGE','A_IMAGE','B_IMAGE','THETA_IMAGE','KRON_RADIUS',
        'BACKGROUND','ISOAREA_IMAGE','FLUX_MAX','ELONGATION']
inputs=json.load((RUN/'INPUT_SEMANTICS.json').open())
exclusions=json.load((RUN/'target_exclusions.json').open())
seed=inputs['target_seed_icrs_deg']
reference=2
cfg_original=next(c for c in inputs['configs'] if c['path'].endswith('/PSF_final.sex'))
assert not cfg_original.get('truncated') and 'text' in cfg_original
with (RUN/'config/local_auto.sex').open('x') as f:f.write(cfg_original['text'])
with (RUN/'config/local_auto.param').open('x') as f:f.write('\n'.join(PARAMS)+'\n')
nnw=next(c for c in inputs['configs'] if c['path'].endswith('/default.nnw'))
assert 'text' in nnw and not nnw.get('truncated')
with (RUN/'config/default.nnw').open('x') as f:f.write(nnw['text'])
windows=list(csv.DictReader((BASE/'workspace_ccdid-1/auto_group.csv').open()))
assert len(windows)==21
byvar={r['var']:r for r in inputs['products']}
catalogs={}; cropinfo={}; failures=[]; commands=[]


def footprint_status(cat, weight):
    out=[]
    for r in cat:
        x=float(r['X_IMAGE'])-1; y=float(r['Y_IMAGE'])-1
        # Bounding support check only, not replacement of SExtractor AUTO aperture.
        radius=max(3.5,2.5*float(r['KRON_RADIUS'])*float(r['A_IMAGE']))
        if not math.isfinite(radius) or radius>80:
            out.append((False,None));continue
        lo=max(0,int(math.floor(x-radius)));hi=min(weight.shape[1],int(math.ceil(x+radius))+1)
        yl=max(0,int(math.floor(y-radius)));yh=min(weight.shape[0],int(math.ceil(y+radius))+1)
        edge=(x-radius<0 or y-radius<0 or x+radius>=weight.shape[1] or y+radius>=weight.shape[0])
        patch=weight[yl:yh,lo:hi]
        valid=float(np.mean(np.isfinite(patch)&(patch>0))) if patch.size else 0.
        out.append((not edge and valid==1.,valid))
    return out


for v in [2]+[i for i in range(21) if i!=2]:
    deadline(); rec=byvar[v]
    try:
        sci=rec['science'];wei=rec['weight'];assert 'error' not in sci and 'error' not in wei
        assert sci['shape']==wei['shape']
        ny,nx=sci['shape'];x,y=sci['target_xy']
        assert 0<=x<nx and 0<=y<ny,'SEED_OUTSIDE_IMAGE'
        # Fixed maximum 1025 square; clipping is recorded, never expanded adaptively.
        cx,cy=int(round(x)),int(round(y)); bounds=[max(0,cy-512),min(ny,cy+513),max(0,cx-512),min(nx,cx+513)]
        data,h=read_rectangle(sci,bounds);weight,wh=read_rectangle(wei,bounds)
        bad=~np.isfinite(data)|~np.isfinite(weight)|(weight<=0)
        weight[bad]=0;data[~np.isfinite(data)]=0
        y0,y1,x0,x1=bounds
        for head in [h,wh]:
            head['CRPIX1']-=x0;head['CRPIX2']-=y0
            head.add_history('Local diagnostic crop; source_id18; original input unchanged.')
        image=RUN/('inputs/window_%02d.fits'%v);weightfile=RUN/('inputs/window_%02d.weight.fits'%v)
        fits.writeto(str(image),data,h,overwrite=False);fits.writeto(str(weightfile),weight,wh,overwrite=False)
        del data
        outfile=RUN/('catalogs/window_%02d.auto.fits'%v)
        # Keep existing AUTO/sky definitions. Explicit command matches wrapper overrides.
        scale=float(np.sqrt(abs(np.linalg.det(WCS(h).pixel_scale_matrix)))*3600)
        cmd=[str(SEX),str(image),'-c',str(RUN/'config/local_auto.sex'),
             '-CATALOG_NAME',str(outfile),'-CATALOG_TYPE','FITS_1.0',
             '-PARAMETERS_NAME',str(RUN/'config/local_auto.param'),'-STARNNW_NAME',str(RUN/'config/default.nnw'),
             '-WEIGHT_TYPE','MAP_WEIGHT','-WEIGHT_IMAGE',str(weightfile),
             '-CHECKIMAGE_TYPE','NONE','-WRITE_XML','N','-NTHREADS','1','-VERBOSE_TYPE','QUIET',
             '-DETECT_MINAREA','5','-DETECT_THRESH','1.5','-ANALYSIS_THRESH','1.5','-THRESH_TYPE','RELATIVE',
             '-FILTER','N','-CLEAN','Y','-DEBLEND_NTHRESH','32','-DEBLEND_MINCONT','0.005',
             '-BACK_SIZE','256','-BACK_FILTERSIZE','3','-BACKPHOTO_TYPE','GLOBAL',
             '-PHOT_AUTOPARAMS','2.5,3.5','-PHOT_APERTURES','2,4,6,8,10,12',
             '-GAIN',str(float(h['GAIN'])),'-GAIN_KEY','GAIN','-SATUR_LEVEL',str(float(h['SATURATE'])),
             '-SATUR_KEY','SATURATE','-PIXEL_SCALE',str(scale),'-MAG_ZEROPOINT','0.0']
        commands.append({'var':v,'args':cmd})
        with (RUN/('logs/sex_%02d.log'%v)).open('x') as log:
            completed=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,cwd=str(RUN),
                                     timeout=min(45,max(1,int(DEADLINE-time.monotonic()))))
        if completed.returncode!=0:raise RuntimeError('SEX_EXIT_%s_SEE_LOG'%completed.returncode)
        with fits.open(str(outfile),mode='readonly',memmap=True) as hd:
            table=hd[1].data
            cat=[{k:(row[k].item() if hasattr(row[k],'item') else row[k]) for k in PARAMS} for row in table]
        support=footprint_status(cat,weight)
        for r,(ok,fraction) in zip(cat,support):
            r['support_bounding_box_all_positive_weight']=ok;r['positive_weight_fraction']=fraction
            r['parent_x']=float(r['XWIN_IMAGE'])-1+x0;r['parent_y']=float(r['YWIN_IMAGE'])-1+y0
        cropinfo[v]={'bounds_yxyx':bounds,'shape':weight.shape,'pixel_scale_arcsec':scale,
                     'positive_weight_fraction':float(np.mean(weight>0)),'objects_detected':len(cat),
                     'time_actual_start_jd':None,'time_actual_end_jd':None,
                     'header_creation_DATE':sci['selected'].get('DATE'),'header_exptime':sci['selected'].get('EXPTIME'),
                     'planned_start_jd_not_verified':float(windows[v]['start_jd']),
                     'planned_end_jd_not_verified':float(windows[v]['end_jd'])}
        catalogs[v]=cat
        print('MEASURED_WINDOW %d DETECTIONS %d VALIDPIX %.3f'%(v,len(cat),cropinfo[v]['positive_weight_fraction']),flush=True)
        del weight
    except Exception as exc:
        failures.append({'var':v,'error':repr(exc)});print('WINDOW_FAILED',v,repr(exc),flush=True)
        if v==reference:break
dump('products/MEASUREMENT_INPUTS.json',{'description':'SWarp coadd candidates; direct-image interpretation supported by current workflow but historical exposure membership unresolved',
    'cropinfo':cropinfo,'commands':commands,'failures':failures,'read_bytes':read_bytes,
    'SExtractor_seeing_config_arcsec':1.2,'seeing_config_not_empirically_validated':True,
    'errors':'Formal SExtractor error from relative MAP_WEIGHT, not a validated total error bound',
    'actual_times':'Unknown for all21; FITS DATE is creation time, EXPTIME is not epoch; planned windows separately preserved'})


def coords(cat):
    return np.array([[r['XWIN_WORLD'],r['YWIN_WORLD']] for r in cat],dtype=float)


def separations(cat, ra, dec):
    cc=coords(cat)
    return np.hypot((cc[:,0]-ra)*math.cos(math.radians(dec)),cc[:,1]-dec)*3600


def locate(cat, ra, dec):
    if not cat:return None,None,0
    dd=separations(cat,ra,dec); good=np.flatnonzero(np.isfinite(dd)&(dd<=0.8))
    if len(good)!=1:return None,float(np.nanmin(dd)),len(good)
    i=int(good[0]);return i,float(dd[i]),1


target_rows=[]
for v in range(21):
    cat=catalogs.get(v,[]);i,dist,n=locate(cat,*seed)
    r=cat[i] if i is not None else {}
    raw=float(r['FLUX_AUTO']) if r else None;err=float(r['FLUXERR_AUTO']) if r else None
    mag=float(r['MAG_AUTO']) if r else None
    target_rows.append({'source_id':18,'window_var':v,'measurement_method':'SExtractor_AUTO',
        'flux_auto_raw':raw,'fluxerr_auto_formal':err,'mag_auto_raw_zp0':mag,
        'mag_rule_valid':bool(mag is not None and math.isfinite(mag) and mag<=50),
        'flags_bitmask':r.get('FLAGS'),'nearest_seed_arcsec':dist,'candidates_within_0p8arcsec':n,
        'locator_status':'UNIQUE_CANDIDATE_NOT_IDENTITY_CERTIFICATION' if r else 'NO_UNIQUE_DETECTION',
        'ra_measured_deg':r.get('XWIN_WORLD'),'dec_measured_deg':r.get('YWIN_WORLD'),
        'parent_x_zero_based':r.get('parent_x'),'parent_y_zero_based':r.get('parent_y'),
        'fwhm_image_pixels':r.get('FWHM_IMAGE'),'class_star_quality_only':r.get('CLASS_STAR'),
        'positive_weight_fraction_footprint_box':r.get('positive_weight_fraction'),
        'aperture_support_box_all_valid':r.get('support_bounding_box_all_positive_weight'),
        'actual_start_jd':None,'actual_end_jd':None,'time_status':'UNVERIFIED_INPUT_TIME_SUPPORT',
        'planned_start_jd_NOT_OBSERVED':float(windows[v]['start_jd']),
        'planned_end_jd_NOT_OBSERVED':float(windows[v]['end_jd']),
        'image_creation_DATE_NOT_OBSERVED':byvar[v]['science'].get('selected',{}).get('DATE'),
        'image_exptime_header_seconds':byvar[v]['science'].get('selected',{}).get('EXPTIME'),
        'offset_mag':None,'relative_flux_diagnostic':None,'relative_flux_error_formal_only':None,
        'calibration_status':'NOT_EVALUATED','science_status':'DIAGNOSTIC_ONLY',
        'input_image':byvar[v]['science']['path'],'new_catalog':str(RUN/('catalogs/window_%02d.auto.fits'%v))})
# Immediately save real raw values even if subsequent relative calibration cannot run.
csv_write('products/TARGET18_RAW_VALUES.csv',target_rows)

refcat=catalogs.get(reference,[])
flags_mask=1|2|4|8|16|32|64|128


def quality(r):
    try:
        return bool(math.isfinite(r['MAG_AUTO']) and r['MAG_AUTO']<=50 and
            math.isfinite(r['FLUX_AUTO']) and r['FLUX_AUTO']>0 and
            math.isfinite(r['FLUXERR_AUTO']) and r['FLUXERR_AUTO']>0 and
            r['FLUX_AUTO']/r['FLUXERR_AUTO']>20 and r['SNR_WIN']>20 and r['CLASS_STAR']>=0.7 and
            (int(r['FLAGS']) & flags_mask)==0 and r['support_bounding_box_all_positive_weight'])
    except (ValueError,TypeError,ZeroDivisionError):return False


candidates=[]
if refcat:
    refpos=coords(refcat)
    scaled=refpos.copy();scaled[:,0]*=math.cos(math.radians(seed[1]));scaled*=3600
    nn=cKDTree(scaled).query(scaled,k=2)[0][:,1] if len(refcat)>1 else np.array([np.inf])
    for i,r in enumerate(refcat):
        if not quality(r):continue
        exclusion_distance=min(math.hypot((r['XWIN_WORLD']-e['ra'])*math.cos(math.radians(seed[1])),r['YWIN_WORLD']-e['dec'])*3600 for e in exclusions)
        radius_arcsec=max(3.5,2.5*r['KRON_RADIUS']*r['A_IMAGE'])*cropinfo[2]['pixel_scale_arcsec']
        if exclusion_distance<max(10.,2*radius_arcsec) or nn[i]<2*radius_arcsec:continue
        candidates.append(i)
    # Pre-fixed selection uses reference-only brightness, then covers its whole range.
    candidates.sort(key=lambda i:(refcat[i]['FLUX_AUTO'],refcat[i]['NUMBER']))
    if len(candidates)>120:
        candidates=[candidates[i] for i in np.linspace(0,len(candidates)-1,120,dtype=int)]
control_defs=[];control_rows=[]
nf=len(candidates);F=np.full((nf,21),np.nan);E=np.full((nf,21),np.nan);Q=np.zeros((nf,21),bool)
for s,i in enumerate(candidates):
    rr=refcat[i]; group=s%3
    control_defs.append({'control_id':s,'reference_number':rr['NUMBER'],'ra_deg':rr['XWIN_WORLD'],'dec_deg':rr['YWIN_WORLD'],
        'fold':group,'reference_flux_auto':rr['FLUX_AUTO'],'known_variability_status':'NOT_CHECKED',
        'scientific_eligibility':'UNVERIFIED_EXTERNAL_VARIABILITY_AND_PHYSICAL_CELL'})
    for v in range(21):
        c=catalogs.get(v,[]);idx,dist,n=locate(c,rr['XWIN_WORLD'],rr['YWIN_WORLD']);r=c[idx] if idx is not None else {}
        ok=quality(r) if r else False
        if r:F[s,v]=r['FLUX_AUTO'];E[s,v]=r['FLUXERR_AUTO'];Q[s,v]=ok
        control_rows.append({'control_id':s,'fold':group,'window_var':v,'flux_auto':r.get('FLUX_AUTO'),
            'fluxerr_auto_formal':r.get('FLUXERR_AUTO'),'mag_auto_raw':r.get('MAG_AUTO'),
            'SNR_WIN':r.get('SNR_WIN'),'class_star':r.get('CLASS_STAR'),'flags_bitmask':r.get('FLAGS'),
            'quality_gate_available_fields':ok,'nearest_arcsec':dist,'candidate_count':n,
            'support_box_all_valid':r.get('support_bounding_box_all_positive_weight')})
dump('products/CONTROL_SELECTION.json',{'count':nf,'max_candidates':120,'fixed_reference':2,'controls':control_defs,
    'selection':'Reference brightness range sampling after unchanged SNR/MAG/CLASS_STAR quality and bit/footprint checks; no target-flux selection',
    'unknowns':['Known-variable catalogue vetting unavailable','Physical qid contribution unverified','SExtractor seeing assumption not validated'],
    'not_scientific_calibrators':True})
csv_write('products/CONTROL_VALUES.csv',control_rows,fields=['control_id','fold','window_var','flux_auto','fluxerr_auto_formal','mag_auto_raw','SNR_WIN','class_star','flags_bitmask','quality_gate_available_fields','nearest_arcsec','candidate_count','support_box_all_valid'])

cal=[];Z=np.full(21,np.nan);Cz=None; rng=np.random.RandomState(180216)
if nf:
    valid=Q & Q[:,[2]]
    D=np.where(valid,-2.5*np.log10(np.where(valid,F,1)/np.where(valid,F[:,[2]],1)),np.nan)
    folds=np.array([r['fold'] for r in control_defs]); bootstrap=rng.randint(0,nf,size=(1000,nf))
    Zboot=np.full((1000,21),np.nan)
    for v in range(21):
        deadline(); good=np.isfinite(D[:,v]);counts=[int(np.sum(good&(folds==g))) for g in range(3)]
        eligible=int(good.sum())>=30 and all(c>=5 and int(good.sum())-c>=20 for c in counts)
        c={'var':v,'n':int(good.sum()),'fold_counts':counts,'counts_gate':eligible,'offset_mag':None,
           'offset_se_mag':None,'scatter_mag':None,'oof_bias_95_upper_mag':None,'fold_medians_mag':None,
           'numerical_gates_evaluated_pass':False,'scientific_status':'DIAGNOSTIC_ONLY_MISSING_TIME_IDENTITY_CELL_ERROR_BOUNDS'}
        if v==2:
            Z[v]=0;c['offset_mag']=0;c['status']='REFERENCE_SCALE_ONLY_NOT_CALIBRATION_TEST'
            if eligible:Zboot[:,v]=0
        elif eligible:
            Z[v]=float(np.nanmedian(D[:,v]));c['offset_mag']=Z[v]
            c['scatter_mag']=float(1.4826*np.nanmedian(np.abs(D[:,v]-Z[v])))
            Zboot[:,v]=np.nanmedian(D[bootstrap,v],axis=1);c['offset_se_mag']=float(np.std(Zboot[:,v],ddof=1))
            residuals=np.full(nf,np.nan);meds=[];fold_intervals=[]
            for g in range(3):
                train=good&(folds!=g);test=good&(folds==g)
                offset=float(np.median(D[train,v]));residuals[test]=D[test,v]-offset;meds.append(float(np.median(residuals[test])))
            # Bootstrap stars jointly, retaining their fixed fold and full epoch vector.
            boot_bias=[];group_boot=[[],[],[]]
            for indices in bootstrap:
                bD=D[indices,v];bf=folds[indices];br=np.full(nf,np.nan)
                for g in range(3):
                    train=(bf!=g)&np.isfinite(bD);test=(bf==g)&np.isfinite(bD)
                    if train.sum() and test.sum():
                        br[test]=bD[test]-np.median(bD[train]);group_boot[g].append(float(np.median(br[test])))
                boot_bias.append(float(np.nanmedian(br)))
            interval=np.percentile(boot_bias,[2.5,97.5]);c['oof_bias_95_upper_mag']=float(np.max(np.abs(interval)))
            c['fold_medians_mag']=meds;c['fold_intervals_mag']=[np.percentile(vals,[2.5,97.5]).tolist() if vals else None for vals in group_boot]
            c['unclipped_oof_residuals_mag']=residuals;c['oof_outlier_fraction_abs_gt_0p03']=float(np.mean(np.abs(residuals[good])>0.03))
            c['numerical_gates_evaluated_pass']=bool(c['scatter_mag']<=0.03 and c['offset_se_mag']<=0.005 and c['oof_bias_95_upper_mag']<=0.01 and all(abs(m)<=0.01 for m in meds))
            c['local_transfer_bound']='NOT_CERTIFIED_POSITION_BRIGHTNESS_EDGE_SEEING';c['status']='DIAGNOSTIC_OFFSET_ESTIMATED'
        else:c['status']='INSUFFICIENT_CONTROLS_OR_FOLDS_NO_OFFSET'
        cal.append(c)
    finitecols=np.flatnonzero(np.all(np.isfinite(Zboot),axis=0))
    if len(finitecols)>1:Cz={'vars':finitecols,'covariance_mag2':np.cov(Zboot[:,finitecols],rowvar=False),'meaning':'Identity-resampling empirical offset covariance, not total flux covariance'}
else:
    for v in range(21):cal.append({'var':v,'n':0,'offset_mag':0 if v==2 else None,'status':'NO_REFERENCE_CONTROLS','scientific_status':'DIAGNOSTIC_ONLY'})
    Z[2]=0
dump('products/RELATIVE_CALIBRATION.json',{'method':'Same AUTO, median -2.5 log10(F_epoch/F_ref); reference var2',
    'bootstrap_draws':1000,'joint_identity_bootstrap':True,'reference_controls':nf,'cells':cal,'C_z':Cz,
    'L1':False,'status':'DIAGNOSTIC_ONLY','missing':['actual input time support','confirmed physical identity','physical contribution cell','known-variable screening','validated seeing/local transfer','random error upper bound and systematic bias bound'],
    'no_lowering_of_thresholds':True,'p3':'DISABLED','Fvar':'DISABLED'})
bycal={c['var']:c for c in cal}
for r in target_rows:
    v=r['window_var'];r['offset_mag']=Z[v];r['calibration_status']=bycal[v]['status']
    if math.isfinite(Z[v]) and r['flux_auto_raw'] is not None and r['mag_rule_valid']:
        factor=10**(0.4*Z[v]);r['relative_flux_diagnostic']=r['flux_auto_raw']*factor
        r['relative_flux_error_formal_only']=r['fluxerr_auto_formal']*factor if r['fluxerr_auto_formal'] is not None else None
csv_write('products/TARGET18_VALUES.csv',target_rows)
dump('products/TARGET18_VALUES.json',target_rows)

# One diagnostic chart. No fabricated time axis, no interpolation or joined line.
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42})
fig,ax=plt.subplots(figsize=(10,5.5),layout='constrained')
xx=[];yy=[];ee=[]
for r in target_rows:
    if r['flux_auto_raw'] is not None and math.isfinite(r['flux_auto_raw']):
        xx.append(r['window_var']);yy.append(r['flux_auto_raw']);ee.append(max(0,r['fluxerr_auto_formal']) if r['fluxerr_auto_formal'] is not None else np.nan)
if xx:ax.errorbar(xx,yy,yerr=ee,fmt='o',ms=5,color='#225c86',ecolor='#90aabb',capsize=2,label='New AUTO measurement; formal error only')
relative=[r for r in target_rows if r['window_var']!=2 and r['relative_flux_diagnostic'] is not None and math.isfinite(r['relative_flux_diagnostic'])]
if relative:ax.scatter([r['window_var'] for r in relative],[r['relative_flux_diagnostic'] for r in relative],marker='s',facecolors='none',edgecolors='#b56932',s=38,label='Diagnostic relative scale; not L1')
missing=[r['window_var'] for r in target_rows if r['flux_auto_raw'] is None]
if missing:ax.plot(missing,[0.035]*len(missing),'x',color='#9a4040',transform=ax.get_xaxis_transform(),label='No unique detected candidate')
ax.axhline(0,color='0.7',lw=0.7);ax.set_xticks(range(21));ax.set_xlim(-.5,20.5)
ax.set_xlabel('Fixed window index (NOT a verified observation time)');ax.set_ylabel('AUTO flux (instrumental image units)')
ax.set_title('Source 18 candidate — existing coadd images\nDIAGNOSTIC ONLY: actual epochs, identity and total errors unverified',fontsize=12,loc='left')
ax.grid(axis='y',alpha=.2);ax.legend(loc='best',fontsize=8)
fig.savefig(str(RUN/'products/TARGET18_DIAGNOSTIC.png'),dpi=180)
fig.savefig(str(RUN/'products/TARGET18_DIAGNOSTIC.pdf'))
plt.close(fig)
summary={'status':'DIAGNOSTIC_MEASUREMENTS_DELIVERED','source_id':18,'fixed_windows':21,
    'images_successfully_measured':len(catalogs),'target_candidate_measurements':len(xx),'missing_or_ambiguous_target_windows':missing,
    'reference_control_candidates':nf,'control_scalar_records':len(control_rows),
    'nonreference_offsets_estimated':sum(v!=2 and math.isfinite(Z[v]) for v in range(21)),
    'target_nonreference_relative_values':len(relative),'actual_epoch_verified_windows':0,'L1':False,'P12':False,
    'reason':'Existing-image AUTO measurements are real; actual time/identity/cell and complete calibration error conditions are unverified.',
    'cpu_self_seconds':time.process_time()-C0,'cpu_children_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,
    'wall_seconds':time.monotonic()-T0,'maxrss_self_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    'maxrss_child_KiB':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'source_pixel_bytes_read':read_bytes,
    'new_download_bytes':0,'H':'UNKNOWN','training':False,'input_files_written':False,'hashes_run':False,
    'active_scientific_workers':1,'native_threads':1,'controller_note':'Python waits during serial SExtractor calls; no simultaneous scientific workers',
    'files':['TARGET18_VALUES.csv','TARGET18_RAW_VALUES.csv','TARGET18_DIAGNOSTIC.png','TARGET18_DIAGNOSTIC.pdf','CONTROL_VALUES.csv','RELATIVE_CALIBRATION.json']}
dump('products/RESULT.json',summary)
with (RUN/'products/READ_ME.txt').open('x') as f:
    f.write('Real new SExtractor AUTO measurements from the 21 existing coadd/weight image pairs.\n'
            'DIAGNOSTIC ONLY. Actual observation times are unknown; the plot uses window index, not fabricated time.\n'
            'Planned JD intervals are saved separately in CSV and are NOT verified actual exposure support.\n'
            'FITS DATE is the product creation date. Formal FLUXERR is not a complete scientific error bound.\n'
            'Relative offsets, if available, do not certify L1. All actual values and quality flags are retained.\n'
            'SExtractor AUTO parameters and executed commands: MEASUREMENT_INPUTS.json. No old233 values reused.\n')
print('FINAL_RESULT '+json.dumps(clean(summary)),flush=True)
