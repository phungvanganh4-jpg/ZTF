from pathlib import Path
p=Path(__file__).resolve().parent
core=(p/'cal_core.py').read_text(encoding='utf-8')
# For a local seeing subregion, its own spatial centre defines coverage.
core=core.replace('cells=(pp[:,0]>np.median(pos[:,0])).astype(int)+2*(pp[:,1]>np.median(pos[:,1])).astype(int)', 'coverage_pos=pos if search_mask is None else pos[search_mask];cells=(pp[:,0]>np.median(coverage_pos[:,0])).astype(int)+2*(pp[:,1]>np.median(coverage_pos[:,1])).astype(int)')
# Keep prior global region rule untouched: the fix applies only when explicitly requested by local_cells.
core=core.replace('def seeing(cat,data,weight,scale,tag,search_mask=None):','def seeing(cat,data,weight,scale,tag,search_mask=None,local_cells=False):')
core=core.replace('coverage_pos=pos if search_mask is None else pos[search_mask]', 'coverage_pos=pos[search_mask] if local_cells and search_mask is not None else pos')
(p/'cal_core.py').write_text(core,encoding='utf-8')
pipe=(p/'cal_pipeline.py').read_text(encoding='utf-8')
mark="    else:\n        name=pilot;cat=enrich(v,level,name,cat,inf)"
block='''    elif see['status']=='SEEING_SPATIAL_VARIATION_REQUIRES_LOCAL_CELLS':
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
        name=pilot;cat=enrich(v,level,name,cat,inf)'''
assert mark in pipe;pipe=pipe.replace(mark,block)
pipe=pipe.replace("'status':'MEASURED' if see['status']=='SEEING_MEASURED' else see['status']", "'status':'MEASURED' if see['status'] in ['SEEING_MEASURED','SEEING_MEASURED_LOCAL_CELLS'] else see['status']")
(p/'cal_pipeline.py').write_text(pipe,encoding='utf-8')
