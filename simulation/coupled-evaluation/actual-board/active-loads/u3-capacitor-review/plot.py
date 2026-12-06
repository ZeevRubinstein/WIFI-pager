"""Measured model traces and source capacitor curves; no invented response."""
from pathlib import Path
import json
import os
os.environ.setdefault('MPLCONFIGDIR','/private/tmp/pager-u3-mpl')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
c=json.loads((HERE/'contract.json').read_text());review=json.loads((HERE/'review.json').read_text())
fig,axes=plt.subplots(2,1,figsize=(11,8.5),gridspec_kw={'height_ratios':[2,1]},facecolor='#f8fafb')
colors=['#506b84','#0c8b86','#c27c30','#995279']
for case,color in zip(c['cases'],colors):
    path=HERE/(case['name']+'-20ns.npz')
    if not path.exists():continue
    with np.load(path) as d:
        t=d['time_s'];v=d['output_v'];mask=t>=.0008;t=t[mask];v=v[mask]
        # Retain both extrema per bin so a short peak is not hidden by decimation.
        width=max(1,len(t)//3000);indices=[]
        for start in range(0,len(t),width):
            q=v[start:start+width];indices.extend([start+int(q.argmin()),start+int(q.argmax())])
        indices=np.unique(indices)
        axes[0].plot(t[indices]*1000,v[indices],lw=.85,color=color,label=case['name'])
axes[0].axhline(3.0,color='#b32737',ls='--',lw=1,label='ESP32 module supply limits')
axes[0].axhline(3.6,color='#b32737',ls='--',lw=1)
axes[0].set_xlabel('Time after supply start (ms)');axes[0].set_ylabel('U3 output (V)');axes[0].set_xlim(.8,3)
axes[0].legend(loc='best',fontsize=8.5,ncol=2)
for ref,color in [('C32','#0c8b86'),('C30','#506b84')]:
    cap=c['capacitors'][ref];points=np.array(cap['curve']);mask=points[:,0]<=5
    axes[1].plot(points[mask,0],cap['nominal_f']*1e6*(1+points[mask,1]/100),color=color,
                 label=cap['mpn']+' · '+('C32/C33' if ref=='C32' else 'C30'))
    axes[1].plot(cap['bias_v'],cap['typical_f']*1e6,'o',color=color)
    axes[1].plot(cap['bias_v'],cap['stress_f']*1e6,'x',ms=8,color=color)
axes[1].set_xlabel('DC bias voltage (V)');axes[1].set_ylabel('Capacitance per part (µF)');axes[1].legend(fontsize=8.5)
for ax in axes:
    ax.set_facecolor('white');ax.spines[['top','right']].set_visible(False);ax.grid(alpha=.16)
fig.suptitle('U3 switching model: actual regulator nets with capacitor/load sensitivities',fontsize=13,x=.09,ha='left')
fig.text(.09,.055,'Curve: manufacturer typical data. Dots: frozen bias values. Crosses: declared tolerance/temperature sensitivity.',fontsize=8.5)
fig.text(.09,.029,'Unit model only: ideal VSYS source; no firmware/U2/U4, ESR/ESL, PCB parasitics or full-board qualification.',fontsize=8.5,color='#8a3e37')
fig.subplots_adjust(left=.09,right=.98,top=.93,bottom=.12,hspace=.34)
fig.savefig(HERE/'u3-capacitor-sensitivity.png',dpi=170)
print(HERE/'u3-capacitor-sensitivity.png')
