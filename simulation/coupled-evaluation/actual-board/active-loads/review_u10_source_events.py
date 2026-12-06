"""Review exact-source and event-port experiments against their immutable inputs."""
from collections import Counter
from datetime import datetime,timezone
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import re

import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
OUT=HERE/'u10-source-event-review'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cards(text):
    lines=[]
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith('*'):
            continue
        if line.startswith('+'):
            lines[-1]+=' '+line[1:].strip()
        else:
            lines.append(line)
    result={}
    scope='global'
    for line in lines:
        line=' '.join(line.split());tokens=line.split()
        if tokens[0].lower()=='.subckt':scope=tokens[1].lower()
        name=(' '.join(tokens[:2]) if tokens[0].lower() in ('.model','.func') else tokens[0]).lower()
        key=(scope,name)
        assert key not in result,key
        result[key]=line
        if tokens[0].lower()=='.ends':scope='global'
    return result


def expression(card):
    return card[card.index('{'):]


def evaluate(expr,values):
    # Restricted arithmetic evaluation of these locally generated source
    # expressions; original IF expressions and new margin/level expressions
    # are evaluated separately to catch equality, polarity or inversion errors.
    s=expr.replace('{','').replace('}','')
    s=re.sub(r'(?i)\bV\(([^()]*)\)',lambda m:'v('+repr(m.group(1))+')',s)
    s=re.sub(r'(?i)(?<![\w.])((?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)m\b',r'(\1*0.001)',s)
    s=s.replace('&',' and ').replace('|',' or ')
    def v(nodes):
        bits=[n.strip().lower() for n in nodes.split(',')]
        return values[bits[0]]-(values[bits[1]] if len(bits)==2 else 0)
    namespace={'v':v,'IF':lambda c,a,b:a if c else b,'MIN':min,'MAX':max,
               'VTHRESH':.5,'VDD':1,'VSS':0}
    return float(eval(s,{'__builtins__':{}},namespace))


def event_truth(old,new,changed):
    grid=[-.5,0,float(np.nextafter(.5,0)),.5,float(np.nextafter(.5,1)),1,5]
    count=0
    for scope,name in changed:
        original=old[(scope,name)]
        stem='evt_'+name
        margin=new[(scope,'b'+stem+'_input')]
        output=new[(scope,name)]
        variables=set()
        for match in re.findall(r'(?i)\bV\(([^()]+)\)',expression(original)):
            variables.update(n.strip().lower() for n in match.split(','))
        variables=sorted(variables)
        cases=[dict(zip(variables,vs)) for vs in itertools.product(grid,repeat=len(variables))]
        # Explicit boundaries for the scaled current comparator as well.
        if 'u1_i_sense' in variables:
            for limit in grid:
                for sense in [limit*.995,np.nextafter(limit*.995,-np.inf),np.nextafter(limit*.995,np.inf)]:
                    cases.append({'u1_i_sense':float(sense),'u1_n16204888':limit})
        if 'ilim' in variables:
            for ground in [0,.2]:
                for delta in [.4975,np.nextafter(.4975,0),np.nextafter(.4975,1)]:
                    cases.append({'ilim':float(ground+delta),'gnd':ground})
        for values in cases:
            decision=float(evaluate(expression(margin),values)>=0)
            values[stem+'_level']=decision
            expected=evaluate(expression(original),values)
            actual=evaluate(expression(output),values)
            assert actual==expected,(scope,name,values,actual,expected)
            count+=1
    return count


