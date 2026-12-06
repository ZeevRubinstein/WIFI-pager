"""Characterize TI U10 model's current-setting boundary after TABLE correction."""
import pathlib,sys,json
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
s=Spice();model=HERE/'reference-review/U10-table-port.lib'
deck=f'''U10 component model limits; not actual-board integration
.include "{model}"
Vinput vin 0 5
Von en 0 3.3
Rlim ilim 0 19.1k
Rload out 0 1
Rpull vin flt 10k
XU10 flt 0 ilim en vin out TPS22950_TRANS PARAMS: RLIM=19.1k
.save all
.end
''';s.load(deck);rows=[]
low=19100.;high=1/(1/19100+1/1210)
for param,resistor in [(low,low),(low,high),(high,high),(1190,1190),(20500,20500)]:
    s.cmd(f'alter v.xu10.v_u1_v4 = {param:.15g}');s.cmd(f'alter Rlim = {resistor:.15g}')
    for vin in [3.3,5]:
        s.cmd(f'alter Vinput = {vin}')
        for load in [250,1]:
            s.cmd(f'alter Rload = {load}');s.cmd('op')
            v=s.voltage('out');target=1.18*(resistor/1000)**-1.072
            rows.append(dict(vin=vin,load_ohms=load,rlim_parameter_ohms=param,physical_resistor_ohms=resistor,output_v=v,output_a=v/load,model_limit_a=s.voltage('xu10.u1_n16204888'),datasheet_nominal_a=target,ilim_pin_v=s.voltage('ilim')));s.cmd('destroy all')
out=HERE/'reference-review';(out/'u10-static.json').write_text(json.dumps({'scope':'Component-model boundary qualification, not board test','datasheet_equation':'ILIM = 1.18 * RILIM_kohms^-1.072','datasheet':'https://www.ti.com/lit/ds/symlink/tps22950.pdf','rows':rows},indent=2));(out/'u10-static.cir').write_text(deck);(out/'u10-static.log').write_text('\n'.join(s.lines))
print(json.dumps([x for x in rows if x['vin']==5 and x['load_ohms']==1],indent=2))
