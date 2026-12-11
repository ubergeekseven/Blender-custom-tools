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


def _front(o, lift=None):
    lo, hi = _bounds(o)
    return Vector(((lo.x + hi.x) / 2, lo.y, (lo.z + hi.z) / 2)) + (lift or Vector())


def _top(o, lift=None):
    lo, hi = _bounds(o)
    return Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z)) + (lift or Vector())


def _hide_helpers(t, keep):
    """Hide the parting planes and the pour and vent markers once a mold is
    built, so the pieces read clearly."""
    for o in t.scene.objects:
        if o not in keep:
            o.hide_set(True)


def _explode(t, pieces, lift, seconds=2.0):
    for o in pieces:
        off = lift.get(o.get(BOX_PART))
        if off is not None:
            t.move(o, off, seconds)


SUB = "Dot's Bench  |  Mold Making"
BOX_PART = "dots_bench_box_part"   # mold.box.PART


def printed_mold(t):
    from ..mold import calc
    from ..mold.pmold import printed_pieces
    from ..mold.settings import material_info
    s = t.scene.dots_bench_mold
    monkey = ready_master(t)
    s.pm_pour = 'FUNNEL'
    panel = "DOTSBENCH_PT_mold_printed"
    t.focus(MOLD, panel)
    t.view((0.55, -1.0, 0.35), around=(0, 0, 0), distance=190)
    t.title("Printed Mold", SUB + "  |  Concrete & Plaster")
    yield 3.5

    t.caption("A printed mold you pour concrete or plaster straight into. It comes "
              "apart and is used again, with no silicone at all.")
    t.orbit(35, 4.0)
    yield 4.5
    t.sidebar(True)
    t.caption("It splits at your parting planes: here one, at the widest outline. "
              "Add Planes to Fit Bed adds more when the mold is bigger than your bed.")
    yield 5.0
    t.caption("Funnel closes the mold all round; you pour through a funnel and sprue "
              "on top. Open Top suits planters and pavers, with a core for hollow casts.")
    yield 5.5
    t.caption("Printed wall, ribs, flanges and bolts work as in Skin & Shell. Min Draft "
              "is how steep a wall may be and still slide out.", step=False)
    yield 4.5
    yield from t.click("Build Printed Mold", "dots_bench.mold_build_printed")
    pieces = printed_pieces(monkey)
    _hide_helpers(t, set(pieces) | {monkey})
    yield 1.5
    if s.printed_problems:
        t.caption("The check: a hard mold can't stretch, so the panel lists every piece "
                  "that would lock on the cast. The monkey's ears and eyes do. For shapes "
                  "like this, use silicone.")
    else:
        t.caption("The check: every piece comes off cleanly, so the mold opens without "
                  "breaking the cast.")
    yield 7.0
    t.sidebar(False)

    by_z = sorted(pieces, key=lambda o: _bounds(o)[1].z)
    lift = {}
    if len(by_z) >= 2:
        lift = {by_z[-1].name: Vector((0, 0, 45)), by_z[0].name: Vector((0, 0, -25))}
    for o in pieces:
        if o.name in lift:
            t.move(o, lift[o.name], 2.0)
    t.caption("Pulled apart: two printed halves with flanges that bolt together, and "
              "the funnel on top where the concrete goes in.")
    los, his = [], []
    for o in pieces + [monkey]:
        lo, hi = _bounds(o)
        off = lift.get(o.name, Vector())
        los.append(lo + off)
        his.append(hi + off)
    lo = Vector([min(v[i] for v in los) for i in range(3)])
    hi = Vector([max(v[i] for v in his) for i in range(3)])
    t.frame(lo, hi, (0.7, -1.0, 0.4), seconds=2.0, fill=3.7)
    yield 2.2
    items = [(monkey.matrix_world.translation + Vector((0, 0, 8)), "The cast")]
    if len(by_z) >= 2:
        top, bottom = by_z[-1], by_z[0]
        items.append((_front(top), "Top half"))
        items.append((_front(bottom), "Bottom half"))
        tl, th = _bounds(top)
        funnel = _hit_from_above(top, (tl.x + th.x) / 2, (tl.y + th.y) / 2)
        if funnel is not None:
            items.append((funnel, "Funnel"))
        bl, bh = _bounds(bottom)
        items.append((Vector((bh.x - s.flange_w / 2, (bl.y + bh.y) / 2, bh.z)),
                      "Flange, bolt holes"))
    t.markers(items)
    yield 6.5
    t.markers([])

    t.caption("Ribs stiffen the thin printed walls, so the mold takes less plastic "
              "and less time to print.")
    if len(by_z) >= 2:
        lo, hi = _bounds(by_z[0])        # the bottom half, from the side
        t.view((0.9, -1.0, 0.25), around=(lo + hi) / 2, distance=(hi - lo).length * 1.7,
               seconds=2.0)
        yield 2.2
        t.orbit(-50, 4.0)
        yield 4.3
        t.frame(*_span(pieces + [monkey]), direction=(0.7, -1.0, 0.4), seconds=1.5, fill=3.7)
    else:
        t.orbit(-60, 5.0)
        yield 5.5

    name = material_info('CAST', s.cast_material)[0].lower()
    t.sidebar(True)
    if s.printed_cast >= 0:
        need = calc.cast_needs(s, s.printed_cast)
        t.caption("The panel works out one cast: %.0f g of %s. Pick another cast "
                  "material in Materials & Amounts." % (need['g'], name))
        yield 5.5
    s.show_printed_steps = True
    t.caption("How to Pour lists every step: bolt it together, coat it with release, "
              "pour in layers, then unbolt and lift each piece off.")
    yield 7.0
    s.show_printed_steps = False
    t.sidebar(False)
    t.title("Printed Mold", SUB + "  |  Concrete & Plaster")
    yield 2.5


