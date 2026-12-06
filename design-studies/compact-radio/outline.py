"""One source for the PCB profile and the matching case PCB envelope."""
import json, math
from pathlib import Path

def configuration():
    return json.loads((Path(__file__).parent/'mechanical-inputs.json').read_text())

def outline():
    points=[[2.,2.]]
    for n in configuration()['top_edge_notches']:
        lo,hi,bottom=n['xmin'],n['xmax'],n['bottom']
        r=(hi-lo)/2;cx=(lo+hi)/2;cy=bottom-r
        points.extend([[lo,2.],[lo,cy]])
        # Faceted semicircle: >=0.16 mm segments, no zero-length edges.
        points.extend([[round(cx+r*math.cos(math.pi-i*math.pi/12),6),
                        round(cy+r*math.sin(math.pi-i*math.pi/12),6)] for i in range(1,13)])
        points.append([hi,2.])
    return points+[[68.5,2.],[68.5,54.],[2.,54.]]
