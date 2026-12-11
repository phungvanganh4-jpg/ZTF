"""S18-CAL-v1.2 only. Pixel geometry, stellar-profile seeing, bounded extraction."""
import os,sys,json,time,math,csv,resource,subprocess,shutil
from pathlib import Path
P=Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_resume_20261016_c63f8b2e')
PREV=Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_20261016_9b27d4ac')
OLD=Path('REDACTED_LOCAL_PATH/ztf_current18_20261016_8ac7d290')
for k,d in [('TMPDIR','tmp'),('MPLCONFIGDIR','config'),('XDG_CONFIG_HOME','config'),('XDG_CACHE_HOME','cache')]:os.environ[k]=str(P/d)
for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:os.environ[k]='1'
import numpy as np
from astropy.config import set_temp_config,set_temp_cache
_cfg=set_temp_config(str(P/'config'),delete=False);_cfg.__enter__()
_cache=set_temp_cache(str(P/'cache'),delete=False);_cache.__enter__()
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial import cKDTree
from scipy.ndimage import maximum_filter,gaussian_filter,distance_transform_edt
from scipy.optimize import least_squares
META=json.load((OLD/'INPUT_SEMANTICS.json').open())
PRODUCTS={x['var']:x for x in META['products']}
EXCLUSIONS=json.load((OLD/'target_exclusions.json').open())
SEED=np.array(META['target_seed_icrs_deg']); COS=math.cos(math.radians(SEED[1]))
SEX='REDACTED_LOCAL_PATH/miniconda3/envs/AGN-curve-39/bin/sex'
PARAMS=['NUMBER','X_IMAGE','Y_IMAGE','XWIN_IMAGE','YWIN_IMAGE','XWIN_WORLD','YWIN_WORLD','FLUX_AUTO','FLUXERR_AUTO','MAG_AUTO','MAGERR_AUTO','FLUX_WIN','FLUXERR_WIN','SNR_WIN','CLASS_STAR','FLAGS','FWHM_IMAGE','A_IMAGE','B_IMAGE','THETA_IMAGE','KRON_RADIUS','BACKGROUND','ISOAREA_IMAGE','FLUX_MAX','ELONGATION','CXX_IMAGE','CYY_IMAGE','CXY_IMAGE']
T0=time.monotonic()
def finite(v):return v is not None and np.isfinite(v)
def clean(o):
    if isinstance(o,dict):return {str(k):clean(v) for k,v in o.items()}
    if isinstance(o,(tuple,list,np.ndarray)):return [clean(v) for v in o]
    if isinstance(o,(np.bool_,)):return bool(o)
    if isinstance(o,(np.integer,)):return int(o)
    if isinstance(o,(float,np.floating)):return float(o) if math.isfinite(o) else None
    return o
def dump(path,obj):
    path=P/path
    with path.open('x',encoding='utf-8') as f:json.dump(clean(obj),f,ensure_ascii=False,indent=2,allow_nan=False)
def table(path,rows,fields=None):
    fields=fields or list(dict.fromkeys(k for r in rows for k in r))
    with (P/path).open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rows:w.writerow({k:clean(r.get(k)) for k in fields})
def catread(path):
    with fits.open(str(path),memmap=True) as h:
        a=h[1].data
        return [{k:(r[k].item() if hasattr(r[k],'item') else r[k]) for k in a.names} for r in a]
def xy(cat):return np.array([[r['X_IMAGE']-1,r['Y_IMAGE']-1] for r in cat])
def sky(cat):return np.array([[r['XWIN_WORLD'],r['YWIN_WORLD']] for r in cat])
def sep(ra,dec,ra0,dec0):return np.hypot((ra-ra0)*COS,dec-dec0)*3600
def excluded(r,radius_arcsec=10):
    return min(sep(r['XWIN_WORLD'],r['YWIN_WORLD'],e['ra'],e['dec']) for e in EXCLUSIONS)<radius_arcsec
