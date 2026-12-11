from cal_core import *
from scipy.ndimage import label
from run_budget import checkpoint, guarded_run
READ_LIMIT_FILE=P/'state/READ_BUDGET.json'
READ_LEDGER=P/'state/pixel_reads.json'
def budget():
    if not READ_LIMIT_FILE.exists():
        dump('state/READ_BUDGET.json',{'limit_bytes':268435456,'prior_source_pixel_bytes':139638700,'status':'UNCHANGED_PENDING_EXPLICIT_EXTENSION','H':'UNKNOWN'})
    return json.load(READ_LIMIT_FILE.open())
def used():return json.load(READ_LEDGER.open()) if READ_LEDGER.exists() else {'new_original_pixel_bytes':0,'reads':[]}
def readrect(meta,bounds):
    checkpoint()
    d=used();b=budget();y0,y1,x0,x1=bounds;n=(y1-y0)*(x1-x0)*4
    if b['billable_baseline_bytes']+d['new_original_pixel_bytes']+n>b['limit_bytes']:
        raise RuntimeError('PIXEL_BUDGET_STOP')
    p=Path(meta['path']);st=p.stat();assert st.st_size==meta['bytes'] and st.st_mtime_ns==meta['mtime_ns'],'INPUT_CHANGED'
    assert meta['bitpix']==-32
    # Reserve the complete rectangle before I/O: an interrupted read is never lost.
    d['new_original_pixel_bytes']+=n
    d['reads'].append({'path':str(p),'bounds_y0_y1_x0_x1':bounds,'bytes':n,'accounting':'FULL_RECTANGLE_RESERVED_BEFORE_READ'})
    with READ_LEDGER.open('w') as f:json.dump(d,f,indent=2)
    a=np.empty((y1-y0,x1-x0),np.float32);rowbytes=(x1-x0)*4
    with p.open('rb',buffering=0) as f:
        for j,y in enumerate(range(y0,y1)):
            f.seek(meta['data_offset']+4*(y*meta['shape'][1]+x0));raw=f.read(rowbytes)
            assert len(raw)==rowbytes;a[j]=np.frombuffer(raw,dtype='>f4')
    h=fits.Header.fromstring(meta['header_cards'],sep='');a*=float(h.get('BSCALE',1));a+=float(h.get('BZERO',0))
    return a,h

def refbounds(level):
    x,y=PRODUCTS[2]['science']['target_xy'];ny,nx=PRODUCTS[2]['science']['shape'];half=(level-1)//2
    if level==1025:return [max(0,int(round(y))-half),min(ny,int(round(y))+half+1),max(0,int(round(x))-half),min(nx,int(round(x))+half+1)]
    x0=max(0,min(int(round(x))-half,nx-level));y0=max(0,min(int(round(y))-half,ny-level))
    return [y0,y0+level,x0,x0+level]
def region(v,level):
    bounds=refbounds(level);y0,y1,x0,x1=bounds
    hr=fits.Header.fromstring(PRODUCTS[2]['science']['header_cards'],sep='');wr=WCS(hr)
    h=fits.Header.fromstring(PRODUCTS[v]['science']['header_cards'],sep='');w=WCS(h)
    xx=np.array([x0,x1,x0,x1,(x0+x1)/2,(x0+x1)/2,x0,x1]);yy=np.array([y0,y0,y1,y1,y0,y1,(y0+y1)/2,(y0+y1)/2])
    ra,dec=wr.all_pix2world(xx,yy,0);px,py=w.all_world2pix(ra,dec,0)
    ny,nx=PRODUCTS[v]['science']['shape']
    # One background mesh buffer, parent-grid-aligned lower origin and outer extent.
    bx0=max(0,int(math.floor((px.min()-256)/256))*256);by0=max(0,int(math.floor((py.min()-256)/256))*256)
    bx1=min(nx,int(math.ceil((px.max()+256)/256))*256);by1=min(ny,int(math.ceil((py.max()+256)/256))*256)
    return [by0,by1,bx0,bx1]
