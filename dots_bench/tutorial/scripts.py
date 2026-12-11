"""The help-video scripts, one per feature. Each is a generator taking a
runner.Tutor and yielding how many seconds to hold (see runner.py).

SCRIPTS maps a file name to (title for the panel, script, number of steps).
"""

import bmesh
import bpy
from mathutils import Matrix, Vector

MOLD = "DOTSBENCH_PT_mold"


def _bounds(obj):
    box = [Vector(c) for c in obj.bound_box]
    if all(c.length == 0 for c in box) and obj.type == 'MESH':
        box = [v.co for v in obj.data.vertices]   # not evaluated yet
    co = [obj.matrix_world @ c for c in box]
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


def ready_master(t, parting=True, vents=True):
    """The monkey, checked and ready (done before filming starts): solid,
    parting suggested, pour point and vents placed."""
    monkey = add_monkey(t)
    t.op("dots_bench.mold_repair", mode='REBUILD')
    s = t.scene.dots_bench_mold
    s.opens, s.direction = 'TWO', 'POS_Z'
    if parting:
        t.op("dots_bench.mold_suggest_parting")
    if vents:
        t.op("dots_bench.mold_air_traps")
    for o in t.scene.objects:
        o.select_set(o == monkey)
    t.window.view_layer.objects.active = monkey
    return monkey


def _hit_from_above(obj, x, y):
    """World point where a ray straight down at x, y first meets obj."""
    inv = obj.matrix_world.inverted()
    lo, hi = _bounds(obj)
    origin = inv @ Vector((x, y, hi.z + 10))
    direction = (inv.to_3x3() @ Vector((0, 0, -1))).normalized()
    ok, co, _n, _i = obj.ray_cast(origin, direction)
    return obj.matrix_world @ co if ok else None


def _span(objs, lift=None):
    """Bounds of objects, as if each were moved by lift[part]."""
    from ..mold.box import PART
    lift = lift or {}
    los, his = [], []
    for o in objs:
        lo, hi = _bounds(o)
        off = lift.get(o.get(PART), Vector())
        los.append(lo + off)
        his.append(hi + off)
    return (Vector([min(v[i] for v in los) for i in range(3)]),
            Vector([max(v[i] for v in his) for i in range(3)]))