def plaster_mold(t):
    from ..mold.slip import plaster_needs, slip_pieces
    s = t.scene.dots_bench_mold
    monkey = ready_master(t, vents=False)
    s.slip_type = 'TWO_PART'
    panel = "DOTSBENCH_PT_mold_slip"
    t.focus(MOLD, panel)
    t.view((0.55, -1.0, 0.35), around=(0, 0, 0), distance=190)
    t.title("Plaster Mold", SUB + "  |  Slip Casting")
    yield 3.5

    t.caption("For slip casting: a plaster mold soaks the water out of liquid clay, "
              "leaving a hollow clay cast inside.")
    t.orbit(35, 4.0)
    yield 4.5
    t.sidebar(True)
    t.caption("Drop-Out is one piece, for shapes that come straight out. Two Part "
              "splits at the parting, for shapes with ears like this one.")
    yield 5.5
    t.caption("Plaster Wall is how thick the plaster is. The spare is the funnel on "
              "top that holds extra slip; its ledge marks where you trim the cast.",
              step=False)
    yield 5.5
    yield from t.click("Build Plaster Mold", "dots_bench.mold_build_slip")
    pieces = slip_pieces(monkey)
    _hide_helpers(t, set(pieces) | {monkey})
    t.sidebar(False)
    yield 2.0

    parts = {}
    for o in pieces:
        parts.setdefault(o.get(BOX_PART), o)
    t.caption("You print a box to pour the plaster in, not the mold itself: walls, a "
              "base, a parting board for the first half, and the spare.")
    lift = {'RING': Vector((150, 0, 0)), 'BASE': Vector((0, 0, -25))}
    _explode(t, pieces, lift)
    lo, hi = _span(pieces + [monkey], lift)
    t.frame(lo, hi, (0.45, -1.0, 0.45), seconds=2.0, fill=3.4)
    yield 2.2
    names = {'RING': "Walls", 'BASE': "Base", 'BOARD': "Parting board"}
    items = [(_front(parts[k]), v) for k, v in names.items() if k in parts]
    if 'SPARE' in parts:
        items.append((_top(parts['SPARE']), "Spare"))
    t.markers(items)
    yield 6.5
    t.markers([])

    t.caption("The parting board's round natches key the two plaster halves "
              "together, so they line up every time.")
    if 'BOARD' in parts:
        lo, hi = _bounds(parts['BOARD'])
        t.view((0.3, -0.7, 1.0), around=(lo + hi) / 2, distance=(hi - lo).length * 1.6,
               seconds=2.0)
    yield 5.5

    t.sidebar(True)
    if s.slip_plaster >= 0:
        need = plaster_needs(s, s.slip_plaster)
        text = "The panel works out the plaster: %.0f g of plaster in %.0f g of water" % (
            need['a'], need['b'])
        if s.slip_first >= 0:
            first = plaster_needs(s, s.slip_first)
            text += ", %.0f g of it for the first half." % first['a']
        t.caption(text)
    lo, hi = _span(pieces + [monkey], lift)
    t.frame(lo, hi, (0.45, -1.0, 0.45), seconds=2.0, fill=3.4)
    yield 5.5
    s.show_slip_steps = True
    t.caption("How to Make It lists every step, from pouring the plaster to filling "
              "with slip and trimming the cast at the ledge.")
    yield 7.0
    s.show_slip_steps = False
    t.sidebar(False)
    t.title("Plaster Mold", SUB + "  |  Slip Casting")
    yield 2.5


