"""Compare retained model traces with the literal-cell analytical response."""
from pathlib import Path
import json
import os
os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-u8-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
data=json.loads((HERE/'overlays.json').read_text())
review=json.loads((HERE/'review.json').read_text())
fig,axes=plt.subplots(2,1,figsize=(11,8),sharex=True,gridspec_kw={'height_ratios':[2,1]},facecolor='#f7f9fa')
colors={'baseline-observer':'#b17040','25ps':'#a08565','12p5ps':'#8d64ad','6p25ps':'#6c8990','3p125ps':'#006d80'}
for name,item in data.items():
 t=np.array(item['time_s'])*1e9;y=np.array(item['observed_v']);a=np.array(item['analytic_v'])
 axes[0].plot(t,y,lw=1.2,color=colors[name],alpha=.7 if name!='3p125ps' else 1,label=name)
 axes[1].plot(t,y-a,lw=1.1,color=colors[name],alpha=.8,label=name)
axes[0].plot(t,a,color='#263238',lw=1.4,ls='--',label='Literal output-cell calculation')
axes[0].axhline(2.8,color='#52636a',ls=':',lw=1,label='2.8 V supply')
axes[0].set_ylabel('Output voltage (V)');axes[1].set_ylabel('Trace minus calculation (V)')
axes[1].set_xlabel('Time after observed internal drive edge (ns)')
axes[1].axhline(0,color='#59686d',lw=.7)
for ax in axes:
 ax.set_facecolor('white');ax.spines[['top','right']].set_visible(False);ax.grid(alpha=.16);ax.set_xlim(0,2)
axes[0].legend(loc='upper right',ncol=2,fontsize=8.5,frameon=True)
fig.suptitle('U8 model diagnosis: output ringing under the retained 15 pF test load',fontsize=14,x=.10,ha='left')
summary='; '.join(f'{name}: {c["waveform_rmse_v"]:.3f} V' for name,c in review['cases'].items())
fig.text(.10,.08,'First 2 ns waveform RMS error: '+summary,fontsize=8.5,color='#4c6066')
fig.text(.10,.045,'Unchanged TI model; component bench only. This does not qualify U8 or predict the real PCB/panel waveform.',fontsize=9,color='#4c6066')
fig.subplots_adjust(top=.91,bottom=.16,left=.10,right=.98,hspace=.22)
fig.savefig(HERE/'u8-output-cell.png',dpi=170)
print(HERE/'u8-output-cell.png')
