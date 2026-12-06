"""Engineering figure from declared dimensions and actual exported meshes."""
from pathlib import Path
import json
import os
os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-display-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon,Rectangle,PathPatch,Patch
from matplotlib.path import Path as PlotPath
import manifold3d as md
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent
r=json.loads((HERE/'review.json').read_text())
fig,(ax,detail)=plt.subplots(1,2,figsize=(12,6.8),gridspec_kw={'width_ratios':[1.15,1]})
fig.patch.set_facecolor('#f6f8fa')
fig.suptitle('Display cable: the previous clearance envelope missed a screw-mount clash',x=.055,ha='left',fontsize=16,y=.96)
fig.subplots_adjust(left=.075,right=.97,top=.83,bottom=.29,wspace=.31)
new=np.array([[0,-18.75],[13.5,-18.75],[13.5,-12.75],[27,-12.75],[27,12.75],[0,12.75]])
old=np.array([[0,-15.75],[22,-15.75],[22,-12.75],[27,-12.75],[27,12.75],[22,12.75],[22,15.75],[0,15.75]])
ax.add_patch(Polygon(new,facecolor='#e8b77e',edgecolor='#9b4d0a',lw=1.5,label='Asymmetric clearance envelope'))
ax.add_patch(Polygon(old,facecolor='none',edgecolor='#536878',lw=1.8,ls='--',label='Previous centered envelope'))
ax.add_patch(Rectangle((0,-18.75),2,31.5,facecolor='#eeeeee',edgecolor='#555555',hatch='///',alpha=.7))
ax.add_patch(Rectangle((22,-12.75),5,25.5,facecolor='#9b4d0a',alpha=.25))
ax.text(6,-8,'Wide section\n31.5 mm',ha='center',fontsize=11)
ax.text(20,3,'Tail\n25.5 mm',ha='center',fontsize=11)
ax.annotate('5 mm stiffener',xy=(24.5,-12.75),xytext=(21,-21),ha='center',fontsize=10,arrowprops={'arrowstyle':'->','color':'#37474f'})
ax.set(xlim=(-1,28),ylim=(20,-24),xlabel='Distance from panel edge along cable (mm)',ylabel='Offset from fixed connector-tail center (mm)')
ax.set_title('Dimension-based outline; root details remain unknown',fontsize=11,pad=16)
ax.grid(alpha=.18)
ax.legend(loc='lower center',bbox_to_anchor=(.5,-.27),frameon=False,fontsize=10)

point=np.array(r['independent_stl_witness']['point_mm'])
def draw_slice(name,color,alpha=1.,ls='-'):
    mesh=trimesh.load(HERE/'inspection-stl'/(name+'.stl'),force='mesh')
    solid=md.Manifold(md.Mesh64(np.asarray(mesh.vertices,dtype=np.float64),np.asarray(mesh.faces,dtype=np.uint64)))
    loops=solid.slice(float(point[2])).to_polygons()
    paths=[]
    for polygon in loops:
        q=np.asarray(polygon);q=np.vstack([q,q[0]])
        codes=np.full(len(q),PlotPath.LINETO,dtype=np.uint8);codes[0]=PlotPath.MOVETO;codes[-1]=PlotPath.CLOSEPOLY
        paths.append(PlotPath(q,codes))
    compound=PlotPath.make_compound_path(*paths)
    detail.add_patch(PathPatch(compound,facecolor=color,edgecolor=color,lw=1.2,alpha=alpha,ls=ls))
draw_slice('front-shell','#bcc5cd')
draw_slice('asymmetric-envelope','#b95216',.85)
detail.axhline(8.61,color='#536878',ls='--',lw=1.4)
detail.text(68.7,8.8,'Old envelope begins here',ha='right',va='top',fontsize=9,color='#536878')
detail.scatter(point[0],point[1],c='#111111',s=25,zorder=10)
detail.annotate('Independent STL point\ninside BOTH cable and boss',xy=point[:2],xytext=(66.5,3.25),fontsize=10,ha='center',arrowprops={'arrowstyle':'->','color':'#263238'})
detail.text(64.5,4.8,'M2 bore',ha='center',fontsize=9)
detail.set(xlim=(62.0,69.0),ylim=(10.,1.5),xlabel='Case X (mm)',ylabel='Case Y (mm)')
detail.set_aspect('equal')
detail.set_title(f'Actual STL section at Z = {point[2]:.3f} mm',fontsize=11,pad=16)
detail.grid(alpha=.18)
detail.legend(handles=[Patch(facecolor='#bcc5cd',label='Front shell / screw boss'),Patch(facecolor='#b95216',label='Cable envelope')],loc='lower center',bbox_to_anchor=(.5,-.27),frameon=False,fontsize=10)
fig.text(.075,.055,'Conditional on existing assumed FPC root height, lateral datum and bend radius.\nNo PCB or plastic part changed; not a print release or proof of the physical cable route.',fontsize=10.5,color='#37474f')
fig.savefig(HERE/'display-cable-review.png',dpi=170,facecolor=fig.get_facecolor())
print(HERE/'display-cable-review.png')