def prepare(v,level):
    key='v%02d_s%d'%(v,level);path=P/('inputs/'+key+'.fits');wp=P/('inputs/'+key+'.weight.fits');bp=P/('state/'+key+'_region.json')
    if bp.exists():return key,json.load(bp.open())
    bounds=region(v,level);y0,y1,x0,x1=bounds
    # Check full pair before reading either member, so a budget stop leaves no orphan pair.
    n=(y1-y0)*(x1-x0)*8;d=used();b=budget()
    if b.get('billable_baseline_bytes',b['prior_source_pixel_bytes'])+d['new_original_pixel_bytes']+n>b['limit_bytes']:raise RuntimeError('PIXEL_BUDGET_STOP pair=%d remaining=%d'%(n,b['limit_bytes']-b.get('billable_baseline_bytes',b['prior_source_pixel_bytes'])-d['new_original_pixel_bytes']))
    data,h=readrect(PRODUCTS[v]['science'],bounds);weight,wh=readrect(PRODUCTS[v]['weight'],bounds)
    bad=~np.isfinite(data)|~np.isfinite(weight)|(weight<=0);weight[bad]=0;data[~np.isfinite(data)]=0
    for header in [h,wh]:header['CRPIX1']-=x0;header['CRPIX2']-=y0
    fits.writeto(str(path),data,h);fits.writeto(str(wp),weight,wh)
    inf={'var':v,'scale':level,'bounds':bounds,'search_reference_bounds':refbounds(level),'parent_grid_step':256,'background_buffer_pixels':256,'same_sky_reference':2,'bytes':n}
    dump('state/'+key+'_region.json',inf)
    return key,inf
def sexrun(v,level,seeing_value,pilot=False,tag='final'):
    key,inf=prepare(v,level);name=key+'_'+tag;catp=P/('catalogs/'+name+'.fits');record=P/('state/'+name+'_command.json')
    if record.exists() and catp.exists():
        rec=json.load(record.open())
        assert rec['returncode']==0 and rec.get('measured_seeing')==seeing_value,'REUSE_CONFIG_MISMATCH'
        return name,catread(catp),inf
    if not (P/'config/local_auto.sex').exists():
        for name0 in ['local_auto.sex','default.nnw']:shutil.copyfile(OLD/'config'/name0,P/'config'/name0)
        for pi in [True,False]:
            vals=[k for k in PARAMS if not(pi and k=='CLASS_STAR')]
            with (P/('config/'+('pilot' if pi else 'final')+'.param')).open('x') as f:f.write('\n'.join(vals)+'\n')
    h=fits.Header.fromstring(PRODUCTS[v]['science']['header_cards'],sep='');scale=float(np.sqrt(abs(np.linalg.det(WCS(h).pixel_scale_matrix)))*3600)
    seg=P/('catalogs/'+name+'.seg.fits');back=P/('catalogs/'+name+'.back.fits')
    cmd=[SEX,str(P/('inputs/'+key+'.fits')),'-c',str(P/'config/local_auto.sex'),'-CATALOG_NAME',str(catp),'-CATALOG_TYPE','FITS_1.0','-PARAMETERS_NAME',str(P/('config/'+('pilot' if pilot else 'final')+'.param')),'-STARNNW_NAME',str(P/'config/default.nnw'),'-WEIGHT_TYPE','MAP_WEIGHT','-WEIGHT_IMAGE',str(P/('inputs/'+key+'.weight.fits')),'-CHECKIMAGE_TYPE','SEGMENTATION,BACKGROUND','-CHECKIMAGE_NAME',str(seg)+','+str(back),'-WRITE_XML','N','-NTHREADS','1','-VERBOSE_TYPE','QUIET','-DETECT_MINAREA','5','-DETECT_THRESH','1.5','-ANALYSIS_THRESH','1.5','-THRESH_TYPE','RELATIVE','-FILTER','N','-CLEAN','Y','-DEBLEND_NTHRESH','32','-DEBLEND_MINCONT','0.005','-BACK_SIZE','256','-BACK_FILTERSIZE','3','-BACKPHOTO_TYPE','GLOBAL','-PHOT_AUTOPARAMS','2.5,3.5','-PHOT_AUTOAPERS','0,0','-GAIN',str(float(h['GAIN'])),'-GAIN_KEY','GAIN','-SATUR_LEVEL',str(float(h['SATURATE'])),'-SATUR_KEY','SATURATE','-PIXEL_SCALE',str(scale),'-MAG_ZEROPOINT','0']
    if not pilot:
        assert seeing_value is not None and seeing_value>0
        cmd+=['-SEEING_FWHM',str(float(seeing_value))]
    dump('state/'+name+'_attempt.json',{'command':cmd,'measured_seeing':seeing_value,'timeout_s':300,'start_unix':time.time()})
    result=guarded_run(cmd,P/('logs/'+name+'.log'),300)
    dump('state/'+name+'_command.json',{'command':cmd,**result,'classifier_in_pilot':False,'measured_seeing':seeing_value})
    assert result['returncode']==0,'SEX_FAILED_'+name+'_'+str(result)

    return name,catread(catp),inf
