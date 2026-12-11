from cal_core import *
from run_budget import checkpoint
checkpoint()
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
states={v:json.load((P/('state/window_%02d_s2049.json'%v)).open()) for v in range(21) if (P/('state/window_%02d_s2049.json'%v)).exists()}
fig,axes=plt.subplots(3,7,figsize=(21,11),layout='constrained')
evidence=[]
for v,ax in enumerate(axes.flat):
    if v not in states:ax.set_title("var%d NOT_COMPLETED"%v);ax.axis("off");continue
    st=states[v];cat=st['catalog'];cc=sky(cat);ds=sep(cc[:,0],cc[:,1],SEED[0],SEED[1]);ids=np.argsort(ds)[:2];r=cat[int(ids[0])]
    with fits.open(str(P/('inputs/v%02d_s2049.fits'%v)),memmap=True) as f,fits.open(str(P/('inputs/v%02d_s2049.weight.fits'%v)),memmap=True) as w:
        x,y=WCS(f[0].header).all_world2pix(SEED[0],SEED[1],0);x=float(x);y=float(y);ix=int(round(x));iy=int(round(y));rad=24
        x0=max(0,ix-rad);x1=min(f[0].data.shape[1],ix+rad+1);y0=max(0,iy-rad);y1=min(f[0].data.shape[0],iy+rad+1)
        a=np.array(f[0].data[y0:y1,x0:x1],float);ww=w[0].data[y0:y1,x0:x1];valid=np.isfinite(a)&np.isfinite(ww)&(ww>0)
        bg=float(np.median(a[valid]));rms=max(float(1.4826*np.median(np.abs(a[valid]-bg))),1e-9)
        display=np.arcsinh((a-bg)/(2*rms));display[~valid]=np.nan
        cmap=plt.get_cmap('gray').copy();cmap.set_bad('#163442')
        ax.imshow(display,origin='lower',cmap=cmap,vmin=-1,vmax=3,interpolation='nearest')
        ax.add_patch(Circle((x-x0,y-y0),5,fill=False,color='#ecac46',ls='--',lw=1))
        unique=bool(ds[ids[0]]<=.8 and ds[ids[1]]>max(.8,2*ds[ids[0]]))
        if unique:ax.plot(r['X_IMAGE']-1-x0,r['Y_IMAGE']-1-y0,'+',color='#57ddf0',ms=9,mew=1)
        ax.set_title('var%d%s\nnearest %.2f / second %.2f arcsec'%(v,' reference' if v==2 else '',ds[ids[0]],ds[ids[1]]),fontsize=10)
        ax.set_xticks([]);ax.set_yticks([])
        ax.set_xlabel('WCS candidate only' if not unique else 'Unique WCS candidate',fontsize=9)
        evidence.append({'var':v,'raw_image':PRODUCTS[v]['science']['path'],'cached_crop':str(P/('inputs/v%02d_s2049.fits'%v)),'crop_bounds_in_cached_image':[y0,y1,x0,x1],'seed_pixel':[x,y],'nearest_separation_arcsec':ds[ids[0]],'second_separation_arcsec':ds[ids[1]],'unique_seed_candidate':unique,'number':r['NUMBER'],'stretch':'asinh((I-median)/(2*1.4826MAD)), display [-1,3]; no smoothing; invalid weight pixels blue','background':bg,'rms':rms,'seeing_status':st['seeing']['status'],'seeing_arcsec':st['seeing'].get('seeing_arcsec')})
fig.suptitle('Source 18 local identity check | dashed ring: seed; cyan cross: unique catalog detection\nSame display transform; unregistered pixels; no variability inference',fontsize=12)
fig.savefig(str(P/'products/TARGET_STAMP_REVIEW.png'),dpi=130)
# Save three readable strip views of the same plotted axes for actual identity review.
from matplotlib.transforms import Bbox
fig.canvas.draw()
for row in range(3):
    boxes=[ax.get_tightbbox(fig.canvas.get_renderer()).transformed(fig.dpi_scale_trans.inverted()) for ax in axes[row]]
    box=Bbox.union(boxes).expanded(1.01,1.04)
    fig.savefig(str(P/('products/TARGET_STAMP_REVIEW_%d.png'%row)),dpi=130,bbox_inches=box)
plt.close(fig)
dump('products/TARGET_STAMP_REVIEW.json',evidence)
print('STAMPS_READY',[(e['var'],e['unique_seed_candidate']) for e in evidence],flush=True)
checkpoint(save=True)
