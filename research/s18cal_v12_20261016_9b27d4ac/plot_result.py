"""Plot only the measured/calibrated rows; no scientific recomputation."""
import csv,json,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
SKILL=Path('REDACTED_LOCAL_PATH/.codex/plugins/cache/astra-local/cumcm-astra/0.9.0+codex.20260911174525/skills/nature-figure/scripts')
sys.path.insert(0,str(SKILL))
from audit_panel_alignment import require_matplotlib_panel_alignment
P=Path(sys.argv[1]);rows=json.loads((P/'SOURCE18_CALIBRATED.json').read_text(encoding='utf-8'))
# Evidence contract: upper panel shows measured input; lower panel shows which
# image-scale corrections were calculable. These data do not prove variability.
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans','Arial'],'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42,'svg.fonttype':'none','legend.frameon':False})
fig,axes=plt.subplots(2,1,figsize=(11,7.8),sharex=True,layout='constrained')
for t in rows:
    v=t['window_var']
    if t['old_F_raw'] is not None:
        axes[0].plot(v,t['old_F_raw'],'o',mfc='none',mec='#a6afb5',ms=5)
    if t['F_raw'] is not None:
        axes[0].errorbar(v,t['F_raw'],yerr=t['sigma_formal'],fmt='o',color='#25678a',ms=4,capsize=2)
    if t['F_raw'] is None and t.get('candidate_F_raw') is not None:
        axes[0].errorbar(v,t['candidate_F_raw'],yerr=t['candidate_sigma_formal'],fmt='D',mfc='none',mec='#25678a',ecolor='#25678a',ms=5,capsize=2)
    candidate_only=t['f_cal'] is None and t.get('candidate_f_cal_diagnostic') is not None
    val=t['candidate_f_cal_diagnostic'] if candidate_only else t['f_cal']
    if val is not None:
        ref=v==2;passed=t['CAL_STATUS']=='PASS_NUMERICAL_CALIBRATION'
        color='#6e777d' if ref else '#25678a' if passed else '#ba783b'
        marker='D' if candidate_only else 's' if ref else 'o' if passed else '^'
        axes[1].errorbar(v,val,yerr=t['candidate_sigma_formal_scaled'] if candidate_only else t['sigma_formal_scaled'],fmt=marker,color=color,mfc='none' if candidate_only else color,ms=5,capsize=3)
        axes[1].errorbar(v,val,yerr=t['candidate_sigma_cal_component'] if candidate_only else t['sigma_cal_component'],fmt='none',ecolor='#24282b',capsize=5,lw=1.6)
    else:axes[1].plot(v,.035,'x',color='#a24641',transform=axes[1].get_xaxis_transform())
axes[0].set_title('a  Source 18: measured AUTO flux',loc='left',fontweight='bold')
axes[0].set_ylabel('Instrumental flux (image units)')
axes[0].plot([],[],'o',mfc='none',mec='#a6afb5',label='Previous crop / preserved provenance')
axes[0].plot([],[],'o',color='#25678a',label='New common-background measurement')
axes[0].plot([],[],'D',mfc='none',mec='#25678a',label='New candidate; association uncertainty unresolved')
axes[0].legend(loc='upper left',fontsize=9)
axes[1].set_title('b  Relative calibration on the var2 scale — diagnostic only',loc='left',fontweight='bold')
axes[1].set_ylabel('Relative flux (var2 units)')
axes[1].set_xlabel('Image/window ID; TIME_UNKNOWN — independent epochs not established')
legend_entries=[('s','#6e777d','Reference scale only'),('D','#ba783b','Candidate correction: not certified'),('x','#a24641','No estimate')]
if any(t['f_cal'] is not None and t['CAL_STATUS']=='PASS_NUMERICAL_CALIBRATION' for t in rows):legend_entries.insert(1,('o','#25678a','Numerical precision passed'))
if any(t['f_cal'] is not None and t['CAL_STATUS']=='FAIL_PRECISION_OR_PREDICTION' for t in rows):legend_entries.insert(1,('^','#ba783b','Precision failed: diagnostic estimate'))
for marker,color,label in legend_entries:
    axes[1].plot([],[],marker,color=color,mfc='none' if marker=='D' else color,label=label)
axes[1].legend(loc='upper right',fontsize=9,ncol=1)
for ax in axes:
    ax.grid(False);ax.set_xlim(-.5,20.5)
    ax.margins(y=.35)
axes[1].grid(False)
axes[1].set_xticks(range(21))
fig.suptitle('S18-CAL-v1.2 | partial result: 5 image regions measured, 16 stopped by read quota\n0 nonreference windows passed all calibration precision requirements',fontsize=12)
fig.supxlabel('Thin bars: SExtractor formal error only. Black caps: calibration component. Total uncertainty unverified.',fontsize=9)
require_matplotlib_panel_alignment(fig,json_out=str(P/'SOURCE18_RESULT.alignment.json'),overlay_svg=str(P/'SOURCE18_RESULT.alignment.svg'),tolerance_pt=1.5,gutter_tolerance_pt=1.5,strict=True)
fig.savefig(P/'SOURCE18_RESULT.png',dpi=300)
fig.savefig(P/'SOURCE18_RESULT.pdf')
fig.savefig(P/'SOURCE18_RESULT.svg')
plt.close(fig)