def geom(r,weight,seg=None):
    """SExtractor AUTO integration tests pixel centres inside the Kron ellipse."""
    x=float(r['X_IMAGE'])-1;y=float(r['Y_IMAGE'])-1;k=float(r['KRON_RADIUS'])
    a=k*float(r['A_IMAGE']);b=k*float(r['B_IMAGE']);th=math.radians(float(r['THETA_IMAGE']))
    out={'a_pix':a,'b_pix':b,'theta_deg':float(r['THETA_IMAGE']),'aperture_support':False,'segmentation_clean':None,'geometry_status':'ELLIPSE'}
    if k<=0 or not np.isfinite(a+b) or min(a,b)<=0:
        # Actual copied PHOT_AUTOAPERS is 0,0. No valid nonzero circle may be invented.
        out['geometry_status']='KRON_ZERO_NO_VALID_CONFIGURED_CIRCLE';return out
    if max(a,b)>150:out['geometry_status']='OUTSIDE_LOCAL_STAMP_BOUND';return out
    ct=math.cos(th);st=math.sin(th);dx=math.hypot(a*ct,b*st);dy=math.hypot(a*st,b*ct)
    xl=int(math.floor(x-dx+.5));xh=int(math.floor(x+dx+.5))+1
    yl=int(math.floor(y-dy+.5));yh=int(math.floor(y+dy+.5))+1
    edge=xl<0 or yl<0 or xh>weight.shape[1] or yh>weight.shape[0]
    lo=max(0,xl);hi=min(weight.shape[1],xh);bot=max(0,yl);top=min(weight.shape[0],yh)
    yy,xx=np.mgrid[bot:top,lo:hi];u=(xx-x)*ct+(yy-y)*st;v=-(xx-x)*st+(yy-y)*ct
    mask=(u/a)**2+(v/b)**2<=1
    w=weight[bot:top,lo:hi][mask];good=np.isfinite(w)&(w>0)
    out.update(aperture_pixels=int(mask.sum()),aperture_support=bool(not edge and len(w)>0 and np.all(good)),weight_valid_fraction=float(good.mean()) if len(w) else None,boundary_truncated=edge)
    if seg is not None:
        labs=seg[bot:top,lo:hi][mask]
        out['segmentation_clean']=bool(np.all((labs==0)|(labs==int(r['NUMBER']))))
        out['foreign_segment_pixels']=int(np.sum((labs!=0)&(labs!=int(r['NUMBER']))))
    return out