def searchmask(cat):
    h=fits.Header.fromstring(PRODUCTS[2]['science']['header_cards'],sep='');w=WCS(h);cc=sky(cat);x,y=w.all_world2pix(cc[:,0],cc[:,1],0)
    return x,y
def enrich(v,level,name,cat,inf):
    key='v%02d_s%d'%(v,level)
    with fits.open(str(P/('inputs/'+key+'.weight.fits')),memmap=True) as hd, fits.open(str(P/('inputs/'+key+'.fits')),memmap=True) as im,fits.open(str(P/('catalogs/'+name+'.seg.fits')),memmap=True) as ss:
        weight=hd[0].data;data=im[0].data;seg=ss[0].data;pos=xy(cat);nn=cKDTree(pos).query(pos,k=2)[0][:,1]
        scale=float(np.sqrt(abs(np.linalg.det(WCS(im[0].header).pixel_scale_matrix)))*3600)
        rx,ry=searchmask(cat);y0,y1,x0,x1=refbounds(level)
        # Connected positive-weight component at the target. No adjacent detector region is imported.
        comp,ncomp=label(np.isfinite(weight)&(weight>0));tx,ty=WCS(im[0].header).all_world2pix(SEED[0],SEED[1],0);tx=int(round(float(tx)));ty=int(round(float(ty)))
        targetlab=comp[max(0,min(weight.shape[0]-1,ty)),max(0,min(weight.shape[1]-1,tx))]
        if targetlab==0:
            near=comp[max(0,ty-5):ty+6,max(0,tx-5):tx+6];labs,ct=np.unique(near[near>0],return_counts=True);targetlab=labs[np.argmax(ct)] if len(labs) else -1
        edge=distance_transform_edt(weight>0)
        for i,r in enumerate(cat):
            g=geom(r,weight,seg);r.update(g);r['nearest_detection_pixels']=nn[i];r['isolation_pass']=bool(nn[i]>=2*g['a_pix']) if g['a_pix']>0 else False
            ix=max(0,min(weight.shape[1]-1,int(round(pos[i,0]))));iy=max(0,min(weight.shape[0]-1,int(round(pos[i,1]))))
            r['edge_distance_pix']=float(edge[iy,ix]);r['reference_x']=rx[i];r['reference_y']=ry[i]
            r['in_search']=bool(x0<=rx[i]<x1 and y0<=ry[i]<y1);r['same_continuous_coverage']=bool(comp[iy,ix]==targetlab and targetlab>0)
            r['target_or_associated_neighbour']=bool(excluded(r,max(10.,2*g['a_pix']*scale)))
            r['mag_valid']=bool(finite(r['MAG_AUTO']) and r['MAG_AUTO']<=50)
            r['basic_snr']=r['FLUX_AUTO']/r['FLUXERR_AUTO'] if r['FLUXERR_AUTO']>0 else float('nan')
            r['quality_geometry']=bool((int(r['FLAGS'])&255)==0 and g['aperture_support'] and g['segmentation_clean'] and r['isolation_pass'] and r['same_continuous_coverage'])
            r['zero_quality']=bool(r['mag_valid'] and r['FLUX_AUTO']>0 and r['FLUXERR_AUTO']>0 and r['SNR_WIN']>20 and r['basic_snr']>20 and r.get('CLASS_STAR',0)>=.7 and r['quality_geometry'] and r['in_search'] and not r['target_or_associated_neighbour'])
            r['check_quality']=bool(r['mag_valid'] and r['FLUX_AUTO']>0 and r['FLUXERR_AUTO']>0 and r['basic_snr']>=5 and r.get('CLASS_STAR',0)>=.7 and r['quality_geometry'] and r['in_search'] and not r['target_or_associated_neighbour'])
            # Explicit conservative wing/diffraction screening from the real local profile.
            if r['zero_quality'] or r['check_quality']:
                pr=profile(r,data,weight);r['profile_screen']=pr;r['zero_quality'] &= pr['ok'];r['check_quality'] &= pr['ok']
        del comp,edge
    return cat
