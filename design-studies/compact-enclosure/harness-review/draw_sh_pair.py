#!/usr/bin/env python3
"""Private owner inspection image from the two downloaded CAD solids."""
import os
from pathlib import Path

HERE=Path(__file__).resolve().parent
PRIVATE=HERE/'private-jst-cad'
os.environ.setdefault('MPLCONFIGDIR',str(PRIVATE/'.matplotlib'))
os.environ.setdefault('XDG_CACHE_HOME',str(PRIVATE/'.cache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle
import trimesh

header=trimesh.load_mesh(PRIVATE/'JST-SH-header-registered.stl')
housing=trimesh.load_mesh(PRIVATE/'JST-SH-housing-registered-B.stl')
fig,axes=plt.subplots(2,1,figsize=(11,7.5),sharex=True,sharey=True)
for ax,travel in zip(axes,(0,1)):
    moved=housing.copy();moved.apply_translation([0,travel,0])
    for mesh,color,name in [(header,'#166a9d','JST board header'),(moved,'#d27912','JST cable housing')]:
        lines=trimesh.intersections.mesh_plane(mesh,[1,0,0],[32,0,0])
        ax.add_collection(LineCollection(lines[:,:,[1,2]],colors=color,linewidths=2,label=name))
    ax.add_patch(Rectangle((10.375,0),3.25,1.2,facecolor='#da6e79',edgecolor='#942738',alpha=.6,label='U4 maximum body + 0.1 mm solder scenario'))
    ax.axhline(0,color='#4c5965',linewidth=2)
    ax.set(xlim=(2.9,14),ylim=(-.2,3.65),aspect='equal',ylabel='Height above PCB (mm)',title='Fully mated, nominal position' if travel==0 else '1 mm straight withdrawal: housing crosses U4 envelope')
    ax.grid(alpha=.15)
    if travel==0:
        ax.annotate('',xy=(10.375,3.13),xytext=(10.075,3.13),arrowprops={'arrowstyle':'|-|','color':'#505050'})
        ax.text(10.225,3.22,'0.30 mm nominal gap',ha='center',fontsize=9)
    else:
        ax.annotate('withdrawal +Y',xy=(11.3,2.2),xytext=(9.2,2.2),arrowprops={'arrowstyle':'->','color':'#a25c0c'},color='#a25c0c')
axes[0].legend(loc='upper left',bbox_to_anchor=(0,1.43),frameon=False,fontsize=9)
axes[-1].set_xlabel('Native PCB Y coordinate (mm); section at X = 32 mm')
fig.suptitle('J2 cable housing and U4 — actual JST solids, nominal alignment',fontsize=14,y=.98)
fig.text(.5,.025,'Maximum U4 envelope is not the exact IC solid. Tolerances and the full service path remain unqualified.',ha='center',fontsize=10,color='#9a3737')
fig.subplots_adjust(left=.08,right=.98,bottom=.12,top=.79,hspace=.36)
fig.savefig(PRIVATE/'SH-U4-nominal-section.png',dpi=180)
print('Saved private SH-U4-nominal-section.png')
