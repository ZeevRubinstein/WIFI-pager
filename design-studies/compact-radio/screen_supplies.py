#!/usr/bin/env python3
"""Conditional trace/via resistance and shared-load scenarios, not physical acceptance.

Native copper adjacency chooses paths; whole track-item resistance and full
via barrels are counted. Pad/solder/connector/silicon/ground resistance and
parallel current division are omitted, so results do not bound total losses.
"""
import argparse,hashlib,json,sys
from collections import defaultdict
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';OUT=HERE/'supply'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import physical_graph,pads,uid
from screen_supply_drop import PATHS,trace_r,via_r,shortest,self_checks,RHO20,ALPHA
from check_power_routes import width_inventory
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
PATHS=[(n,a,b.replace('U1.3','U1.2')) for n,a,b in PATHS]
# These are engineering test loads, not asserted measured/datasheet maxima.
LOADS=[('processor','U1.2',.35),('display logic','U7.1',.05),('backlight driver','U9.13',.075),('motor','M1.1',.15)]
def shared_loads(scenario,weights):
    current=defaultdict(float)
    for row in scenario:
        assert row['load_A']>=0 and len(set(row['path_uuids']))==len(row['path_uuids'])
        for k in row['path_uuids']:current[k]+=row['load_A']
    for row in scenario:
        row['shared_path_copper_drop_mV']=1000*sum(weights[k]*current[k] for k in row['path_uuids'])
    return current
def shared_self_checks():
    rows=[{'load_A':.3,'path_uuids':['shared','a']},{'load_A':.2,'path_uuids':['shared','b']},{'load_A':.1,'path_uuids':['c']}]
    current=shared_loads(rows,{'shared':.1,'a':.2,'b':.3,'c':.4})
    assert abs(current['shared']-.5)<1e-12
    assert all(abs(r['shared_path_copper_drop_mV']-v)<1e-10 for r,v in zip(rows,[110,110,40]))
    try:shared_loads([{'load_A':.1,'path_uuids':['missing']}],{})
    except KeyError:pass
    else:raise AssertionError('Missing copper resistance accepted')
    return ['shared_edge_sums_both_loads','branch_uses_own_load','disjoint_route_unchanged','missing_resistance_rejected']
