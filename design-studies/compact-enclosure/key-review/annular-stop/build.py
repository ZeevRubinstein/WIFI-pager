"""Annular-stop correction against the unchanged R2 assembly and native PCBs.

Engineering candidate only. Fixed stop replaces the remote adjustable screw.
Tip height is a per-key CAD parameter; physical switch calibration is unresolved.
No source R2, PCB, electrical BOM or supplier package is written.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
R2 = HERE.parents[1] / 'assembly-r2'
ROOT = R2.parents[2]
spec = importlib.util.spec_from_file_location('r2_annular_base', R2 / 'build.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
STOP_Z = 4.0
STOP_OUTER_R = 3.1
SPRING_BORE_R = 1.6
TIP_Z = {str(i): 9.4 for i in range(1, 5)}


def key(x, number, tip_z):
    y = b.KEY_Y
    s = b.rbox(x-3, y-3, -.6, 6, 6, 1.8, .35)
    s += b.rbox(x-4, y-3.3, 1.2, 8, 6.6, 2, .5)
    # Keep the existing guide diameter and manufacturer's rounded test-tip shape.
    # This is a nominal geometric shape, not a qualified printed contact surface.
    s += b.post(x, y, 3.1, .95, tip_z-.65-3.1)
    profile = [[0, tip_z-.75], [.5, tip_z-.75], [.5, tip_z-.2]]
    profile += [[.3+.2*math.cos(a), tip_z-.2+.2*math.sin(a)]
                for a in np.linspace(0, math.pi/2, 9)[1:]]
    profile += [[0, tip_z]]
    s += b.C([profile]).revolve(48).translate((x, y, 0))
    for n in range(number):
        s -= b.post(x+(n-(number-1)/2), y, -.65, .25, .4)
    for a, c in b.MOUNTS:
        s -= b.post(a, c, 1.1, 3.05, 2.2)
    return s


def build(tip_z=None):
    tip_z = TIP_Z if tip_z is None else tip_z
    parts, hardware, springs, env, cfg = b.build()
    frame = parts['retaining-frame']
    rings = {}
    for i in range(1, 5):
        x, y = cfg['anchors'][f'K{i}']['xy']
        # Remove only the redundant raised insert boss; preserve the bridge.
        frame -= b.post(x, b.STOP_Y, 7.8, 3.36, .6)
        frame += b.post(x, b.STOP_Y, 5.0, 1.61, 2.8)
        ring = (b.post(x, y, STOP_Z, STOP_OUTER_R, 1.3)
                - b.post(x, y, STOP_Z-.1, SPRING_BORE_R, 1.5))
        frame += ring
        rings[f'stop-ring-{i}'] = ring
        parts[f'key-{i}'] = key(x, i, float(tip_z[str(i)]))
    parts['retaining-frame'] = frame
    hardware = {k: v for k, v in hardware.items()
                if not k.startswith(('stop-', 'lock-nut-', 'key-wear-pad-', 'key-pad-film-'))}
    return parts, hardware, springs, env, cfg, rings


def protected_hashes():
    paths = [p for p in R2.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    board_records = json.loads((R2 / 'native-pcb-envelopes.json').read_text())['boards']
    for rec in board_records.values():
        p = ROOT / rec['path']
        assert hashlib.sha256(p.read_bytes()).hexdigest() == rec['sha256']
        paths.append(p)
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    before = protected_hashes()
    parts, hardware, springs, env, cfg, rings = build()
    out = HERE / 'inspection-stl'
    out.mkdir(exist_ok=True)
    records = {}
    for name in ['retaining-frame', 'key-1', 'key-2', 'key-3', 'key-4']:
        solid = parts[name]
        assert len(solid.decompose()) == 1, (name, 'disconnected')
        mesh = b.mesh(solid)
        path = out / f'{name}-assembly.stl'
        mesh.export(path)
        actual = trimesh.load(path, force='mesh')
        assert actual.is_watertight and actual.is_winding_consistent
        assert np.isfinite(actual.volume) and abs(actual.volume-solid.volume()) < .05
        records[name] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                             bounds_mm=actual.bounds.tolist(), volume_mm3=float(actual.volume))
    assert protected_hashes() == before
    (HERE / 'geometry.json').write_text(json.dumps(dict(
        status='MECHANICAL CANDIDATE; NOT RELEASED; DO NOT PRINT',
        parts=records, nominal_tip_z_mm=TIP_Z, nominal_stroke_mm=.8,
        per_key_calibration='Tip length parameter, not an in-place screw adjustment; process unqualified.',
        stop=dict(face_z_mm=STOP_Z, outer_radius_mm=STOP_OUTER_R, bore_radius_mm=SPRING_BORE_R),
        preserved_files=before, source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()), indent=2)+'\n')
    print(json.dumps({'exported_parts': list(records), 'preserved_files': len(before),
                      'release_ready': False}), flush=True)


if __name__ == '__main__':
    main()