def lost_wax(t):
    from ..mold import calc
    from ..mold.settings import material_info
    from ..mold.wax import investment_needs
    s = t.scene.dots_bench_mold
    monkeys = []
    for i, x in enumerate((-35.0, 0.0, 35.0)):
        m = add_monkey(t, width=25.0)
        m.name = "Monkey %d" % (i + 1)
        m.location.x = x
        monkeys.append(m)
    for m in monkeys:          # each made solid, so the tree joins on cleanly
        for o in t.scene.objects:
            o.select_set(o == m)
        t.window.view_layer.objects.active = m
        s.master = m
        t.op("dots_bench.mold_repair", mode='REBUILD')
    for o in t.scene.objects:
        o.select_set(o in monkeys)
    t.window.view_layer.objects.active = monkeys[1]
    s.master = monkeys[1]
    s.cast_material = 'BRONZE'
    panel = "DOTSBENCH_PT_mold_wax"
    t.focus(MOLD, panel)
    t.view((0.45, -1.0, 0.4), around=(0, 0, 10), distance=230)
    t.title("Lost Wax", SUB + "  |  Sprue Tree")
    yield 3.5

    t.caption("For lost-wax casting: Sprue Tree joins your wax patterns to runners, "
              "a trunk and a pouring cup, ready to invest and cast in metal.")
    yield 5.0
    t.caption("It uses the selected patterns: here, three small monkeys.")
    t.markers([(m.matrix_world.translation + Vector((0, 0, 6)), "Pattern" if i == 1 else "")
               for i, m in enumerate(monkeys)])
    yield 4.0
    t.markers([])
    t.sidebar(True)
    t.caption("Each runner's size comes from the pattern's thickness, between Min and "
              "Max. The angle, trunk, cup, vents and flask gap are set here.")
    yield 5.5
    yield from t.click("Build Sprue Tree", "dots_bench.mold_wax_tree")
    t.sidebar(False)
    trees = [o for o in t.scene.objects if o.get("dots_bench_mold_role") == 'WAX_TREE']
    _hide_helpers(t, set(trees) | set(monkeys))
    yield 1.5
    if trees:
        tree = trees[0]
        lo, hi = _span(trees + monkeys)
        t.frame(lo, hi, (0.6, -1.0, 0.3), seconds=2.0, fill=3.6)
        t.caption("The tree: a pouring cup on top, a trunk down the middle and a "
                  "runner to each pattern. The cup sits on the flask's base.")
        yield 2.2
        tl, th = _bounds(tree)
        c = (tl + th) / 2
        items = [(Vector((c.x, (tl.y + th.y) / 2, th.z)), "Pouring cup")]
        trunk = _hit_from_above(tree, c.x, (tl.y + th.y) / 2)
        if trunk is not None:
            items.append((Vector((trunk.x, trunk.y, (trunk.z + tl.z) / 2 + 10)), "Trunk"))
        run = _hit_from_above(tree, monkeys[0].location.x + 4, monkeys[0].location.y)
        if run is not None:
            items.append((run, "Runner"))
        t.markers(items)
        t.orbit(40, 6.0)
        yield 6.5
        t.markers([])

    t.sidebar(True)
    t.caption("The panel lists each pattern's runner size, and the flask it needs: at "
              "least %.0f mm across and %.0f mm tall." % (s.wax_flask_d, s.wax_flask_h))
    yield 6.0
    inv = investment_needs(s, s.wax_investment)
    metal = calc.cast_needs(s, s.wax_volume)
    t.caption("And the amounts: %.0f g of investment in %.0f g of water, and %.0f g of "
              "%s for one pour." % (inv['a'], inv['b'], metal['g'],
                                    material_info('CAST', s.cast_material)[0].lower()))
    yield 6.0
    s.show_wax_steps = True
    t.caption("How to Make It lists the steps: print the tree in castable resin or wax, "
              "weld on the patterns, weigh, invest, burn out and cast.")
    yield 7.0
    s.show_wax_steps = False
    t.sidebar(False)
    t.title("Lost Wax", SUB + "  |  Sprue Tree")
    yield 2.5


SCRIPTS = {
    "mold-silicone-box": ("Silicone Box", silicone_box, 9),
    "mold-skin-shell": ("Skin & Shell", skin_and_shell, 7),
    "mold-printed": ("Printed Mold", printed_mold, 8),
    "mold-plaster": ("Plaster Mold", plaster_mold, 6),
    "mold-lost-wax": ("Lost Wax", lost_wax, 7),
}
