"""Plot retained solver output, explicitly stopping failed traces at their end."""
from pathlib import Path
import json
import os
os.environ.setdefault('MPLCONFIGDIR', '/private/tmp/pager-u3-bank-mpl')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent


def extrema_indices(values, bins=2400):
    step=max(1,len(values)//bins)
    indices=[0,len(values)-1]
    for start in range(0,len(values),step):
        window=values[start:start+step]
        indices += [start+int(window.argmin()),start+int(window.argmax())]
    return np.unique(indices)


fig, axes = plt.subplots(2,2,figsize=(12,7),sharex=True,
                         gridspec_kw={'height_ratios':[1.5,1]},facecolor='#f8fafb')
folders=[HERE/'rail-bank',HERE/'rail-bank/table-exact']
titles=['TI source through native ngspice TABLE conversion', 'Same points with exact linear TABLE translation']
for col,(folder,title) in enumerate(zip(folders,titles)):
    contract=json.loads((folder/'contract.json').read_text())
    for case,color in zip(contract['cases'],['#245c8c','#b35d23']):
        tag=case['name']+'-20ns'
        result=json.loads((folder/(tag+'.json')).read_text())
        with np.load(folder/(tag+'.npz')) as z:
            t=z['time_s']*1000;v=z['output_v']
            ix=extrema_indices(v)
            label=case['kind'].capitalize()+(' — completed' if result['completed'] else f' — stopped {t[-1]:.3f} ms')
            for row in range(2):
                axes[row,col].plot(t[ix],v[ix],lw=.9,color=color,label=label)
                if not result['completed']:axes[row,col].plot(t[-1],v[-1],'x',color=color,ms=8,mew=2)
    axes[0,col].set_title(title,fontsize=10,pad=10)
    axes[0,col].set_ylim(-.1,4)
    axes[1,col].set_ylim(2.9,3.8)
    for row in range(2):
        ax=axes[row,col]
        ax.axhline(3.6,color='#b32737',ls='--',lw=.8)
        ax.axhline(3.0,color='#b32737',ls='--',lw=.8)
        ax.axvline(.8,color='#697887',ls=':',lw=.8)
        ax.set_xlim(0,3)
        ax.set_facecolor('white')
        ax.spines[['top','right']].set_visible(False)
        ax.grid(alpha=.15)
    axes[0,col].legend(loc='lower right',fontsize=8)
    axes[1,col].set_xlabel('Time from supply start (ms)')
axes[0,0].set_ylabel('U3 output (V)')
axes[1,0].set_ylabel('Output detail (V)')
fig.suptitle('Native 3.3 V capacitor bank: incomplete model runs remain failures',
             x=.075,ha='left',fontsize=14)
fig.text(.075,.064,'× = solver stopped. No line is extended beyond recorded samples. Dotted line: declared post-startup screen begins.',fontsize=9)
fig.text(.075,.033,'Regulator unit study only: ideal VSYS and load; no actual firmware/U2/U4, ESR/ESL, thermal or full-board validation.',fontsize=9,color='#8a3e37')
fig.subplots_adjust(left=.075,right=.98,top=.89,bottom=.15,hspace=.16,wspace=.15)
fig.savefig(HERE/'rail-bank/native-bank-model-review.png',dpi=170)
print(HERE/'rail-bank/native-bank-model-review.png')