def skin_and_shell(t):
    from ..mold import calc
    from ..mold.box import PART
    from ..mold.shell import shell_pieces
    from ..mold.settings import material_info
    s = t.scene.dots_bench_mold
    monkey = ready_master(t)
    shell = "DOTSBENCH_PT_mold_shell"
    t.focus(MOLD, shell)
    t.view((0.55, -1.0, 0.35), around=(0, 0, 0), distance=190)
    t.title("Skin & Shell", "Dot's Bench  |  Mold Making")
    yield 3.5

    t.caption("A mother mold: a thin silicone skin held in a hard printed shell. "
              "It takes far less silicone than a box.")
    t.orbit(35, 4.0)
    yield 4.5

    t.caption("The monkey is already solid, with a parting and vents suggested "
              "(see the Silicone Box video).", step=False)
    yield 3.5

    t.sidebar(True)
    s.skin_method = 'POURED'
    t.caption("Poured: the shell closes round the master, which hangs from a printed "
              "stem, and silicone is poured into the gap. Brushed: you paint the skin on.")
    yield 5.0
    t.caption("Skin is how thick the silicone is. Below it: the printed wall, the "
              "flanges and bolts, the lugs that hold the skin, and the ribs.", step=False)
    yield 5.0
    yield from t.click("Build Shell", "dots_bench.mold_build_shell")
    t.sidebar(False)
    # The parting plane and the pour and vent markers have done their job:
    # hide them so the pieces read clearly.
    keep = set(shell_pieces(monkey)) | {monkey}
    for o in t.scene.objects:
        if o not in keep:
            o.hide_set(True)
    yield 2.0

    pieces = {}
    for o in shell_pieces(monkey):
        pieces.setdefault(o[PART], o)
    lift = {'SHELL_TOP': Vector((0, 0, 50)), 'SHELL_BOTTOM': Vector((0, 0, -20)),
            'STEM': Vector((0, 0, 50))}
    t.caption("Pulled apart: the two shell halves, and the stem the master hangs "
              "from, which later becomes the pour channel for your casts.")
    for part, off in lift.items():
        if part in pieces:
            t.move(pieces[part], off, 2.0)
    lo, hi = _span(shell_pieces(monkey) + [monkey], lift)
    t.frame(lo, hi, (0.7, -1.0, 0.4), seconds=2.0, fill=3.7)
    yield 2.2
    items = []
    if 'SHELL_TOP' in pieces:
        lo, hi = _bounds(pieces['SHELL_TOP'])
        items.append((Vector(((lo.x + hi.x) / 2, lo.y, (lo.z + hi.z) / 2)), "Shell top"))
    if 'SHELL_BOTTOM' in pieces:
        lo, hi = _bounds(pieces['SHELL_BOTTOM'])
        items.append((Vector(((lo.x + hi.x) / 2, lo.y, (lo.z + hi.z) / 2)), "Shell bottom"))
        items.append((Vector((hi.x - s.flange_w / 2, (lo.y + hi.y) / 2, hi.z)),
                      "Flange, bolt holes"))
    if 'STEM' in pieces:
        lo, hi = _bounds(pieces['STEM'])
        items.append((Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z)), "Stem"))
    items.append((monkey.matrix_world.translation + Vector((0, 0, _bounds(monkey)[1].z * 0.6)),
                  "Master"))
    t.markers(items)
    yield 6.0
    t.markers([])

    t.caption("Ribs stiffen the thin printed wall instead of a solid block, so the "
              "shell prints faster with less plastic.")
    if 'SHELL_TOP' in pieces:
        top = pieces['SHELL_TOP']
        lo, hi = _bounds(top)            # already lifted
        c = (lo + hi) / 2
        t.view((0.8, -1.0, 0.7), around=c, distance=(hi - lo).length * 1.7, seconds=2.0)
        yield 2.2
        # The fins run on a grid through the middle: point at two of them.
        step = max(s.rib_spacing, s.box_shell * 4)
        mc = (_bounds(monkey)[0] + _bounds(monkey)[1]) / 2
        hits = [_hit_from_above(top, mc.x, mc.y - step * 0.45),
                _hit_from_above(top, mc.x + step * 0.45, mc.y)]
        t.markers([(p, "Ribs" if i == 0 else "") for i, p in enumerate(hits) if p])
        t.orbit(-50, 4.5)
        yield 4.8
        t.markers([])
    else:
        t.orbit(-70, 5.0)
        yield 5.5

    if 'SHELL_BOTTOM' in pieces:
        lo, hi = _bounds(pieces['SHELL_BOTTOM'])
        t.caption("Inside, pockets form lugs on the skin that lock it into the shell, "
                  "so it can't sag or shift while you cast.")
        hidden = [monkey] + [pieces[p] for p in ('SHELL_TOP', 'STEM') if p in pieces]
        for o in hidden:
            o.hide_set(True)
        t.view((0.3, -0.6, 1.0), around=((lo + hi) / 2), distance=(hi - lo).length * 1.45,
               seconds=2.0)
        yield 5.5
        for o in hidden:
            o.hide_set(False)

    name = material_info('MOLD', s.mold_material)[0]
    need = calc.mold_needs(s, s.shell_skin)
    t.sidebar(True)
    t.caption("The panel works out the skin: %.0f g of %s, mixed as it shows."
              % (need['g'], name))
    lo, hi = _span(shell_pieces(monkey) + [monkey], lift)
    t.frame(lo, hi, (0.7, -1.0, 0.4), seconds=2.0, fill=3.7)
    yield 5.0
    s.show_shell_steps = True
    t.caption("How to Make It lists every step: hang the master, bolt the halves, pour "
              "the skin, then demold. Print the pieces with Printer & Export.")
    yield 7.0
    s.show_shell_steps = False
    t.sidebar(False)
    t.title("Skin & Shell", "Dot's Bench  |  Mold Making")
    yield 2.5


SCRIPTS = {
    "mold-silicone-box": ("Silicone Box", silicone_box, 9),
    "mold-skin-shell": ("Skin & Shell", skin_and_shell, 7),
}
