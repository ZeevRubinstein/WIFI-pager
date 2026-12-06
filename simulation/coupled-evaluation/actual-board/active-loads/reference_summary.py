"""Summarize component-only results without promoting them to board sign-off."""
from pathlib import Path
import json,hashlib,sys,os
H=Path(__file__).resolve().parent;P=H/'reference-review';ROOT=H.parents[3]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
u3name='U3-table-port-trap-dcr0.02135-smooth1e-06-wall150-actual-passives'
u3=json.loads((P/(u3name+'.json')).read_text())
u3refinement=json.loads((P/'u3-step-refinement.json').read_text())
u3original=json.loads((P/'U3-original-trap-dcr0.02135-wall240-actual-passives.json').read_text())
u3smoothfine=json.loads((P/'U3-table-port-trap-dcr0.02135-smooth1e-07-wall240-actual-passives.json').read_text())
u10=json.loads((P/'u10-transition-qualification.json').read_text())
tables=json.loads((P/'table-qualification.json').read_text());smooth=json.loads((P/'table-qualification-smooth1e-06.json').read_text())
static=json.loads((P/'u10-static.json').read_text())
rows=[r for r in static['rows'] if r['vin']==5 and r['load_ohms']==1]
assert rows[0]['rlim_parameter_ohms']==19100 and rows[1]['physical_resistor_ohms']<1200
immutable={name:sha(ROOT/name)==digest for name,digest in json.loads((H.parent/'build/source-manifest.json').read_text()).items()}
for name,digest in [('design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb','c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379'),('design-studies/compact-radio/electronics/Pager-Compact-direct-pcbway.kicad_pcb','7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d')]:immutable[name]=sha(ROOT/name)==digest
assert all(immutable.values())
report={'scope':'Manufacturer component-model qualification only; no new integrated firmware/circuit pass','table_translation':{'exact_passed':tables['passed'],'exact_tests':tables['tests'],'regularized_passed':smooth['passed'],'regularized_tests':smooth['tests'],'regularized_fraction':1e-6,'regularized_error_bound':'one part per million of each table full scale at tested knots, midpoints and clamp points'},'U10':{'transient_checks_passed':u10['passed'],'transient_checks_total':u10['total'],'max_sample_refinement_difference_v':u10['max_sample_difference_v'],'fixed_parameter_current_limit_a':rows[0]['output_a'],'datasheet_nominal_a':rows[0]['datasheet_nominal_a'],'resistor_only_change_does_not_update_current_limit':abs(rows[0]['output_a']-rows[1]['output_a'])<1e-9,'qualified_for_actual_board':False,'remaining':['RLIM parameter overrides physical ILIM resistor selection','19.1k model limit differs from current datasheet equation','Gear fails at switching transition; some high-current OPs yield zero output','Thermal/retry behavior not established']},'U3':{'actual_passive_run':u3,'qualified_for_actual_board':False,'remaining':['Time-step and regularization refinement pending','Battery/USB operating envelope and corner sweep pending','Not integrated into the production-firmware coupled run']},'immutable':immutable,'full_electrical_qualification':False}
(P/'review.json').write_text(json.dumps(report,indent=2)+'\n')
report['U3'].update(original_with_actual_passives=u3original,time_step_refinement=u3refinement,regularization_refinement=u3smoothfine,peak_range_v=[min(u3['max_v'],u3refinement['fine_peak_v'],u3smoothfine['max_v'],u3original['max_v']),max(u3['max_v'],u3refinement['fine_peak_v'],u3smoothfine['max_v'],u3original['max_v'])],remaining=['Battery/USB operating envelope and passive tolerance/DC-bias sweeps pending','Light-load 3.49V peak needs system margin review; not a measured hardware fault','Not integrated into the production-firmware coupled run'])
previous=json.loads((H/'evidence-manifest.json').read_text())
assert all(sha(ROOT/name)==digest for name,digest in previous.items()),'Prior integration evidence changed'
report['prior_integration_evidence']={'unchanged_files_verified':len(previous),'new_models_promoted_to_coupled_run':False}
(P/'review.json').write_text(json.dumps(report,indent=2)+'\n')
lines=['Component-model review — 5 December 2026','',f'Exact TABLE interpolation: {tables["passed"]}/{tables["tests"]}. Controlled 1e-6 smoothing: {smooth["passed"]}/{smooth["tests"]} within the declared 1 ppm table-scale bound.','ngspice default TABLE rounding produces 875 uA at the U10 gate-drive table zero knot; the exact port produces zero. Original manufacturer files remain intact.','',f'U10 startup/load/off: {u10["passed"]}/{u10["total"]} bounded checks at 1 us and 0.5 us. Max output difference on the 50 us comparison grid: {u10["max_sample_difference_v"]:.9f} V.','U10 remains UNQUALIFIED for the actual circuit: the fixed RLIM parameter ignores changes to the actual ILIM resistor. At 19.1 kohm the model gives 84.615 mA; datasheet equation gives 49.959 mA. The actual PCB switches R81 through Q3, and this vendor model does not reproduce it. No PCB defect is inferred. Gear and some high-current operating points also remain unresolved.','',f'U3 actual-passive test completed: {u3["completed"]}. Capacitors are the actual C32=C33=10 uF; feedback/input passives and pin order come from integrated.net.xml. L1 includes Coilcraft 21.35 milliohm typical winding resistance.','U3 is not promoted to integrated use: refinement, complete operating envelope and coupled production firmware tests remain pending.','', 'These are unit-model tests, not a replacement diagnostic fixture claimed as an end-to-end pager test. The existing accepted active-load runs retain their documented limited models. Both PCBs and production firmware sources are unchanged.','', 'Sources:','https://www.ti.com/lit/ds/symlink/tps22950.pdf (current-limit equation)','https://www.coilcraft.com/getmedia/50632d43-da1b-4cdb-8ab4-3029cab51df3/xfl4020.pdf (L1 DCR)','https://sourceforge.net/p/ngspice/bugs/670/ (implicit TABLE rounding)','https://sourceforge.net/p/ngspice/support-requests/69/ (minimum smoothing setting; our 1e-12 attempt is rejected because numerical knot checks failed)']
lines.insert(lines.index('These are unit-model tests, not a replacement diagnostic fixture claimed as an end-to-end pager test. The existing accepted active-load runs retain their documented limited models. Both PCBs and production firmware sources are unchanged.'),'U3 follow-up: the original syntax-only TI model ALSO completes with actual passives and documented L1 resistance when given the same time allowance. The earlier 45-second comparison timed out while advancing; it is not evidence of solver failure. Four completed runs give output peaks 3.4865..3.4927 V. Halving maximum step (20 ns to 10 ns) changes the peak by 5.37 mV; reducing table smoothing 10x reproduces about 3.493 V. These envelope comparisons are not pointwise convergence of the light-load switching phase. Actual C32/C33 were 10 uF each; the older generic qualification bench used 22 uF each. No full circuit sign-off follows from that older bench.')
lines=[x.replace('refinement, complete operating envelope and coupled production firmware tests remain pending','complete operating envelope, capacitor tolerance/DC-bias corners and coupled production firmware tests remain pending') for x in lines]
(P/'report.txt').write_text('\n'.join(lines)+'\n')
if u3['completed']:
 sys.path.insert(0,str(H.parents[1]/'proof/plot-libs'));os.environ['MPLCONFIGDIR']=str(P/'mplconfig')
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,axs=plt.subplots(2,1,figsize=(11,7),constrained_layout=True)
 for ax,name,title in [(axs[0],u3name,'U3 · actual passive values, 21.35 mΩ inductor resistance'),(axs[1],'U10-table-port-trap-dcr0','U10 · startup, overload and shutdown (fixed RLIM parameter)')]:
  data=json.loads((P/(name+'-trace.json')).read_text());ax.plot([v['t']*1000 for v in data],[v['out'] for v in data],label='Model output',color='#146b91',lw=1)
  ax.plot([v['t']*1000 for v in data],[v['vin'] for v in data],label='Input supply',color='#b65c31',ls='--',lw=1)
  ax.set(title=title,xlabel='Time (ms)',ylabel='Voltage (V)');ax.grid(alpha=.2);ax.legend(loc='lower right')
 axs[0].text(.98,.68,'Peak across four runs: 3.487–3.493 V\nOriginal TI model also completes',ha='right',va='top',transform=axs[0].transAxes,fontsize=10,bbox={'facecolor':'white','edgecolor':'#ddd','alpha':.9})
 fig.suptitle('Power-model qualification — component tests only',fontsize=16)
 fig.savefig(P/'model-transients.png',dpi=170);plt.close(fig)
generators={str(f.relative_to(ROOT)):sha(f) for f in [H/n for n in ['table_port.py','qualify_tables.py','qualify_u10_static.py','reference_run.py','reference_compare.py','reference_summary.py','qualify_vendor.py']]}
(P/'generator-hashes.json').write_text(json.dumps(generators,indent=2)+'\n')
manifest={str(f.relative_to(P)):sha(f) for f in P.rglob('*') if f.is_file() and f.name!='evidence-manifest.json' and 'mplconfig' not in f.parts}
(P/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k not in ['immutable','U3']},indent=2));print('Files hashed:',len(manifest))
