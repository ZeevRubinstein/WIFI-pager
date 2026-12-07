"""Screen published battery boxes against the current, unchanged enclosure.

This is a dimensional rejection screen, not an exact pack, wiring, swelling,
assembly-path or physical fit qualification. Sales dimensions are explicitly
kept separate from tolerance maxima. No production CAD is written.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import numpy as np
import manifold3d as md
import trimesh

HERE = Path(__file__).resolve().parent
OUT = HERE / 'sourcing-2026-12-06'
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('battery_envelope_model', HERE / 'build.py')
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)

# Dimensions are L/W/T in the assembly X/Y/Z axes. The existing pack centre
# and rear lining position are retained; no translation/rotation optimization.
CASES = [
    ('existing-growth-control', [62.7, 35.7, 6.36], 'Existing engineering reservation, not vendor-qualified swelling'),
    ('bak-sales-nominal', [63.0, 35.0, 4.8], 'Farnell sales dimensions; not a tolerance bound'),
    ('bak-datasheet-max', [64.0, 36.0, 5.0], 'PDF text: 63+/-1, 35+/-1, 4.8+/-0.2; drawing not visually verified'),
    ('tinytronics-pkcell-max', [65.0, 36.0, 5.3], 'Direct product page maximum dimensions'),
    ('eckstein-datasheet-lead', [62.3, 35.3, 5.3], 'Unconfirmed shipped revision; seller also lists 62 and 70 mm lengths'),
    ('sollan-26962-sales', [50.0, 34.0, 5.0], 'Conflicting product specifications; no protection/current qualification'),
]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def overlap(a, b):
    aa = np.asarray(a.bounding_box()).reshape(2, 3)
    bb = np.asarray(b.bounding_box()).reshape(2, 3)
    if np.any(np.minimum(aa[1], bb[1])-np.maximum(aa[0], bb[0]) <= 1e-7):
        return 0.0
    value = float((a ^ b).volume())
    assert np.isfinite(value) and value >= -1e-8
    return max(value, 0.0)


def main():
    OUT.mkdir(exist_ok=True)
    before = model.protected_hashes()
    geometry = json.loads((HERE/'geometry.json').read_text())
    assert before == geometry['protected_source_sha256']
    parts, hardware, springs, env, _, _, _ = model.build()
    bounds = np.asarray(env['battery'].bounding_box()).reshape(2, 3)
    centre = (bounds[0, :2]+bounds[1, :2])/2
    back = float(bounds[1, 2])
    meshes = {}
    for name in ['rear-shell', 'battery-retainer-1', 'battery-retainer-2']:
        path = HERE/'inspection-stl'/(name+'-assembly.stl')
        assert sha(path) == geometry['parts'][name]['assembly_sha256']
        mesh = trimesh.load(path, force='mesh')
        assert mesh.is_volume and mesh.is_watertight
        meshes[name] = md.Manifold(md.Mesh64(np.asarray(mesh.vertices, dtype=np.float64),
                                           np.asarray(mesh.faces, dtype=np.uint64)))
    obstacles = {**parts, **hardware, **springs,
                 **{k:v for k,v in env.items() if k not in ['battery', 'battery-growth']}}
    rows = []
    for name, dimensions, basis in CASES:
        length, width, thickness = dimensions
        origin = [float(centre[0]-length/2), float(centre[1]-width/2), back-thickness]
        box = model.b.box(*origin, *dimensions)
        collisions = {k:overlap(box,v) for k,v in obstacles.items()}
        collisions = {k:v for k,v in collisions.items() if v>1e-4}
        # Re-open previously exported meshes instead of relying solely on the
        # in-memory CAD. Same boolean kernel, not independent physical evidence.
        serialized = {k:overlap(box,v) for k,v in meshes.items()}
        for k,v in serialized.items():
            assert abs(v-overlap(box, parts[k])) < 0.002, (name,k,v)
        rows.append(dict(case=name, dimensions_mm=dimensions, basis=basis,
                         origin_mm=origin, overlaps_mm3=collisions,
                         serialized_stl_overlap_mm3=serialized,
                         fits_tested_obstacles=not collisions,
                         selected=False, physical_fit_proven=False))
    assert rows[0]['fits_tested_obstacles'], 'Original reservation no longer clears'
    assert not rows[2]['fits_tested_obstacles'], 'Investigate unexpected tolerance-max clearance'
    assert not rows[3]['fits_tested_obstacles'], 'Investigate unexpected 65x36 clearance'
    assert model.protected_hashes() == before
    output = dict(status='NO PACK SELECTED; DIMENSIONAL SCREEN ONLY',
                  fixed_xy_centre_mm=centre.tolist(), fixed_pack_back_z_mm=back,
                  source_geometry_sha256=sha(HERE/'geometry.json'),
                  source_script_sha256=sha(Path(__file__)), protected_count=len(before),
                  protected_unchanged=True, rows=rows,
                  limits=['Rectangular envelopes only; some source dimensions are unqualified.',
                          'No cable/PCM/NTC attachment, swelling, printing tolerance or insertion-path acceptance.',
                          'A clear box does not prove retention, electrical compatibility or 16-hour runtime.',
                          'Intersections identify an envelope failure, not an observed physical collision.',
                          'Both boards and all existing CAD/STLs were read only.'])
    (OUT/'envelope-screen.json').write_text(json.dumps(output,indent=2)+'\n')
    os.environ.setdefault('MPLCONFIGDIR', '/private/tmp/pager-battery-sourcing-mpl')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    fig, axes = plt.subplots(1, 3, figsize=(12, 5.5), facecolor='white')
    section_z = 22.5
    for ax, row, title in zip(axes, rows[1:4], ['BAK nominal sales size', 'BAK tolerance maxima', 'TinyTronics maximum size']):
        for polygon in parts['rear-shell'].slice(section_z).to_polygons():
            q = np.asarray(polygon)
            ax.plot(q[:,0],q[:,1],color='#65717e',lw=1)
        x,y,z = row['origin_mm'];length,width,thickness = row['dimensions_mm']
        ax.add_patch(Rectangle((x,y),length,width,facecolor='#e1ecf5',edgecolor='#19578b',alpha=.8,lw=1.2))
        solid = model.b.box(x,y,z,length,width,thickness)
        for polygon in (solid ^ parts['rear-shell']).slice(section_z).to_polygons():
            q = np.asarray(polygon)
            ax.fill(q[:,0],q[:,1],color='#c52c35')
        # Draw the actual rear-shell contours again over the pack fill.
        for polygon in parts['rear-shell'].slice(section_z).to_polygons():
            q = np.asarray(polygon)
            ax.plot(q[:,0],q[:,1],color='#65717e',lw=.8)
        vol = row['overlaps_mm3'].get('rear-shell',0)
        ax.set_title(f'{title}\n{length:g} x {width:g} x {thickness:g} mm',fontsize=10)
        ax.text(.5,-.25,f'Rear-shell overlap: {vol:.2f} mm³',transform=ax.transAxes,ha='center',fontsize=10,
                color='#a3212d' if vol else '#19578b')
        ax.set(xlim=(-2,73),ylim=(63,-3),aspect='equal')
        ax.set_xlabel('Assembly X (mm)');ax.set_ylabel('Y (mm)')
        ax.spines[['top','right']].set_visible(False)
    fig.suptitle('Battery selection: nominal dimensions can hide enclosure interference',fontsize=14,y=.98)
    fig.text(.045,.08,'Actual rear-shell section at Z = 22.5 mm. Blue: stated pack box. Red: intersecting area. Volumes are full 3D overlaps.',fontsize=9)
    fig.text(.045,.035,'Screen only: no pack selected, no cable/swelling/tolerance acceptance, no PCB changes. Existing plastics are not released.',fontsize=9,color='#a3212d')
    fig.subplots_adjust(left=.045,right=.98,top=.84,bottom=.30,wspace=.25)
    fig.savefig(OUT/'battery-envelope-review.png',dpi=160)
    print(json.dumps({'protected_unchanged':True, 'cases':[
        {k:r[k] for k in ['case','fits_tested_obstacles','overlaps_mm3']} for r in rows]},indent=2))


if __name__ == '__main__':
    main()