def main():
    OUT.mkdir(exist_ok=True)
    prior_counts={}
    for folder in ['u10-cascade-review','u10-turnon-diagnosis','u10-solver-diagnosis','u10-solver-comparison','u10-pin-law-review']:
        manifest=json.loads((HERE/folder/'evidence-manifest.json').read_text())
        for p,h in manifest.items():assert sha(ROOT/p)==h,p
        prior_counts[folder]=len(manifest)
    protected=json.loads((HERE/'u10-pin-law-review/verification.json').read_text())['protected_sha256']
    for p,h in protected.items():assert sha(ROOT/p)==h,p
    rows=[];families={};files=[Path(__file__)]
    for family in ['u10-direct-source-trial','u10-event-trial']:
        counts=Counter()
        for f in sorted((HERE/family).glob('*/result.json')):
            p=f.parent;r=json.loads(f.read_text())
            assert not r.get('error') and r['unchanged_inputs']
            for path,h in r['inputs'].items():assert sha(Path(path))==h,path
            assert sha(p/'model.lib')==r['model_sha256']
            source=[Path(q) for q in r['inputs'] if q.endswith('/model.lib') or q.endswith('/U10-table-port.lib')]
            if family=='u10-direct-source-trial' and r['settings']['width']:
                source=[q for q in source if '/u10-cascade-trial/' in str(q)]
            assert len(source)==1,source
            old,new=cards(source[0].read_text()),cards((p/'model.lib').read_text())
            truth_checks=0
            if family=='u10-direct-source-trial':
                inverse={}
                translated=0
                for (scope,name),card in new.items():
                    if name.startswith('bds_'):
                        t=card.split(maxsplit=5)
                        original_name=t[0][4:]
                        assert t[4]=='=' and t[3]==('V' if original_name[0]=='E' else 'I')
                        card=' '.join([original_name,t[1],t[2],'VALUE',t[5]])
                        name=original_name.lower();translated+=1
                    inverse[(scope,name)]=card
                assert inverse==old
                assert translated==(18 if r['settings']['model']=='parent' else 17)
                log=(p/'solver.log').read_text()
                assert 'b.xu10.bds_e_u1_abm13' in log
                assert 'e_u1_abm13_int1' not in log
                changed=translated
                added=0
            else:
                added_keys=set(new)-set(old)
                assert len(added_keys)==47
                assert sum(k[1].startswith('bevt_') for k in added_keys)==15
                assert sum(k[1].startswith('aevt_') for k in added_keys)==30
                assert len(set(old)-set(new))==0
                changed_keys=[k for k in old if old[k]!=new[k]]
                assert len(changed_keys)==15
                assert all(old[k].split()[:3]==new[k].split()[:3] for k in changed_keys)
                truth_checks=event_truth(old,new,changed_keys)
                changed,added=len(changed_keys),len(added_keys)
                log=(p/'solver.log').read_text()
                assert 'u10_evt_adc adc_bridge(in_low=0 in_high=0' in log
                assert 'u10_evt_dac dac_bridge(out_low=0 out_high=1' in log
            olddeck=[Path(q) for q in r['inputs'] if q.endswith('/test.cir')]
            assert len(olddeck)==1
            deck=(p/'test.cir').read_text()
            oldinclude=re.findall(r'^\.include "([^"]+)"',olddeck[0].read_text(),re.M)[0]
            reconstructed=deck.replace(str(p/'model.lib'),oldinclude)
            reconstructed=reconstructed.replace('.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n','')
            assert reconstructed==olddeck[0].read_text()
            with gzip.open(p/'trace.json.gz','rt') as inp:
                trace={k:np.array(v) for k,v in json.load(inp).items()}
            assert all(np.isfinite(v).all() and len(v)==r['points'] for v in trace.values())
            assert np.all(np.diff(trace['t'])>0)
            assert r['completed']==bool(abs(trace['t'][-1]-.014)<1e-12)
            assert abs(trace['cap'][0])<1e-12 and abs(trace['delay_node'][0])<1e-12
            status='completed' if r['completed'] else 'aborted'
            assert 'Timestep too small' in log if not r['completed'] else True
            counts[status]+=1
            row=dict(family=family,case=p.name,status=status,end_s=r['end_s'],points=r['points'],
                     source=str(source[0].relative_to(ROOT)),unchanged_original_cards=len(old)-changed,
                     changed_original_cards=changed,added_event_cards=added,static_logic_checks=truth_checks,
                     last_sample={k:float(v[-1]) for k,v in trace.items()},
                     trouble=re.findall(r'Timestep too small;[^\n]+',log)[-1] if not r['completed'] else None)
            rows.append(row)
        assert sum(counts.values())==6
        families[family]=dict(counts)
        files+=list((HERE/family).rglob('*'))
    sources=[ROOT/'.tools/ngspice-retry-review/ngspice-47'/q for q in [
        'src/frontend/inpcom.c','src/maths/ni/niconv.c',
        'src/xspice/icm/digital/adc_bridge/cfunc.mod','src/xspice/icm/digital/adc_bridge/ifspec.ifs',
        'src/xspice/icm/digital/dac_bridge/cfunc.mod','src/xspice/icm/digital/dac_bridge/ifspec.ifs']]
    evidence=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),families=families,cases=rows,
                  numerical_candidate_accepted=False,release_ready=False,protected_hash_count=len(protected),
                  prior_manifests=prior_counts,source_evidence_sha256={str(p.relative_to(ROOT)):sha(p) for p in sources},
                  limits=['No full-board, MCU, U4, battery-only or physical execution.',
                          'Direct form preserves expressions; event form changes timing explicitly.',
                          'All twelve runs abort; no refinement series or model promotion justified.',
                          'Startup failures occur in the fixed-RLIM parent as well as both authored ILIM laws.',
                          'Extra translator equations and simple event bridges are not sufficient cures. Neither test proves a PCB fault.'])
    (OUT/'verification.json').write_text(json.dumps(evidence,indent=2)+'\n')
    lines=['U10 source-equation and switching-event review','NO NUMERICAL MODEL PROMOTED',
           'Direct source: six of six abort. Original expressions and terminal nodes exactly restored by inverse translation.',
           'Event bridges: six of six abort. Original RC/device cards preserved; static logic checked including strict/equality boundaries.',
           'Event delays/edges are 10 ps and 1 ps; no zero-delay or exact transient-equivalence claim.',
           'The original clamp-source branch remains the reported terminal trouble node (renamed for direct B-source form).',
           'The added event scheme fails while BUF drive is only beginning to rise; it does not complete turn-on.',
           'All runs use the actual existing U10/R80/R81/Q3/C80/C20 component bench, not full-board firmware execution.','']
    lines.extend(f'{r["family"]}/{r["case"]}: {r["status"]} at {r["end_s"]:.16g} s; {r["static_logic_checks"]} static-logic checks' for r in rows)
    lines+=['',*evidence['limits'],f'Protected hashes verified: {len(protected)}.']
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    files += sources+[HERE/n for n in ['u10-direct-source-contract.json','u10_direct_source_trial.py',
                                     'u10-event-contract.json','u10_event_port.py','u10_event_trial.py']]
    files += [OUT/'verification.json',OUT/'report.txt']
    manifest={str(p.relative_to(ROOT)):sha(p) for p in files if p.is_file()}
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(dict(families=families,static_logic_checks=sum(r['static_logic_checks'] for r in rows),
                          protected=len(protected),manifest_files=len(manifest))))


if __name__=='__main__':main()
