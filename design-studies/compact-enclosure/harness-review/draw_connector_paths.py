"""Draw actual mesh sections after numerical verification, no rerun of checks."""
from pathlib import Path
import json
import os
HERE=Path(__file__).resolve().parent
os.environ.setdefault('MPLCONFIGDIR',str(HERE/'.matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import trimesh
PRIVATE=HERE/'private-jst-cad'

def main():
    report=json.loads((HERE/'connector-path-review.json').read_text())
    fig,axs=plt.subplots(2,2,figsize=(13,9.5))
    for row,kind in enumerate(['PH','SH']):
        prefix='JST-'+kind
        header=trimesh.load(PRIVATE/(prefix+'-header-registered.stl'),force='mesh')
        plug=trimesh.load(PRIVATE/(prefix+'-housing-registered'+('-B' if kind=='SH' else '')+'.stl'),force='mesh')
        body=trimesh.load(PRIVATE/('component-body-review/'+('R70-KiCad_nominal_reference.stl' if kind=='PH' else 'U4-nominal_drafted_body.stl')),force='mesh')
        section_axis=1 if kind=='PH' else 0
        plane=np.eye(3)[section_axis]
        origin=plane*(41.3 if kind=='PH' else 32.)
        axes=[k for k in range(3) if k!=section_axis]
        for col,path in enumerate(['straight','pitch_ramp_2deg' if kind=='PH' else 'pitch_ramp_10deg']):
            ax=axs[row,col]
            case=next(c for c in report['results'] if c['kind']==kind and c['path']['name']==path)
            s=next(s for s in case['samples'] if abs(s['travel_mm']-1.)<1e-8)
            moving=plug.copy();moving.apply_transform(s['matrix'])
            for label,m,color in [('Fixed header',header,'#336a9f'),('Moving plug',moving,'#d48b13'),('Component model',body,'#8e396d')]:
                lines=trimesh.intersections.mesh_plane(m,plane,origin)
                ax.add_collection(LineCollection(lines[:,:,axes],colors=color,linewidths=1.6,label=label))
            ax.axhline(0,color='#2f5c4a',linewidth=2)
            ax.set_aspect('equal');ax.grid(alpha=.12)
            ax.set_title(('J1 battery' if kind=='PH' else 'J2 temperature sensor')+' — '+('straight' if col==0 else ('2°' if kind=='PH' else '10°')+' trial pitch'),loc='left',weight='bold',fontsize=12)
            ax.set_xlim((38.,51.) if kind=='PH' else (3.,14.5))
            ax.set_ylim(-.2,5.8 if kind=='PH' else 4.1)
            ax.set_xlabel('Board '+('X' if kind=='PH' else 'Y')+' (mm)');ax.set_ylabel('Height above PCB (mm)')
            if row==0 and col==0:ax.legend(loc='upper right',fontsize=8)
    fig.suptitle('These trial tilts encounter the fixed header',fontsize=15,weight='bold',y=.98)
    fig.text(.5,.04,'All four views: 1.0 mm withdrawal. Actual intact JST source geometry.\n'
             'R70 is a library reference; U4 body height/draft are assumed. Trial motion is not an approved assembly method.',ha='center',fontsize=10)
    fig.tight_layout(rect=[.02,.10,.99,.94],h_pad=3,w_pad=2)
    fig.savefig(PRIVATE/'path-review/connector-path-sections.png',dpi=160)
    plt.close(fig)

if __name__=='__main__':main()
