"""Run with bundled KiCad Python. Read-only board connectivity/value audit."""
import os,pathlib,json,hashlib,xml.etree.ElementTree as ET
HERE=pathlib.Path(__file__).resolve().parent;PROJECT=HERE.parents[2]
os.environ.setdefault('KICAD_CONFIG_HOME',str(HERE/'.kicad'))
import pcbnew
r=ET.parse(PROJECT/'design-studies/compact-radio/electronics/integrated.net.xml').getroot()
pins={(n.get('ref'),n.get('pin')):net.get('name') for net in r.findall('nets/net') for n in net.findall('node')}
values={c.get('ref'):c.findtext('value') for c in r.findall('components/comp')}
result={}
for vendor in ['jlc','pcbway']:
    p=PROJECT/f'design-studies/compact-radio/electronics/Pager-Compact-direct-{vendor}.kicad_pcb'
    b=pcbnew.LoadBoard(str(p));mismatches=[];value_mismatches=[];count=0
    for f in b.GetFootprints():
        ref=f.GetReference()
        if ref in values and f.GetValue()!=values[ref]:value_mismatches.append([ref,values[ref],f.GetValue()])
        for pad in f.Pads():
            k=(ref,pad.GetNumber());actual=pad.GetNetname();wanted=pins.get(k)
            if wanted is not None:
                count+=1
                if actual!=wanted:mismatches.append([k,wanted,actual])
    result[vendor]={'checked_pads':count,'mismatches':mismatches,'value_mismatches':value_mismatches,
        'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'R80':values['R80'],'R81':values['R81']}
(HERE/'runs/pcb-netlist-check.json').write_text(json.dumps(result,indent=2)+'\n')
assert all(not x['mismatches'] and not x['value_mismatches'] for x in result.values()),result
print('PASS both boards: pad nets and component values match exported netlist')
