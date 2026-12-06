#!/usr/bin/env python3
"""Deterministic courtyard packing aid, NOT electrical layout acceptance.

Keeps the mechanical anchors and buck/boost local cluster fixed. Other parts
are placed near their proposed position using real native courtyard boxes.
The resulting placement still needs native DRC, loop/decoupling review and
3D assembly checks. Does not create or validate any routing.
"""
import ast,json,math
from pathlib import Path
from outline import configuration
HERE=Path(__file__).resolve().parent


def overlap(a,b,gap=.10):
    return a[0]<b[2]+gap and a[2]+gap>b[0] and a[1]<b[3]+gap and a[3]+gap>b[1]


def main():
    p=json.loads((HERE/'placement.json').read_text())
    es={e['ref']:e for e in json.loads((HERE/'placement-export.json').read_text())['entries']}
    local={r:[v-e['at'][i%2] for i,v in enumerate(e['courtyard_bbox'])] for r,e in es.items()}
    fixed=['U1','J4','J3','K1','K2','K3','K4','M1','H1','H2','H3',
           'U3','L1','C30','C31','C32','C33','C34','R30','R31','R32']
    cfg=configuration()
    blocks=[('flex_envelope',cfg['flex_reserved_xy_mm'])]
    blocks += [(n['name']+'_notch',[n['xmin'],2,n['xmax'],n['bottom']]) for n in cfg['top_edge_notches']]
    for r in ['H1','H2','H3']:
        x,y,_=p[r];blocks.append((r+'_post',[x-2.8,y-2.8,x+2.8,y+2.8]))
    placed={};moves=[]
    regulator={'U3','L1','C30','C31','C32','C33','C34','R30','R31','R32'}
    source=HERE.parents[1]/'rev-f/tools/check_placement.py'
    target_node=next(n for n in ast.walk(ast.parse(source.read_text())) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='targets' for t in n.targets))
    targets=ast.literal_eval(target_node.value)
    targets=[(label,a,{'3':'2','23':'13','24':'14'}.get(pa,pa) if a=='U1' else pa,b,pb,limit)
             for label,a,pa,b,pb,limit in targets]
    pads={r:{} for r in es}
    for r,e in es.items():
        for pad in e['pads']:
            pads[r].setdefault(pad['number'],[]).append([pad['xy'][i]-e['at'][i] for i in range(2)])
    positions={}
    def close_targets(r,x,y):
        for label,a,pa,b,pb,limit in targets:
            if r==b and a in positions:
                ax,ay=positions[a]
                dist=min(math.hypot(ax+ap[0]-x-bp[0],ay+ap[1]-y-bp[1]) for ap in pads[a][pa] for bp in pads[b][pb])
                if dist>limit:return False
        return True
    def box(r,x,y):return [v+(x if i%2==0 else y) for i,v in enumerate(local[r])]
    def legal(r,b,ignore=()):
        # USB shell intentionally overhangs the left PCB edge into the case opening.
        xmin=1.25 if r=='J3' else 2.1
        if b[0]<xmin or b[1]<2.1 or b[2]>68.4 or b[3]>53.95:return False
        return not any(overlap(b,bx) for rr,bx in blocks if rr!=r+'_post' and rr not in ignore)
    for r in fixed:
        x,y,_=p[r];b=box(r,x,y)
        if r.startswith('H'):placed[r]=b;positions[r]=[x,y];continue
        # This previously DRC-checked cluster translates rigidly. Its rectangular
        # bounding boxes overlap slightly, although the actual courtyards do not.
        assert legal(r,b,regulator if r in regulator else ()),('Fixed collision',r,[rr for rr,bx in blocks if overlap(b,bx)])
        blocks.append((r,b));placed[r]=b;positions[r]=[x,y]
    # Large, constrained parts first; remaining parts ordered by occupied area.
    priority=['C3','C2','R10','R11','D1','D2','J1','J2','U8','C62',
              'U9','C66','C67','C64','C65','U7','C60','C61',
              'U2','C20','C21','C22','U4','C40','U5','SW5','SW6','U6','C50','U10','C80','D3','Q1','Q2','Q3']
    todo=[r for r in priority if r not in placed]
    todo += sorted(set(p)-set(placed)-set(todo),key=lambda r:-(local[r][2]-local[r][0])*(local[r][3]-local[r][1]))
    # Nearby native locations are preferred; grid is 0.25 mm for this placement aid.
    for r in todo:
        tx,ty,angle=p[r];candidates=[]
        for ix in range(9,273):
            x=ix*.25
            for iy in range(9,213):
                y=iy*.25;b=box(r,x,y)
                if close_targets(r,x,y) and legal(r,b):candidates.append(((x-tx)**2+(y-ty)**2,x,y,b))
        assert candidates,('Cannot fit component',r)
        _,x,y,b=min(candidates);blocks.append((r,b));placed[r]=b;positions[r]=[x,y]
        moves.append({'ref':r,'from':p[r][:2],'to':[x,y],'distance_mm':math.hypot(x-tx,y-ty)})
        p[r]=[x,y,angle]
    (HERE/'placement.json').write_text(json.dumps(p,indent=2)+'\n')
    (HERE/'packing.json').write_text(json.dumps({'status':'courtyard_packing_candidate','release_ready':False,
        'fixed':fixed,'moved':moves,'scope':'XY rectangles only; no electrical/RF/height acceptance'},indent=2)+'\n')
    print(json.dumps({'placed':len(p),'maximum_move_mm':max(m['distance_mm'] for m in moves)}))

if __name__=='__main__':main()
