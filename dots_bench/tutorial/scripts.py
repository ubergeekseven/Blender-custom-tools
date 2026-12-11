"""The help-video scripts, one per feature. Each is a generator taking a
runner.Tutor and yielding how many seconds to hold (see runner.py).

SCRIPTS maps a file name to (title for the panel, script, number of steps).
"""

import bmesh
import bpy
from mathutils import Matrix, Vector

MOLD = "DOTSBENCH_PT_mold"


def _bounds(obj):
    co = [obj.matrix_world @ v.co for v in obj.data.vertices]
    lo = Vector([min(c[i] for c in co) for i in range(3)])
    hi = Vector([max(c[i] for c in co) for i in range(3)])
    return lo, hi


def add_monkey(t, width=60.0):
    """Blender's monkey head, ``width`` mm across, as the selected master."""
    bm = bmesh.new()
    bmesh.ops.create_monkey(bm, matrix=Matrix.Scale(width / 2.73, 4))
    me = bpy.data.meshes.new("Monkey")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new("Monkey", me)
    t.scene.collection.objects.link(obj)
    for o in t.scene.objects:
        o.select_set(False)
    obj.select_set(True)
    t.window.view_layer.objects.active = obj
    t.scene.dots_bench_mold.master = obj
    return obj


def silicone_box(t):
    from ..mold import calc
    from ..mold.box import PART, box_pieces
    from ..mold.flow import POUR_KEY
    from ..mold.ops import plan_objects
    from ..mold.settings import material_info
    s = t.scene.dots_bench_mold
    monkey = add_monkey(t)
    t.focus(MOLD)
    t.view((0.55, -1.0, 0.35), around=(0, 0, 0), distance=190)
    t.title("Silicone Box", "Dot's Bench  |  Mold Making")
    yield 3.5

    t.caption("Start with the master you want copies of. Here it's Blender's monkey "
              "head, 60 mm across, selected.")
    t.orbit(40, 4.0)
    yield 4.5

    t.sidebar(True)
    t.caption("Mold Making checks it first. The monkey has open holes, so Rebuild Solid "
              "remakes it as one closed solid that silicone can't leak into.")
    yield 2.5
    yield from t.click("Rebuild Solid", "dots_bench.mold_repair", mode='REBUILD')
    yield 3.5

    t.focus(MOLD, "DOTSBENCH_PT_mold_direction")
    s.opens, s.direction = 'TWO', 'POS_Z'
    t.caption("How It Comes Out: a two-part mold, pulling apart up and down. "
              "Check Draft colours what will release.")
    yield 2.5
    yield from t.click("Check Draft", "dots_bench.mold_check_draft")
    t.sidebar(False)
    yield 1.5
    t.caption("Green pulls out cleanly, yellow drags, red would lock the mold. "
              "Soft silicone stretches over small red areas like the ears.", step=False)
    t.orbit(-60, 5.0)
    yield 5.5
    t.op("dots_bench.mold_clear_map")

    t.focus(MOLD, "DOTSBENCH_PT_mold_pouring")
    t.sidebar(True)
    t.caption("Pouring & Air: Suggest Pour & Vents marks where to pour in and where "
              "air would be trapped.")
    yield 2.5
    yield from t.click("Suggest Pour & Vents", "dots_bench.mold_air_traps")
    t.sidebar(False)
    marks = plan_objects(monkey, 'AIR_TRAP')
    pour = [o for o in marks if o.get(POUR_KEY)]
    vents = [o for o in marks if not o.get(POUR_KEY)]
    t.markers([(o.matrix_world.translation, "Pour point") for o in pour] +
              [(o.matrix_world.translation, "Vents" if i == 0 else "")
               for i, o in enumerate(vents)])
    t.view((0.4, -1.0, 0.8), seconds=1.5)
    yield 5.0
    t.markers([])

    t.focus(MOLD, "DOTSBENCH_PT_mold_parting")
    t.sidebar(True)
    t.caption("Parting: Suggest Parting puts a flat split at the widest outline, "
              "where the two halves will meet.")
    yield 2.5
    yield from t.click("Suggest Parting", "dots_bench.mold_suggest_parting")
    t.sidebar(False)
    t.view((0.6, -1.0, 0.25), seconds=1.5)
    yield 3.5

    t.focus(MOLD, "DOTSBENCH_PT_mold_box")
    t.sidebar(True)
    s.box_type, s.box_shape, s.add_spout = 'TWO_PART', 'FOLLOW', True
    t.caption("Silicone Box: Two Part, with walls that follow the shape to save "
              "silicone. Build Box makes the printed pieces.")
    yield 3.0
    yield from t.click("Build Box", "dots_bench.mold_build_box")
    t.sidebar(False)
    yield 2.5

    pieces = {}
    for o in box_pieces(monkey):
        pieces.setdefault(o[PART], o)
    t.caption("Pulled apart: walls, base, a parting board with round keys, and a pour "
              "spout and vents to glue on the master.")
    # Lift the walls clear of the spout and vents on the master, so they show.
    lift = {'BASE': Vector((0, 0, -35))}
    if 'RING' in pieces:
        tops = [_bounds(o)[1].z for o in box_pieces(monkey) if o[PART] in ('SPOUT', 'VENT')]
        top = max(tops + [_bounds(monkey)[1].z])
        lift['RING'] = Vector((0, 0, max(55.0, top + 12 - _bounds(pieces['RING'])[0].z)))
    for part, off in lift.items():
        if part in pieces:
            t.move(pieces[part], off, 2.0)
    # Frame everything as it will be once pulled apart.
    los, his = [], []
    for o in box_pieces(monkey):
        lo, hi = _bounds(o)
        off = lift.get(o[PART], Vector())
        los.append(lo + off)
        his.append(hi + off)
    lo = Vector([min(v[i] for v in los) for i in range(3)])
    hi = Vector([max(v[i] for v in his) for i in range(3)])
    t.frame(lo, hi, (0.7, -1.0, 0.35), seconds=2.0)
    yield 2.2
    names = {'RING': "Walls", 'BASE': "Base", 'BOARD': "Parting board",
             'SPOUT': "Pour spout", 'VENT': "Vents"}
    items = []
    for part, label in names.items():
        o = pieces.get(part)
        if o is None:
            continue
        lo, hi = _bounds(o)
        if part in ('SPOUT', 'VENT'):
            p = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z))
        else:
            p = Vector(((lo.x + hi.x) / 2, lo.y, (lo.z + hi.z) / 2))
        items.append((p, label))
    t.markers(items)
    yield 6.0
    t.markers([])

    name = material_info('MOLD', s.mold_material)[0]
    first = calc.mold_needs(s, s.box_first) if s.box_first >= 0 else None
    total = calc.mold_needs(s, s.box_silicone)
    t.sidebar(True)
    if first:
        t.caption("The panel works out the silicone: %.0f g of %s for the first half, "
                  "%.0f g for the second." % (first['g'], name, total['g'] - first['g']))
    else:
        t.caption("The panel works out the silicone: %.0f g of %s." % (total['g'], name))
    yield 5.0
    t.caption("Then Printer & Export checks each piece fits your printer's bed and "
              "saves them ready to print. The Silicone Box panel lists how to pour.")
    t.focus(MOLD, "DOTSBENCH_PT_mold_printer")
    t.orbit(50, 5.5)
    yield 6.0
    t.sidebar(False)
    t.title("Silicone Box", "Dot's Bench  |  Mold Making")
    yield 2.5


SCRIPTS = {
    "mold-silicone-box": ("Silicone Box", silicone_box, 9),
}
