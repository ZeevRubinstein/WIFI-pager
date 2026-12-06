#!/usr/bin/env python3
"""Private owner inspection: real PH STEP section, no illustrative substitutes."""
import os
from pathlib import Path
H=Path(__file__).resolve().parent;P=H/'private-jst-cad'
os.environ['MPLCONFIGDIR']=str(P/'.matplotlib');os.environ['XDG_CACHE_HOME']=str(P/'.cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle,Patch
import trimesh
import numpy as np

header=trimesh.load_mesh(P/'JST-PH-header-registered.stl')
housing=trimesh.load_mesh(P/'JST-PH-housing-registered.stl')
fig,axes=plt.subplots(2,1,figsize=(12,9.3))
fig.subplots_adjust(left=.08,right=.98,bottom=.11,top=.86,hspace=.40)
for ax,travel,title in zip(axes,[0,1.5],['Seated at nominal position','Straight withdrawal by 1.5 mm']):
    moved=housing.copy();moved.apply_translation([travel,0,0])
    for mesh,color in [(header,'#2376a6'),(moved,'#df840f')]:
        segments=trimesh.intersections.mesh_plane(mesh,[0,1,0],[0,41.75,0])
        ax.add_collection(LineCollection(segments[:,:,[0,2]],colors=color,linewidths=1.9))
    ax.add_patch(Rectangle((49.05,0),.9,.65,facecolor='#e79292',edgecolor='#9e2626',alpha=.9))
    ax.axhline(0,color='#445b42',linewidth=1)
    if travel:
        obstacle=trimesh.creation.box([.9,1.7,.65]);obstacle.apply_translation([49.5,41.75,.325])
        collision=trimesh.boolean.intersection([moved,obstacle],engine='manifold')
        seg=trimesh.intersections.mesh_plane(collision,[0,1,0],[0,41.75,0])
        ax.add_collection(LineCollection(seg[:,:,[0,2]],colors='#a00000',linewidths=3.2))
        ax.annotate('Lower plug flange intersects R70',xy=(49.6,.45),xytext=(46.4,2.5),arrowprops={'arrowstyle':'->','color':'#a00000'},color='#802121',fontsize=10)
    else:
        ax.text(47.9,2.2,'Cable end',ha='center',fontsize=10)
        ax.text(50.1,.9,'R70 max. body\n+ 0.1 mm solder',ha='center',fontsize=9,color='#802121')
    ax.set(xlim=(38,52.1),ylim=(-.3,6.1),xlabel='Native PCB X (mm)',ylabel='Height above front PCB (mm)',title=title)
    ax.set_aspect('equal');ax.grid(alpha=.15)
fig.suptitle('Battery connector: actual JST STEP section at PCB Y = 41.75 mm',fontsize=15,y=.98)
fig.legend(handles=[Patch(color='#2376a6',label='S2B-PH-SM4-TB header'),Patch(color='#df840f',label='PHR-2 plug'),Patch(color='#e79292',label='R70 envelope')],loc='upper center',bbox_to_anchor=(.5,.945),ncol=3,frameon=False,fontsize=10)
fig.text(.5,.025,'Nominal geometry only. Source solids remain intact; simplified internal pin overlaps are retained.\nNot tolerance, force, tilted extraction or whole-enclosure qualification. Both PCB files unchanged.',ha='center',fontsize=9)
fig.savefig(P/'PH-R70-nominal-section.png',dpi=180,bbox_inches='tight')