def main(vendor,stage):
    tests=self_checks()+shared_self_checks();source=EDA/('Pager-Compact-'+stage+'-'+vendor+'.kicad_pcb')
    proofpath=HERE/'routing'/(vendor+'-'+stage+'-check.json');proof=json.loads(proofpath.read_text())
    assert proof['DRC_violations']==proof['unconnected_items']==0 and not proof['open_nets']
    assert sha(source)==proof['input_hashes'][str(source.relative_to(ROOT))]
    board=pcb.LoadBoard(str(source));items,graph,_=physical_graph(board)
    stackpath=ROOT/'rev-f/electronics/stackup-evidence.json';stack=json.loads(stackpath.read_text())
    if vendor=='jlc':
        spec=stack['JLCPCB']['options'][0];inner=spec['inner_copper_mm']*1000;thickness=spec['finished_thickness_mm']
    else:inner=stack['PCBWay']['inner_copper_mm']*1000;thickness=stack['PCBWay']['options'][0]['finished_thickness_mm']
    models=[{'name':'published_stack_20C','outer_copper_um':35,'inner_copper_um':inner,'width_fraction':1,'plating_um':20,'via_length_mm':thickness,'temperature_C':20},
            {'name':'thin_hot_sensitivity','outer_copper_um':20,'inner_copper_um':10 if vendor=='jlc' else 20,'width_fraction':.8,'plating_um':15,'via_length_mm':thickness*1.1,'temperature_C':80}]
    results=[]
    for model in models:
        weights={}
        for key,item in items.items():
            if item.Type()==pcb.PCB_TRACE_T:
                copper=model['outer_copper_um'] if item.GetLayer() in [pcb.F_Cu,pcb.B_Cu] else model['inner_copper_um']
                weights[key]=trace_r(pcb.ToMM(item.GetLength()),pcb.ToMM(item.GetWidth())*model['width_fraction'],copper,model['temperature_C'])
            elif item.Type()==pcb.PCB_VIA_T:weights[key]=via_r(model['via_length_mm'],pcb.ToMM(item.GetDrillValue()),model['plating_um'],model['temperature_C'])
            else:weights[key]=0
        rows=[]
        for net,first,last in PATHS:
            a,b=pads(board,first)[0],pads(board,last)[0];assert a.GetNetname()==b.GetNetname()==net
            resistance,path=shortest(graph,weights,uid(a),uid(b))
            rows.append({'net':net,'from':first,'to':last,'selected_copper_subtotal_ohm':resistance,'path_uuids':path,
                         'trace_length_mm':sum(pcb.ToMM(items[k].GetLength()) for k in path if items[k].Type()==pcb.PCB_TRACE_T),
                         'via_count':sum(items[k].Type()==pcb.PCB_VIA_T for k in path),
                         'largest_contributors':[{'uuid':k,'ohm':weights[k],'layer':board.GetLayerName(items[k].GetLayer()),
                             'xy_mm':[pcb.ToMM(items[k].GetPosition().x),pcb.ToMM(items[k].GetPosition().y)]} for k in sorted(path,key=lambda k:-weights[k])[:5]]})
        scenario=[]
        for name,endpoint,amps in LOADS:
            row=next(r for r in rows if r['from']=='U3.1' and r['to']==endpoint)
            scenario.append({'load':name,'endpoint':endpoint,'load_A':amps,'path_uuids':row['path_uuids']})
        current=shared_loads(scenario,weights)
        contributors=[{'uuid':k,'net':items[k].GetNetname(),'R_ohm':weights[k],'scenario_current_A':i,
                       'drop_mV':1000*weights[k]*i,'copper_loss_W':weights[k]*i*i,
                       'layer':board.GetLayerName(items[k].GetLayer()),'xy_mm':[pcb.ToMM(items[k].GetPosition().x),pcb.ToMM(items[k].GetPosition().y)]}
                      for k,i in current.items() if weights[k]>0]
        results.append({'model':model,'paths':rows,'simultaneous_3V3_load_scenario':scenario,
                        'largest_shared_path_contributors':sorted(contributors,key=lambda r:-r['drop_mV'])[:15]})
    widths,flagged=width_inventory(board)
    for f in flagged:f['selected_path_membership']=sorted({p['from']+' -> '+p['to'] for r in results for p in r['paths'] if f['uuid'] in p['path_uuids']})
    files=[source,proofpath,stackpath,Path(__file__),ROOT/'rev-f/tools/screen_supply_drop.py',ROOT/'rev-f/tools/check_routes.py',ROOT/'rev-f/tools/check_power_routes.py']
    result={'status':'conditional_compact_copper_and_shared_load_screen_complete','release_ready':False,'vendor':vendor,'stage':stage,
            'scope':__doc__.strip(),'models':results,'material_model':{'rho20_ohm_m':RHO20,'alpha_per_K':ALPHA},
            'scenario_total_3V3_load_A':sum(i for _,_,i in LOADS),'scenario_scope':'Explicit engineering test-load assumptions; not measured maxima, concurrency guarantees, factory tolerances or achieved temperature',
            'remaining_long_narrow_segments':flagged,'self_checks_pass':tests,
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    out=OUT/vendor;out.mkdir(parents=True,exist_ok=True);(out/(stage+'-drop.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'vendor':vendor,'stage':stage,'remaining_long_narrow_segments':len(flagged),
        'shared_scenario':[{'model':r['model']['name'],'loads':[{k:v for k,v in p.items() if k!='path_uuids'} for p in r['simultaneous_3V3_load_scenario']]} for r in results],
        'power_paths_nominal':[{k:p[k] for k in ['net','from','to','selected_copper_subtotal_ohm']} for p in results[0]['paths'][:8]]},indent=2),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--vendor',choices=['jlc','pcbway'],required=True);p.add_argument('--stage',choices=['full','supply','direct'],default='supply');a=p.parse_args();main(a.vendor,a.stage)