def process(v,level):
    state=P/('state/window_%02d_s%d.json'%(v,level))
    if state.exists():
        existing=json.load(state.open())
        if existing['status']=='MEASURED' and existing['seeing']['status']=='SEEING_MEASURED':return existing
        raise RuntimeError('INCOMPLETE_STATE_MUST_NOT_BE_REUSED')
    key,inf=prepare(v,level)
    pilot,cat,_=sexrun(v,level,None,True,'pilot')
    with fits.open(str(P/('inputs/'+key+'.fits')),memmap=True) as im,fits.open(str(P/('inputs/'+key+'.weight.fits')),memmap=True) as ww:
        rx,ry=searchmask(cat);y0,y1,x0,x1=refbounds(level);inside=(rx>=x0)&(rx<x1)&(ry>=y0)&(ry<y1)
        scale=float(np.sqrt(abs(np.linalg.det(WCS(im[0].header).pixel_scale_matrix)))*3600)
        see=seeing(cat,im[0].data,ww[0].data,scale,key,inside)
    dump('state/'+key+'_seeing_before_final.json',see)
    if see['status']=='SEEING_MEASURED':
        name,cat,inf=sexrun(v,level,see['seeing_arcsec'],False,'final_retry1' if v==3 else 'final')
        cat=enrich(v,level,name,cat,inf)
    elif see['status']=='SEEING_SPATIAL_VARIATION_REQUIRES_LOCAL_CELLS':
        # The mandated local alternative, on the same pixels and AUTO/background setup.
        # Seeing affects CLASS_STAR only; flux and identity must match the pilot exactly.
        rx,ry=searchmask(cat);y0,y1,x0,x1=refbounds(level)
        cx=(x0+x1)/2;cy=(y0+y1)/2
        cell_id=(rx>=cx).astype(int)+2*(ry>=cy).astype(int)
        cells=[];validated=set()
        for cell in range(4):
            mask=inside&(cell_id==cell)
            with fits.open(str(P/('inputs/'+key+'.fits')),memmap=True) as im,fits.open(str(P/('inputs/'+key+'.weight.fits')),memmap=True) as ww:
                ss=seeing(cat,im[0].data,ww[0].data,scale,key+'_cell%d'%cell,mask,local_cells=True)
            dump('state/'+key+'_cell%d_seeing.json'%cell,ss);cells.append(ss)
            if ss['status']!='SEEING_MEASURED':continue
            nm,cc,_=sexrun(v,level,ss['seeing_arcsec'],False,'final_cell%d'%cell)
            assert len(cc)==len(cat),'LOCAL_CLASSIFIER_CATALOG_CHANGED'
            for i,r in enumerate(cc):
                assert r['NUMBER']==cat[i]['NUMBER'] and r['FLUX_AUTO']==cat[i]['FLUX_AUTO'],'LOCAL_CLASSIFIER_PHOTOMETRY_CHANGED'
                if cell_id[i]==cell:cat[i]['CLASS_STAR']=r['CLASS_STAR'];cat[i]['local_seeing_arcsec']=ss['seeing_arcsec']
            validated.add(cell)
        name=pilot;cat=enrich(v,level,name,cat,inf)
        for i,r in enumerate(cat):
            if cell_id[i] not in validated:r['zero_quality']=False;r['check_quality']=False
        see['local_cells']=cells;see['valid_local_cells']=sorted(validated)
        see['status']='SEEING_MEASURED_LOCAL_CELLS' if validated else 'SEEING_UNRESOLVED_LOCAL_CELLS'
    else:
        name=pilot;cat=enrich(v,level,name,cat,inf)
        for r in cat:r['zero_quality']=False;r['check_quality']=False
    out={'var':v,'scale':level,'name':name,'region':inf,'seeing':see,'catalog':cat,'n_zero_candidates':sum(r['zero_quality'] for r in cat),'n_dim_candidates':sum(r['check_quality'] and not r['zero_quality'] for r in cat),'status':'MEASURED' if see['status'] in ['SEEING_MEASURED','SEEING_MEASURED_LOCAL_CELLS'] else see['status']}
    dump('state/window_%02d_s%d.json'%(v,level),out)
    print('WINDOW',v,'SCALE',level,'SEEING',see['status'],see.get('n',0),see.get('seeing_arcsec'),'CONTROL_POOL',out['n_zero_candidates'],flush=True)
    return out