def profile(r,data,weight):
    """Profile-based star screen independent of CLASS_STAR, not a physical label."""
    x=float(r['X_IMAGE'])-1;y=float(r['Y_IMAGE'])-1;fwhm=float(r['FWHM_IMAGE'])
    rad=min(20,max(8,int(math.ceil(3*fwhm))));ix=int(round(x));iy=int(round(y))
    if ix-rad<0 or iy-rad<0 or ix+rad>=data.shape[1] or iy+rad>=data.shape[0]:return {'ok':False,'why':'stamp_edge'}
    a=np.array(data[iy-rad:iy+rad+1,ix-rad:ix+rad+1],float);w=weight[iy-rad:iy+rad+1,ix-rad:ix+rad+1]
    yy,xx=np.indices(a.shape);xx=xx-rad;yy=yy-rad;rr=np.hypot(xx,yy)
    if not np.all(np.isfinite(a)) or not np.all(np.isfinite(w)&(w>0)):return {'ok':False,'why':'stamp_bad_pixels'}
    ring=a[rr>rad-3];bg=float(np.median(ring));rms=max(float(1.4826*np.median(np.abs(ring-bg))),1e-6)
    amp=float(np.max(a)-bg)
    if amp<=8*rms:return {'ok':False,'why':'weak_profile'}
    sm=gaussian_filter(a-bg,.65);peak=sm.max()
    peaks=(sm==maximum_filter(sm,size=3))&(sm>max(5*rms,.12*peak))
    other=peaks&(np.hypot(xx-(x-ix),yy-(y-iy))>max(2.,.8*fwhm))
    if other.any():return {'ok':False,'why':'secondary_peak'}
    angle=math.radians(float(r['THETA_IMAGE']));ct=math.cos(angle);st=math.sin(angle)
    def model(p):
        amp,cx,cy,alpha,beta,q,base=p
        u=(xx-cx)*ct+(yy-cy)*st;v=-(xx-cx)*st+(yy-cy)*ct
        return base+amp*(1+(u/alpha)**2+(v/(alpha*q))**2)**(-beta)
    alpha=max(.8,fwhm/(2*math.sqrt(2**(1/2.5)-1)))
    init=[amp,x-ix,y-iy,alpha,2.5,.95,bg]
    lo=[amp*.1,-1.5,-1.5,.5,1.2,.65,bg-5*rms];hi=[amp*3,1.5,1.5,15,10,1.35,bg+5*rms]
    fit=least_squares(lambda p:((model(p)-a)/rms).ravel(),np.clip(init,np.array(lo)+1e-6,np.array(hi)-1e-6),bounds=(lo,hi),max_nfev=75,loss='soft_l1')
    p=fit.x;ff=2*p[3]*math.sqrt(2**(1/p[4])-1);ar=max(p[5],1/p[5]);res=a-model(p)
    residual_fraction=float(np.sqrt(np.mean(res[rr<max(2.,2*fwhm)]**2))/max(p[0],1e-9))
    ok=bool(fit.success and ar<=1.25 and np.hypot(p[1]-(x-ix),p[2]-(y-iy))<=.8 and .65*fwhm<=ff<=1.5*fwhm and residual_fraction<=.15)
    return {'ok':ok,'fit_fwhm_pix':ff,'fit_axis_ratio':ar,'profile_residual_fraction':residual_fraction,'profile_background':p[6],'profile_rms':rms,'fit_beta':p[4],'fit_success':fit.success,'why':'accepted_profile' if ok else 'nonstellar_or_unresolved_profile'}
