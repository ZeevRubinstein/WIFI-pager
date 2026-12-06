"""Actual exported geometry sections and the recorded beam sensitivity."""
from pathlib import Path
import os
import json
import numpy as np
import trimesh
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).parent/'.matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

H=Path(__file__).resolve().parent
R2=H.parent/'assembly-r2'


def main():
    report=json.loads((H/'validation.json').read_text())
    fig=plt.figure(figsize=(13,9.5))
    grid=fig.add_gridspec(2,2,height_ratios=[1.25,1.],hspace=.5,wspace=.22)
    for col,(label,root,depth) in enumerate([('Original R2',R2,26.5),('Thicker-retainer candidate',H,28.1)]):
        ax=fig.add_subplot(grid[0,col])
        paths={'Rear cover':root/('stl' if label=='Original R2' else 'inspection-stl')/'rear-shell-assembly.stl',
               'Retainer':root/('stl' if label=='Original R2' else 'inspection-stl')/'battery-retainer-1-assembly.stl',
               'Battery growth envelope':root/('inspection' if label=='Original R2' else 'inspection-stl')/'battery-growth.stl',
               'PCB':root/('inspection' if label=='Original R2' else 'inspection-stl')/'PCB.stl'}
        colors={'Rear cover':'#4d6578','Retainer':'#df8c21','Battery growth envelope':'#39845c','PCB':'#973c70'}
        for name,path in paths.items():
            mesh=trimesh.load(path,force='mesh')
            lines=trimesh.intersections.mesh_plane(mesh,[1,0,0],[18.5,0,0])[:,:,[1,2]]
            ax.add_collection(LineCollection(lines,colors=colors[name],linewidths=1.8,label=name))
        ax.set_xlim(0,54);ax.set_ylim(28.5,10.5);ax.set_aspect('equal')
        ax.set_title(f'{label}\n{depth:g} mm overall depth',loc='left',weight='bold',fontsize=12,pad=15)
        ax.set_xlabel('Board Y (mm)');ax.set_ylabel('Assembly Z (mm; rearward ↓)')
        ax.grid(alpha=.12)
        ax.text(.5,-.36,('2.4 mm retainer' if col==0 else '4.0 mm retainer')+' · 0.75 mm nominal PCB gap',
                transform=ax.transAxes,ha='center',fontsize=10)
        if col==0:ax.legend(loc='upper center',bbox_to_anchor=(.5,-.52),fontsize=9,ncol=2,frameon=False)
    ax=fig.add_subplot(grid[1,:])
    for name,label,color in [('R2','Original 2.4 mm retainer','#b84941'),('candidate','Candidate 4.0 mm retainer','#2778a5')]:
        rows=[r for r in report['beam_cases'] if r['design']==name and r['load_N']==10 and r['load_fraction']==.5]
        ax.plot([r['E_assumed_MPa'] for r in rows],[r['max_deflection_mm'] for r in rows],marker='o',label=label,color=color,linewidth=2)
    ax.axhline(.45,color='#4d6578',linestyle='--',label='0.45 mm available after 0.30 mm dimensional allowance')
    ax.set_xlabel('Assumed elastic modulus E (MPa)');ax.set_ylabel('Maximum deflection toward PCB (mm)')
    ax.set_title('Model sensitivity: 10 N at the centre of one retainer',loc='left',fontsize=12,weight='bold')
    ax.grid(alpha=.15);ax.set_ylim(0,1.2);ax.legend(fontsize=9,loc='upper right')
    fig.suptitle('Battery retention: more stiffness costs 1.6 mm of case depth',fontsize=15,weight='bold',y=.97)
    fig.text(.5,.025,'Actual STL sections at X=18.5. Same PCB position, 1 mm rear lining allowance and battery envelope.\n'
             'Beam material/support/load assumptions are unverified. No drop, creep, insert or printed-strength qualification.',ha='center',fontsize=10)
    fig.subplots_adjust(top=.89,bottom=.13,left=.075,right=.98)
    fig.savefig(H/'battery-retainer-review.png',dpi=160)
    plt.close(fig)


if __name__=='__main__':main()