def reference():
    records=[];chosen=None;reason=''
    for scale in [1025,2049,3073]:
        try:r=process(2,scale)
        except Exception as exc:reason=repr(exc);print('REFERENCE_STOP',scale,reason,flush=True);break
        records.append({'scale':scale,'seeing':r['seeing']['status'],'pool':r['n_zero_candidates']});chosen=scale
        if r['n_zero_candidates']>=60:break
    result={'scale':chosen,'levels':records,'stop_reason':reason,'source_id':18,'reference':2}
    # This state is new-run progress, updated only when an authorized budget continuation occurs.
    with (P/'state/REFERENCE_PLAN.json').open('w') as f:json.dump(result,f,indent=2)
    print('REFERENCE_PLAN',json.dumps(result),flush=True)
def windows():
    level=2049;fails=[]
    for v in [3]+list(range(5,21)):
        checkpoint()
        try:process(v,level)
        except Exception as exc:
            fails.append({'var':v,'error':repr(exc)})
            print('WINDOW_FAILED',v,repr(exc),flush=True)
            if any(x in repr(exc) for x in ['PIXEL_BUDGET_STOP','RESOURCE_BUDGET_STOP']):break
        with (P/'state/window_failures.json').open('w') as f:json.dump(fails,f,indent=2)
        checkpoint()
    # Preserve real pilot values when a final extraction is unresolved; not a final completion.
    for fail in fails:
        v=fail['var'];dst=P/('state/window_%02d_s2049.json'%v)
        if dst.exists():continue
        key='v%02d_s2049'%v;pc=P/('catalogs/'+key+'_pilot.fits')
        if not pc.exists():continue
        rec=json.load((P/('state/'+key+'_pilot_command.json')).open())
        if rec['returncode']!=0:continue
        inf=json.load((P/('state/'+key+'_region.json')).open());cat=catread(pc)
        cat=enrich(v,level,key+'_pilot',cat,inf)
        for r in cat:r['zero_quality']=False;r['check_quality']=False
        sf=P/('state/'+key+'_seeing_before_final.json');see=json.load(sf.open()) if sf.exists() else {'status':'SEEING_UNRESOLVED'}
        dump(str(dst),{'var':v,'scale':level,'name':key+'_pilot','region':inf,'seeing':see,'catalog':cat,'n_zero_candidates':0,'n_dim_candidates':0,'status':'PILOT_ONLY_FINAL_FAILED','failure':fail['error']})
    print('MEASUREMENT_STAGE_COMPLETE',flush=True)
if __name__=='__main__':
    try:windows()
    finally:checkpoint(save=True)
