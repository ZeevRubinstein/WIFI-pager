"""Observe the unchanged rejected TI component bench; not a whole-board test."""
from pathlib import Path
import hashlib
import json
import sys
import time
import numpy as np

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
sys.path.insert(0, str(ACTIVE.parent))
from circuit import Spice

CASES = {'baseline-observer': .5e-9, '25ps': 25e-12, '12p5ps': 12.5e-12, '6p25ps': 6.25e-12, '3p125ps': 3.125e-12}
SIGNALS = {'time': 'time', 'out': 'v(out)', 'vin': 'v(vin)', 'input_current': 'i(Vinput)',
           'input': 'v(sig)', 'enable_input': 'v(oe)',
           'drive': 'v(xu8.xu1.xuout.n1)', 'roh': 'v(xu8.xu1.xuout.nroh)',
           'rol': 'v(xu8.xu1.xuout.nrol)', 'enabled': 'v(xu8.xu1.xuout.n2)'}


def main():
    name = sys.argv[1]
    step = CASES[name]
    out = HERE/name
    out.mkdir(exist_ok=False)
    source = ACTIVE/'models/SN74LVC244A.cir'
    model_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    assert model_hash == '4c0b38fa66124e2805d1651b0273511b3d3d43981139bc9241a684a41504df70'
    original = (ACTIVE/'qualification/U8-original.cir').read_text()
    extra = [v for k,v in SIGNALS.items() if k not in ['time', 'out', 'vin', 'input_current']]
    deck = original.replace('.save v(vin) v(out) i(Vinput)', '.save v(vin) v(out) i(Vinput) '+' '.join(extra))
    assert deck.replace(' '+' '.join(extra), '') == original
    (out/'observed.cir').write_text(deck)
    spice = Spice()
    result = dict(model_sha256=model_hash, case=name, max_step_s=step, completed=False,
                  changes='Additional saved vectors only; refined cases reduce maximum integration step. No model or circuit edits.')
    start = time.monotonic()
    try:
        spice.load(deck)
        spice.cmd(f'tran 5e-10 1e-6 0 {step:.12g} uic')
        data = {}
        for key, signal in SIGNALS.items():
            ptr = spice.lib.ngGet_Vec_Info(signal.encode())
            if not ptr or not ptr.contents.real or ptr.contents.length < 1:
                raise RuntimeError('Missing observation vector: '+signal)
            vec = ptr.contents
            data[key] = np.array([vec.real[i] for i in range(vec.length)])
        assert all(len(v) == len(data['time']) for v in data.values())
        assert abs(data['time'][-1]-1e-6) < 1e-15
        np.savez_compressed(out/'trace.npz', **data)
        result.update(completed=True, end_s=float(data['time'][-1]), points=len(data['time']),
                      min_out_v=float(data['out'].min()), max_out_v=float(data['out'].max()),
                      min_drive_v=float(data['drive'].min()), max_drive_v=float(data['drive'].max()))
    except Exception as exc:
        result['error'] = str(exc)
        raise
    finally:
        result['wall_s'] = time.monotonic()-start
        (out/'ngspice.log').write_text('\n'.join(spice.lines)+'\n')
        (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
