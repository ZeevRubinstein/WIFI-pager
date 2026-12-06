"""Independent rising-edge linearization of the literal TI output cell."""
from pathlib import Path
import hashlib
import json
import math
import numpy as np

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
MODEL = ACTIVE/'models/SN74LVC244A.cir'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    contract = json.loads((HERE/'contract.json').read_text())
    model = MODEL.read_text()
    required = ['LOUT N1 OUT .1n', 'ROUT OUT VEE 1E8',
                'GOUT N1 OUT VALUE = {V(N1,OUT)*V(N2,VEE)*(V(IN,VEE)/V(NROH,VEE) + (1 - V(IN,VEE))/V(NROL,VEE))}',
                '.MODEL SW2 VSWITCH VON = {0.55} VOFF = {0.45} RON = 10m ROFF = 100e6',
                'RDO1 NO1 GND 1e6', 'SDO1 NO1 OUT VCC GND SW2']
    assert all(s in model for s in required)
    # Literal model/table values at VCC=2.8 V. R is a parallel damping branch,
    # not series output resistance: ideal drive -> (R || L) -> Rs -> C/load.
    R = 50+(37.5-50)*(2.8-2.3)/(3.0-2.3)
    L, C, Rs, Rg = 1e-10, 15e-12, .01, 1e8
    Gl = 1/10000+1/(1e6+Rs)
    D = 1/R+1/Rs+1/Rg
    ku, ki, kv = 1/R/D, 1/D, 1/Rs/D
    A = np.array([[-ki/L, -kv/L], [ki/(Rs*C), (kv-1)/(Rs*C)-Gl/C]])
    b = np.array([(1-ku)/L, ku/(Rs*C)])
    eig = np.linalg.eigvals(A)
    alpha, wd = -float(eig[0].real), abs(float(eig[0].imag))
    vss = float(np.linalg.solve(A, -b*2.8)[1])
    a = -vss
    beta = (b[1]*2.8-alpha*vss)/wd
    def predicted(t):
        return vss+np.exp(-alpha*t)*(a*np.cos(wd*t)+beta*np.sin(wd*t))
    dense = np.linspace(0,2e-9,20001)
    pred = predicted(dense)
    peak_index = int(np.argmax(pred))
    analytic = dict(roh_ohm=R, inductor_h=L, load_c_f=C, switch_ohm=Rs,
                    internal_shunt_ohm=Rg, output_load_conductance_s=Gl,
                    matrix=A.tolist(), forcing_per_volt=b.tolist(), final_v=vss,
                    damping_per_s=alpha, period_s=2*math.pi/wd,
                    first_peak_v=float(pred[peak_index]), first_peak_after_drive_s=float(dense[peak_index]),
                    scope='Constant-high, enabled output; ignores reverse-biased diode leakage. Not valid on negative clamp conduction or disable.')
    original = json.loads((ACTIVE/'qualification/U8-original-trace.json').read_text())
    cases = {}
    overlays = {}
    for name in ['baseline-observer','25ps','12p5ps','6p25ps','3p125ps']:
        data = np.load(HERE/name/'trace.npz')
        outcome = json.loads((HERE/name/'result.json').read_text())
        assert outcome['completed']
        t, y, drive = data['time'], data['out'], data['drive']
        i = int(np.flatnonzero((drive[1:] > 1.4) & (drive[:-1] <= 1.4))[0]+1)
        t0 = float(t[i])
        window = (t>=t0)&(t<=t0+2e-9)
        indices = np.flatnonzero(window)
        peaks = [int(j) for j in indices[1:-1] if y[j]>y[j-1] and y[j]>=y[j+1]]
        assert len(peaks)>3
        first_peak = peaks[0]
        period = float(np.median(np.diff(t[peaks])))
        common = np.linspace(0,2e-9,2001)
        observed = np.interp(common+t0,t,y)
        prediction = predicted(common)
        rmse = float(np.sqrt(np.mean((observed-prediction)**2)))
        cases[name] = dict(**outcome, drive_edge_s=t0,
                           edge_bracket_s=[float(t[i-1]),t0],
                           observed_roh_ohm=float(data['roh'][i]),
                           first_peak_v=float(y[first_peak]),
                           first_peak_after_drive_s=float(t[first_peak]-t0),
                           ringing_period_s=period,
                           analytic_peak_error_v=abs(float(y[first_peak])-analytic['first_peak_v']),
                           analytic_period_relative_error=abs(period/analytic['period_s']-1),
                           waveform_rmse_v=rmse,
                           analytic_window_all_positive=bool(np.all(y[window]>=0)),
                           drive_constant_in_window=bool(np.all(drive[window]==2.8)))
        overlays[name] = dict(time_s=common.tolist(), observed_v=observed.tolist(), analytic_v=prediction.tolist())
        if name=='baseline-observer':
            stride=max(1,len(t)//5000)
            picked=list(range(0,len(t),stride))
            baseline_exact = len(picked)==len(original) and all(q['t']==t[j] and q['out']==y[j] and q['vin']==data['vin'][j] and q['input_a']==-data['input_current'][j] for q,j in zip(original,picked))
    limits=contract['diagnostic_comparison_limits']
    refined=cases['3p125ps']
    checks=dict(model_unchanged=sha(MODEL)==contract['model_sha256'], baseline_retained_samples_exact=baseline_exact,
                source_drive_within_supply=all(c['min_drive_v']>=0 and c['max_drive_v']<=2.8 for c in cases.values()),
                linearization_domain=all(c['analytic_window_all_positive'] and c['drive_constant_in_window'] and abs(c['observed_roh_ohm']-R)<1e-9 for c in cases.values()),
                first_peak_refinement=abs(refined['first_peak_v']-cases['6p25ps']['first_peak_v'])<=limits['first_peak_change_between_refinements_v'],
                analytic_peak=refined['analytic_peak_error_v']<=limits['analytic_first_peak_error_v'],
                analytic_period=refined['analytic_period_relative_error']<=limits['analytic_ringing_period_relative_error'],
                analytic_waveform=refined['waveform_rmse_v']<=limits['first_two_ns_waveform_rmse_v'])
    result=dict(status='DIAGNOSTIC_AGREEMENT' if all(checks.values()) else 'PARTIAL_DIAGNOSIS', checks=checks,
                analytic=analytic,cases=cases, limits=limits, model_qualified=False,
                full_board_or_firmware_test=False,
                interpretation='The literal output cell is an underdamped network driven by an ideal step. Assess agreement fields individually; no voltage clipping or model replacement is performed.')
    protected=json.loads((ACTIVE/'spi-fifo-review/protected-before.json').read_text())
    root=ACTIVE.parents[3]
    mismatches=[p for p,h in protected.items() if not (root/p).is_file() or sha(root/p)!=h]
    assert not mismatches,mismatches
    result['preservation']=dict(checked=len(protected),mismatches=mismatches,source_sha256={str(MODEL.relative_to(root)):sha(MODEL)})
    result['baseline_saved_samples_compared']=len(original)
    (HERE/'review.json').write_text(json.dumps(result,indent=2)+'\n')
    (HERE/'overlays.json').write_text(json.dumps(overlays)+'\n')
    print(json.dumps(dict(status=result['status'],checks=checks,analytic=analytic,cases={n:{k:v for k,v in c.items() if k in ['first_peak_v','ringing_period_s','waveform_rmse_v','max_out_v','min_out_v','analytic_peak_error_v','analytic_period_relative_error']} for n,c in cases.items()}),indent=2))


if __name__=='__main__':
    main()