def seeing(cat,data,weight,scale,tag,search_mask=None,local_cells=False):
    pos=xy(cat);nn=cKDTree(pos).query(pos,k=2)[0][:,1] if len(cat)>1 else np.array([np.inf])
    pre=[]
    for i,r in enumerate(cat):
        if search_mask is not None and not search_mask[i]:continue
        if int(r['FLAGS'])&255 or r['FLUXERR_AUTO']<=0 or r['FLUX_AUTO']/r['FLUXERR_AUTO']<30:continue
        if not 1.<r['FWHM_IMAGE']<15 or r['ELONGATION']>1.25 or excluded(r):continue
        g=geom(r,weight)
        if not g['aperture_support'] or nn[i]<2*g['a_pix']:continue
        pre.append((i,r,g))
    out={'tag':tag,'pre_candidates':len(pre),'status':'SEEING_UNRESOLVED','seeing_arcsec':None,'samples':[]}
    if len(pre)<10:return out
    widths=np.array([r['FWHM_IMAGE'] for _,r,_ in pre]);grid=np.arange(max(1,float(widths.min())),min(15,float(widths.max()))+.05,.05)
    density=np.exp(-.5*((grid[:,None]-widths[None,:])/.2)**2).sum(axis=1)
    mode=float(grid[np.argmax(density)])
    narrow=[a for a in pre if abs(a[1]['FWHM_IMAGE']-mode)<=max(.3,.2*mode)]
    # Fixed reference-position coverage; never rank by resulting CLASS_STAR.
    narrow.sort(key=lambda a:-a[1]['FLUX_AUTO']/a[1]['FLUXERR_AUTO'])
    pool=narrow[:100];chosen=[]
    if pool:
        chosen=[pool.pop(0)]
        while pool and len(chosen)<60:
            k=max(range(len(pool)),key=lambda j:min(np.linalg.norm(pos[pool[j][0]]-pos[c[0]]) for c in chosen))
            chosen.append(pool.pop(k))
    accepted=[];examined=[]
    for i,r,g in chosen:
        pr=profile(r,data,weight);entry={'number':int(r['NUMBER']),'x':pos[i,0],'y':pos[i,1],'ra':r['XWIN_WORLD'],'dec':r['YWIN_WORLD'],'FWHM_IMAGE':r['FWHM_IMAGE'],'flux':r['FLUX_AUTO'],'snr':r['FLUX_AUTO']/r['FLUXERR_AUTO'],**pr}
        examined.append(entry)
        if pr['ok']:accepted.append(entry)
        if len(accepted)>=30:break
    out.update(mode_fwhm_pixels=mode,examined=examined,samples=accepted,n=len(accepted))
    if len(accepted)<10:return out
    vals=np.array([r['FWHM_IMAGE']*scale for r in accepted]);rng=np.random.RandomState(31018)
    boots=np.median(vals[rng.randint(len(vals),size=(1000,len(vals)))],axis=1);ci=np.percentile(boots,[2.5,97.5]);med=float(np.median(vals))
    pp=np.array([[r['x'],r['y']] for r in accepted]);spread=np.ptp(pp,axis=0);coverage_pos=pos[search_mask] if local_cells and search_mask is not None else pos;cells=(pp[:,0]>np.median(coverage_pos[:,0])).astype(int)+2*(pp[:,1]>np.median(coverage_pos[:,1])).astype(int)
    variation=[]
    for ax in [0,1]:
        low=pp[:,ax]<=np.median(pp[:,ax]);a=vals[low];b=vals[~low]
        if min(len(a),len(b))>=5:
            delta=np.median(a[rng.randint(len(a),size=(1000,len(a)))],axis=1)-np.median(b[rng.randint(len(b),size=(1000,len(b)))],axis=1)
            interval=np.percentile(delta,[2.5,97.5]);variation.append({'axis':ax,'difference':float(np.median(a)-np.median(b)),'ci':interval,'clear':bool((interval[0]>0 or interval[1]<0) and abs(np.median(a)-np.median(b))>.1*med)})
    spatial=any(v['clear'] for v in variation)
    precision=(ci[1]-ci[0])/2<=.1*med;coverage=bool(min(spread)>=100 and len(set(cells))>=3)
    out.update(seeing_arcsec=med,scatter_arcsec=1.4826*np.median(np.abs(vals-med)),ci95=ci,precision_pass=precision,spatial_coverage_pass=coverage,spatial_variation=variation,clear_spatial_variation=spatial)
    if precision and coverage and not spatial:out['status']='SEEING_MEASURED'
    elif spatial:out['status']='SEEING_SPATIAL_VARIATION_REQUIRES_LOCAL_CELLS'
    return out

def old_seeing(v):
    dest=P/('state/initial_seeing_%02d.json'%v)
    if dest.exists():return json.load(dest.open())
    cat=catread(OLD/('catalogs/window_%02d.auto.fits'%v))
    with fits.open(str(OLD/('inputs/window_%02d.fits'%v)),memmap=True) as d, fits.open(str(OLD/('inputs/window_%02d.weight.fits'%v)),memmap=True) as w:
        scale=float(np.sqrt(abs(np.linalg.det(WCS(d[0].header).pixel_scale_matrix)))*3600)
        result=seeing(cat,d[0].data,w[0].data,scale,'reused_local_crop_var%d'%v)
    dump('state/initial_seeing_%02d.json'%v,result)
    print('INITIAL_SEEING',v,result['status'],result.get('n',0),result.get('seeing_arcsec'),flush=True)
    return result

if __name__=='__main__' and sys.argv[1]=='initial':
    for v in [2]+[x for x in range(21) if x!=2]:old_seeing(v)
    dump('state/initial_resource.json',{'wall_s':time.monotonic()-T0,'cpu_s':time.process_time(),'maxrss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'original_pixels_read':0,'reuse':'Existing local crops and detection catalogues; no classifier used in seeing selection'})
