"""Source-derived owner-only sections and retained collision results."""
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import trimesh
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

from review_phn_geometry import OUT, REPORT, save
from inspect_sh_model import HERE, ROOT, PRIVATE, load, transform


def section(ax, mesh, color, label, linewidth=1.5):
    lines = trimesh.intersections.mesh_plane(mesh, [0,1,0], [0,41.75,0])
    if len(lines):
        ax.add_collection(LineCollection(lines[:,:,[0,2]], colors=color, linewidths=linewidth, label=label))


def main():
    data = json.loads(REPORT.read_text())
    case = next(x for x in data['results'] if x['registration']=='guide_aligned' and x['pair_lift_mm']==0)
    ph = json.loads((HERE/'ph-pair-review.json').read_text())
    header = trimesh.load_mesh(OUT/'unchanged-header.stl')
    plug_shape = transform(load(PRIVATE/'PHNR-02-H.STEP'),case['matrix'])
    resistor = ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels/Resistor_SMD.3dshapes/R_0603_1608Metric.step'
    resistor_shape = transform(load(resistor),[[0,1,0,49.5],[-1,0,0,41.75],[0,0,1,0]])
    resistor_mesh = trimesh.load_mesh(OUT/'R70_nominal_library.stl')
    plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})
    fig = plt.figure(figsize=(12,9),facecolor='white')
    gs = fig.add_gridspec(3,1,height_ratios=[1,1,.9],hspace=.46)
    for n,travel in enumerate([0.,case['hits']['R70_nominal_library']['peak_at_mm']]):
        ax=fig.add_subplot(gs[n]);moved=transform(plug_shape,[[1,0,0,travel],[0,1,0,0],[0,0,1,0]])
        moving=save(moved,f'plot-travel-{travel:g}')
        section(ax,header,'#9b9b9b','Existing J1 header',1.2)
        section(ax,moving,'#1265a8','PHNR-02-H housing',1.7)
        section(ax,resistor_mesh,'#b94722','R70 reference body',2.2)
        if travel:
            op=BRepAlgoAPI_Common(moved,resistor_shape);op.Build();assert op.IsDone()
            common=save(op.Shape(),'R70-peak-overlap');section(ax,common,'#d4001c','Intersecting volume',3)
        ax.axhline(0,color='#343434',linewidth=1)
        ax.set_xlim(38.8,52.3);ax.set_ylim(-.35,5.7);ax.set_aspect('equal')
        ax.set_xlabel('Native PCB X (mm)');ax.set_ylabel('Height above PCB (mm)')
        ax.set_title('Fully seated: resistors clear' if not travel else f'Withdrawn {travel:g} mm: lower rib intersects R70',loc='left',weight='bold')
        ax.legend(loc='upper left',ncols=2,fontsize=9,frameon=False)
        ax.grid(alpha=.15)
    ax=fig.add_subplot(gs[2])
    for entry,color in zip(data['results'],['#1265a8','#529dbb','#d87933','#5c6a6b']):
        label=entry['registration'].replace('_',' ')+f", pair lift {entry['pair_lift_mm']:g} mm"
        ax.plot([x['travel_mm'] for x in entry['rows']],[x['R70_nominal_library'] for x in entry['rows']],label=label,color=color)
    ax.set_xlabel('Straight withdrawal (mm)');ax.set_ylabel('R70 intersection (mm³)');ax.set_xlim(0,5);ax.set_ylim(bottom=0);ax.grid(alpha=.2)
    ax.legend(fontsize=9,frameon=False,ncols=2)
    fig.suptitle('PHN cable housing • fixed PCB connector clearance review',x=.08,ha='left',weight='bold',fontsize=16,y=.98)
    fig.text(.08,.945,'Actual JST solids; R70 is a KiCad reference. Section at native Y = 41.75 mm.',fontsize=11)
    fig.text(.08,.018,'Inspection only. Guide/contact datum mismatch, tolerances, terminals and physical mating remain unqualified.\nNo PCB or quoted BOM changed. Licensed geometry stays in the private study.',fontsize=10,color='#555555')
    fig.subplots_adjust(left=.08,right=.98,top=.91,bottom=.11)
    fig.savefig(OUT/'phn-clearance-review.png',dpi=170)
    print(OUT/'phn-clearance-review.png')


if __name__=='__main__':main()
