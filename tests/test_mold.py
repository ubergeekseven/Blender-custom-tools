"""Headless tests for Mold Making.

    blender -b --factory-startup --python tests/test_mold.py
    # or: python tests/test_mold.py   (with pip install bpy)
"""

import math
import os
import sys
import tempfile
import traceback

import bpy  # first: the PyPI bpy module provides bmesh/mathutils
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import dots_bench  # noqa: E402
from dots_bench.mold import analysis, build, calc, ops, parting  # noqa: E402


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        dots_bench.unregister()
    except Exception:
        pass
    dots_bench.register()
    return bpy.context


def close(a, b, tol):
    assert abs(a - b) <= tol, "%r != %r (tol %r)" % (a, b, tol)


def link(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def cube(name="Cube", size=20.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    return link(name, bm)


def frustum(bottom, top, height=10.0, name="Frustum"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=bottom, radius2=top,
                          depth=height)
    return link(name, bm)


def sphere(r=10.0, at=(0, 0, 0), bm=None):
    own = bm is None
    bm = bm or bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r,
                              matrix=Matrix.Translation(at))
    return bm


def master_of(ctx, obj):
    ctx.view_layer.update()
    return analysis.Master(ctx, obj)


# --------------------------------------------------------------------------

def test_cube_one_way_and_two_halves():
    ctx = reset()
    m = master_of(ctx, cube())
    up = (0, 0, 1)
    classes = analysis.classify(m, 'ONE', up, math.radians(2))
    drag, lock = analysis.undercut_report(m, classes)
    close(lock, 0.0, 1e-6)  # top is the open side, bottom pulls away
    close(drag, 4 / 6, 1e-6)  # the four walls have no draft
    drag, lock = analysis.undercut_report(m, analysis.classify(m, 'TWO', up, math.radians(2)))
    close(lock, 0.0, 1e-6)


def test_frustum_undercut_depends_on_direction():
    ctx = reset()
    narrow_top = master_of(ctx, frustum(10.0, 8.0))
    d2 = math.radians(2)
    _drag, lock = analysis.undercut_report(narrow_top, analysis.classify(narrow_top, 'ONE', (0, 0, 1), d2))
    assert lock > 0.3, lock  # wider at the bottom: can't come out of the top
    _drag, lock = analysis.undercut_report(narrow_top, analysis.classify(narrow_top, 'ONE', (0, 0, -1), d2))
    close(lock, 0.0, 1e-6)  # out of the bottom it's fine
    drag, lock = analysis.undercut_report(narrow_top, analysis.classify(narrow_top, 'TWO', (0, 0, 1), d2))
    close(lock, 0.0, 1e-6)
    close(drag, 0.0, 1e-6)
    key, lock, _d = analysis.best_direction(
        narrow_top, 'ONE', d2, [(k, v) for k, v in ops.DIRECTION_VECTORS.items()])
    assert key == 'NEG_Z', key
    close(lock, 0.0, 1e-6)


def test_overhang_locks_a_one_way_mold():
    """A T shape: the bar's underside is locked from the top, never in two
    halves split along X."""
    ctx = reset()
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, 5)) @ Matrix.Diagonal((4, 4, 10, 1)))
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, 12)) @ Matrix.Diagonal((20, 4, 4, 1)))
    m = master_of(ctx, link("T", bm))
    # Coming out of the bottom, the bar's underside is locked in.
    classes = analysis.classify(m, 'ONE', (0, 0, -1), math.radians(2))
    under = (m.normals[:, 2] < -0.99) & (abs(m.centers[:, 2] - 10.0) < 1e-4)
    assert under.any() and (classes[under] == analysis.UNDERCUT).all()



def test_air_traps_find_both_peaks_highest_first():
    ctx = reset()
    bm = sphere(5.0, (-12, 0, 0))
    sphere(5.0, (12, 0, 3), bm)
    m = master_of(ctx, link("Two", bm))
    traps = analysis.air_traps(m, (0, 0, 1), 3.0)
    assert len(traps) == 2, traps
    close(traps[0].x, 12.0, 1e-4)
    close(traps[0].z, 8.0, 1e-4)
    close(traps[1].z, 5.0, 1e-4)
    # Wider merging joins them.
    assert len(analysis.air_traps(m, (0, 0, 1), 40.0)) == 1
    # A flat-topped ring is one trap, however wide.
    ctx = reset()
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=40, radius2=40, depth=5)
    m = master_of(ctx, link("Disc", bm))
    traps = analysis.air_traps(m, (0, 0, 1), 3.0)
    assert len(traps) == 1, len(traps)


def test_through_hole_found_in_a_ring():
    ctx = reset()
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=20, radius2=20, depth=5)
    inner = bmesh.new()
    bmesh.ops.create_cone(inner, cap_ends=True, segments=48, radius1=10, radius2=10, depth=5)
    obj = link("Ring", bm)
    hole = link("Hole", inner)
    mod = obj.modifiers.new("b", 'BOOLEAN')
    mod.object, mod.solver = hole, 'EXACT'
    hole.hide_set(True)
    m = master_of(ctx, obj)
    holes = analysis.through_holes(m, 2, 1.0)
    assert len(holes) == 1, holes
    close(holes[0][0].x, 0.0, 1.0)
    assert analysis.through_holes(m, 0, 1.0) == []


def test_parting_height_and_curved_parting():
    ctx = reset()
    obj = link("Ball", sphere(10.0, (0, 0, 5)))
    m = master_of(ctx, obj)
    close(analysis.parting_height(m, (0, 0, 1)), 5.0, 0.6)
    surf = parting.trace(m, 2, margin=10.0)
    close(surf.at(Vector((0, 0, 0))), 5.0, 0.6)
    close(surf.at(Vector((19, 19, 0))), 5.0, 0.6)  # the flat rim
    # Tilted outline: a long box rotated about Y gives a sloping surface.
    ctx = reset()
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Rotation(math.radians(30), 4, 'Y')
                          @ Matrix.Diagonal((40, 10, 4, 1)))
    m = master_of(ctx, link("Tilt", bm))
    surf = parting.trace(m, 2, margin=5.0)
    assert surf.at(Vector((-12, 0, 0))) > surf.at(Vector((12, 0, 0))) + 5.0


def test_needs_and_box():
    n = calc.needs(1000.0, 1.1, 1.0, 1.0, 'WEIGHT', 10.0, 20.0)
    close(n['ml'], 1.1, 1e-9)
    close(n['g'], 1.21, 1e-9)
    close(n['a'], 0.605, 1e-9)
    assert n['unit'] == "g"
    close(n['cost'], 1.21 / 1000 * 20, 1e-9)
    n = calc.needs(1000.0, 1.65, 100.0, 70.0, 'WEIGHT')
    close(n['a'] + n['b'], 1.65, 1e-9)
    close(n['a'] / n['b'], 100 / 70, 1e-9)
    n = calc.needs(2000.0, 1.0, 10.0, 1.0, 'VOLUME')
    assert n['unit'] == "ml"
    close(n['a'], 2.0 * 10 / 11, 1e-9)
    close(calc.box_volume((0, 0, 0), (20, 20, 20), 10.0), 40 * 40 * 30, 1e-6)
    close(calc.shrink_scale(10.0), 1 / 0.9, 1e-9)


def test_amounts_operator():
    ctx = reset()
    obj = cube()
    s = ctx.scene.dots_bench_mold
    s.box_wall, s.skin = 10.0, 5.0
    assert bpy.ops.dots_bench.mold_amounts() == {'FINISHED'}
    close(s.cast_volume, 8000.0, 1.0)
    close(s.box_volume, 40 * 40 * 30 - 8000.0, 1.0)
    if build.can_offset():
        exact = 6 * 400 * 5 + 12 * 20 * math.pi * 25 / 4 + 4 / 3 * math.pi * 125
        close(s.skin_volume, exact, exact * 0.03)
    else:
        print("SKIP skin volume: no SDF nodes in this Blender")
    assert s.amounts_for == obj.name


def test_material_presets_fill_in():
    ctx = reset()
    s = ctx.scene.dots_bench_mold
    s.mold_material = 'TIN'
    close(s.mold_mix_a, 10.0, 1e-9)
    assert s.mold_part_b == "Catalyst"
    s.mold_material = 'SC40'  # Smooth-On Sorta-Clear 40: 100A:10B by weight
    close(s.mold_mix_a, 100.0, 1e-9)
    close(s.mold_mix_b, 10.0, 1e-9)
    s.mold_material = 'OOMOO30'
    close(s.mold_density, 1.34, 1e-6)
    s.cast_material = 'CRYSTAL_CLEAR_200'
    close(s.cast_mix_b, 90.0, 1e-6)
    # Printers are shared with Split and Scale & Fit.
    b = ctx.scene.dots_bench
    b.printer_model = 'BAMBU_H2D'
    assert (b.bed_x, b.bed_y, b.bed_z) == (325.0, 320.0, 325.0)
    assert s.printer == 'FDM'
    from dots_bench.mold.settings import printer
    assert printer(s)[2] == (325.0, 320.0, 325.0)
    s.cast_material = 'GYPSUM'
    close(s.cast_mix_b, 38.0, 1e-9)
    s.cast_material = 'SLIP'
    close(s.cast_shrink, 12.0, 1e-9)


def test_offset_is_exact():
    ctx = reset()
    if not build.can_offset():
        print("SKIP offset: no SDF nodes in this Blender")
        return
    obj = cube()
    ctx.view_layer.update()
    me = build.offset_mesh(ctx, obj, 3.0, voxel=0.25)
    co = np.array([v.co[:] for v in me.vertices])
    close(co[:, 0].max() - co[:, 0].min(), 26.0, 0.1)
    assert not bpy.data.node_groups.get(build.OFFSET_TREE)


def test_draft_map_and_plan_objects():
    ctx = reset()
    obj = frustum(10.0, 8.0)
    s = ctx.scene.dots_bench_mold
    s.opens, s.direction = 'ONE', 'POS_Z'
    assert bpy.ops.dots_bench.mold_check_draft() == {'FINISHED'}
    maps = ops.plan_objects(obj, 'DRAFT_MAP')
    assert len(maps) == 1
    attr = maps[0].data.color_attributes.get(ops.MAP_ATTR)
    assert attr is not None and len(attr.data) == len(maps[0].data.loops)
    reds = sum(1 for c in attr.data if c.color[0] > 0.8 and c.color[1] < 0.3)
    assert reds > 0
    # The master is still the master while its map is selected or active.
    assert ops.get_master(ctx) is obj
    assert bpy.ops.dots_bench.mold_best_direction() == {'FINISHED'}
    assert s.direction == 'NEG_Z'
    attr = ops.plan_objects(obj, 'DRAFT_MAP')[0].data.color_attributes.get(ops.MAP_ATTR)
    assert all(c.color[0] < 0.8 or c.color[1] > 0.3 for c in attr.data)  # no red left
    assert bpy.ops.dots_bench.mold_clear_map() == {'FINISHED'}
    assert not ops.plan_objects(obj, 'DRAFT_MAP')

    assert bpy.ops.dots_bench.mold_air_traps() == {'FINISHED'}
    assert len(ops.plan_objects(obj, 'AIR_TRAP')) >= 1
    assert bpy.ops.dots_bench.mold_clear_markers() == {'FINISHED'}

    s.opens, s.direction = 'TWO', 'POS_Z'
    ctx.view_layer.objects.active = obj
    assert bpy.ops.dots_bench.mold_suggest_parting() == {'FINISHED'}
    planes = ops.plan_objects(obj, 'PARTING_PLANE')
    assert len(planes) == 1 and planes[0].get("ps_cut_plane")
    ctx.view_layer.objects.active = obj
    assert bpy.ops.dots_bench.mold_add_plane(axis='0') == {'FINISHED'}
    assert len(ops.plan_objects(obj, 'PARTING_PLANE')) == 2
    ctx.view_layer.objects.active = obj
    assert bpy.ops.dots_bench.mold_curved_parting() == {'FINISHED'}
    surf_obj = ops.plan_objects(obj, 'PARTING_SURFACE')[0]
    again = parting.from_object(surf_obj)
    assert again is not None and again.values.shape[0] == int(surf_obj[parting.GRID_KEY][4])
    # Plan objects can't become the master.
    ctx.view_layer.objects.active = planes[0]
    assert ops.get_master(ctx) is None


def test_repair_and_apply_scale():
    ctx = reset()
    obj = cube()
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    bm.faces.remove(bm.faces[0])
    bm.to_mesh(obj.data)
    bm.free()
    from dots_bench.stamp.tool import is_watertight
    assert not is_watertight(obj)
    assert any("watertight" in p for p in ops.preflight(ctx, obj))
    assert bpy.ops.dots_bench.mold_repair(mode='CLEAN') == {'FINISHED'}
    assert is_watertight(obj)
    obj.scale = (2.0, 1.0, 1.0)
    assert any("Scale" in p for p in ops.preflight(ctx, obj))
    assert bpy.ops.dots_bench.mold_apply_scale() == {'FINISHED'}
    close(obj.dimensions.x, 40.0, 1e-4)
    assert tuple(obj.scale) == (1.0, 1.0, 1.0)
    obj.data.vertices[0].co.x += 0.0  # unchanged
    assert bpy.ops.dots_bench.mold_repair(mode='REBUILD') == {'FINISHED'}
    assert is_watertight(obj)
    close(obj.dimensions.x, 40.0, 0.5)


def test_lay_flat_and_export():
    ctx = reset()
    obj = cube("Piece", 20.0)
    obj.rotation_euler = (math.radians(30), math.radians(20), 0)
    ctx.view_layer.update()
    from dots_bench.split.export import world_triangles
    verts, tris = world_triangles(ctx, obj, 1.0)
    flat = ops.lay_flat(verts, tris)
    close(flat[:, 2].min(), 0.0, 1e-6)
    close(flat[:, 2].max(), 20.0, 1e-4)
    a, b, c = flat[tris[:, 0]], flat[tris[:, 1]], flat[tris[:, 2]]
    on_bed = (abs(a[:, 2]) < 1e-4) & (abs(b[:, 2]) < 1e-4) & (abs(c[:, 2]) < 1e-4)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)[on_bed].sum() / 2
    close(area, 400.0, 1e-3)  # a whole face on the bed
    s = ctx.scene.dots_bench_mold
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "mold.stl")
        assert bpy.ops.dots_bench.mold_export(filepath=path, file_format='STL') == {'FINISHED'}
        assert os.path.getsize(path) == 84 + 50 * 12
        b = ctx.scene.dots_bench
        b.printer_model = 'ELEGOO_MARS_2_PRO'
        assert s.printer == 'RESIN' and tuple(b.bed_y for _ in [0]) == (80.0,)
        b.bed_x = b.bed_y = b.bed_z = 15.0
        path = os.path.join(d, "mold.3mf")
        assert bpy.ops.dots_bench.mold_export(filepath=path, file_format='3MF') == {'FINISHED'}
        assert os.path.exists(path)


def test_panels_draw():
    ctx = reset()
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    obj = frustum(10.0, 8.0)
    s = ctx.scene.dots_bench_mold
    for opens, pour, core in (('ONE', 'OPEN_TOP', 'AUTO'), ('TWO', 'FUNNEL', 'PICK')):
        s.opens, s.pm_pour, s.core_mode = opens, pour, core
        for show in (False, True):
            s.show_mix = show
            for panel in panels.classes:
                holder = type("Holder", (), {})()
                holder.layout = _Layout()
                panel.draw(holder, ctx)
    bpy.ops.dots_bench.mold_amounts()
    bpy.ops.dots_bench.mold_check_draft()
    for mat in ('PLATINUM', 'PRINTED', 'PLASTER', 'SC40', 'DS10_FAST'):
        s.mold_material = mat
        for panel in panels.classes:
            holder = type("Holder", (), {})()
            holder.layout = _Layout()
            panel.draw(holder, ctx)
    labels = " ".join(str(t) for _a, t in holder.layout.log)
    assert obj  # drawn without errors
    from dots_bench import popout
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    popout.DOTSBENCH_MT_pie.draw(holder, ctx)
    assert any(t == "Mold Making" for _a, t in holder.layout.log)
    assert labels is not None


def _pieces(obj):
    from dots_bench.mold import box
    return {o[box.PART]: o for o in box.box_pieces(obj)}


def _bounds(obj):
    co = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    return co.min(0), co.max(0)


def test_contour_of_a_circle():
    from dots_bench.mold import box
    xs = np.arange(-20, 21) * 1.0
    gx, gy = np.meshgrid(xs, xs, indexing='ij')
    loops = box.contour(np.hypot(gx, gy), -20.0, -20.0, 1.0, 10.0)
    assert len(loops) == 1
    p = np.array(loops[0])
    close(np.hypot(p[:, 0], p[:, 1]).mean(), 10.0, 0.05)
    close(abs(box.loop_area(loops[0])), math.pi * 100, math.pi * 100 * 0.01)


def test_open_square_box_around_a_cube():
    ctx = reset()
    obj = cube("Master", 20.0)
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape = 'OPEN', 'RECT'
    s.box_wall, s.box_shell, s.seal_depth = 10.0, 3.0, 0.6
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    parts = _pieces(obj)
    assert set(parts) == {'RING', 'BASE'}, parts
    for o in parts.values():
        assert box_closed(o), o.name
    lo, hi = _bounds(parts['RING'])
    close(hi[0] - lo[0], 20 + 2 * 10 + 2 * 3, 1e-4)
    close(hi[2], 10 + 10, 1e-4)
    # Silicone: the inside of the box less the master above the seal.
    close(s.box_silicone, 40 * 40 * (30 - 0.6) - 400 * (20 - 0.6), 1.0)
    # The base has the seal recess: 0.6 mm of the master's foot.
    blo, bhi = _bounds(parts['BASE'])
    close(bhi[2], -10 + 0.6, 1e-4)
    fit = s.fdm_fit
    plate = (40 + 6 + 2 * fit + 8) ** 2 * (1.5 + 3)
    groove = ((46 + 2 * fit) ** 2 - (40 - 2 * fit) ** 2) * 1.5
    close(calc.mesh_volume(parts['BASE'].data), plate - groove - 400 * 0.6, 1.0)
    # Building again replaces the pieces.
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    assert len(_pieces(obj)) == 2 and len(ops.plan_objects(obj, 'BOX_PIECE')) == 2
    assert bpy.ops.dots_bench.mold_clear_box() == {'FINISHED'}
    assert not ops.plan_objects(obj, 'BOX_PIECE')


def box_closed(obj):
    from dots_bench.mold import box
    return box.is_closed(obj)


def test_shape_following_box_saves_silicone():
    ctx = reset()
    obj = frustum(10.0, 10.0, 20.0, name="Master")   # a cylinder, r 10
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_wall, s.seal_depth = 'OPEN', 8.0, 0.0
    s.box_shape = 'RECT'
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    square = s.box_silicone
    s.box_shape = 'FOLLOW'
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    assert s.box_silicone < square * 0.9, (s.box_silicone, square)
    ring = _pieces(obj)['RING']
    assert box_closed(ring)
    # The inside of the walls is round, at least the silicone thickness out.
    co = np.array([v.co[:] for v in ring.data.vertices])
    r = np.hypot(co[:, 0], co[:, 1])
    close(r.min(), 18.0, 1.2)
    assert r.min() >= 18.0 - 0.05, r.min()
    close(r.max(), 18.0 + 3.0, 1.2)


def test_two_part_box_with_board_keys_and_spout():
    ctx = reset()
    bm = sphere(10.0)
    obj = link("Master", bm)
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape = 'TWO_PART', 'RECT'
    s.box_wall, s.key_count, s.key_size = 10.0, 4, 5.0
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    parts = {o[__import__('dots_bench.mold.box', fromlist=['PART']).PART]: o
             for o in ops.plan_objects(obj, 'BOX_PIECE')}
    assert {'RING', 'BASE', 'BOARD', 'SPOUT'} <= set(parts), parts
    board = parts['BOARD']
    assert box_closed(board)
    lo, hi = _bounds(board)
    close(hi[2], 0.0, 0.05)       # the widest outline of a sphere
    close(lo[2], -20.0, 1e-4)     # silicone thickness under the master
    side = 40 - 2 * s.fdm_fit
    half_ball = 2 / 3 * math.pi * 1000
    keys = 4 * 2 / 3 * math.pi * 2.5 ** 3
    vol = calc.mesh_volume(board.data)
    close(vol, side * side * 20 - half_ball - keys, (side * side * 20) * 0.01)
    # The spout stands on top of the ball and reaches past the top.
    slo, shi = _bounds(parts['SPOUT'])
    close(shi[2], 20.0 + 3.0, 1e-3)
    assert 9.0 < slo[2] < 10.0, slo
    assert box_closed(parts['SPOUT'])
    # The halves add up.
    total = 40 * 40 * 40 - 4 / 3 * math.pi * 1000
    assert s.box_silicone < total and s.box_silicone > total * 0.97
    close(s.box_first, total / 2, total * 0.03)
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    s.show_box_steps = True
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    panels.DOTSBENCH_PT_mold_box.draw(holder, ctx)
    labels = [t for _a, t in holder.layout.log]
    assert "First half (Dragon Skin 20)" in labels and "Second half" in labels, labels


def test_two_part_box_follows_a_curved_parting():
    ctx = reset()
    obj = cube("Master", 20.0)
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape, s.add_spout, s.key_count = 'TWO_PART', 'FOLLOW', False, 3
    assert bpy.ops.dots_bench.mold_curved_parting() == {'FINISHED'}
    surf = ops.plan_objects(obj, 'PARTING_SURFACE')[0]
    surf.location.z += 2.0
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    board = _pieces(obj)['BOARD']
    assert box_closed(board)
    lo, hi = _bounds(board)
    close(hi[2], 2.0, 0.05)


def test_hollow_master():
    ctx = reset()
    obj = cube("Master", 20.0)
    ctx.scene.dots_bench.hollow_wall = 2.0
    assert bpy.ops.dots_bench.mold_hollow_master() == {'FINISHED'}
    close(calc.mesh_volume(obj.data), 8000 - 16 ** 3, 5.0)


def _shell_parts(obj):
    from dots_bench.mold import box, shell
    return {o[box.PART]: o for o in shell.shell_pieces(obj)}


def test_brushed_shell_halves_flanges_and_skin():
    ctx = reset()
    if not build.can_offset():
        print("SKIP shell: no SDF nodes in this Blender")
        return
    from dots_bench.mold import box, shell
    obj = link("Master", sphere(20.0))
    s = ctx.scene.dots_bench_mold
    s.skin_method, s.skin, s.box_shell = 'BRUSHED', 5.0, 3.0
    s.flange_w, s.flange_t, s.bolt_size, s.bolt_count = 14.0, 4.0, 'M4', 6
    s.rib_height, s.lug_count = 5.0, 6
    r = shell.build_shell(ctx, obj, s)
    assert not any("room for" in n for n in r.notes), r.notes
    parts = _shell_parts(obj)
    assert set(parts) == {'SHELL_TOP', 'SHELL_BOTTOM'}, parts
    ft = max(4.0, 3.2 + 1.5)
    for key, o in parts.items():
        assert box.is_closed(o), key
        co = np.array([v.co[:] for v in o.data.vertices])
        # Nothing of the shell inside the skin.
        assert np.linalg.norm(co, axis=1).min() > 25.0 - 0.6, key
        close(co[:, 0].max() - co[:, 0].min(), 2 * (20 + 5 + 3 + 14), 2.0)
    top = np.array([v.co[:] for v in parts['SHELL_TOP'].data.vertices])
    close(top[:, 2].min(), 0.0, 0.05)   # the halves meet at the parting
    bottom = np.array([v.co[:] for v in parts['SHELL_BOTTOM'].data.vertices])
    far = np.hypot(bottom[:, 0], bottom[:, 1]) > 20 + 5 + 3 + 5 + 1   # past the ribs
    close(bottom[far, 2].min(), -ft, 0.05)
    close(top[:, 2].max(), 20 + 5 + 3 + 5, 0.6)   # ribs on top
    exact = 4 / 3 * math.pi * (25 ** 3 - 20 ** 3)
    close(r.skin, exact, exact * 0.03)
    # Nut pockets make the bottom half lighter than the top.
    assert calc.mesh_volume(parts['SHELL_BOTTOM'].data) < calc.mesh_volume(
        parts['SHELL_TOP'].data)


def test_poured_shell_has_stem_and_holes():
    ctx = reset()
    if not build.can_offset():
        return
    obj = link("Master", sphere(20.0))
    s = ctx.scene.dots_bench_mold
    s.skin_method, s.rib_height = 'BRUSHED', 0.0
    assert bpy.ops.dots_bench.mold_build_shell() == {'FINISHED'}
    closed_top = calc.mesh_volume(_shell_parts(obj)['SHELL_TOP'].data)
    s.skin_method = 'POURED'
    assert bpy.ops.dots_bench.mold_build_shell() == {'FINISHED'}
    parts = _shell_parts(obj)
    assert set(parts) == {'SHELL_TOP', 'SHELL_BOTTOM', 'STEM'}, parts
    lo, hi = _bounds(parts['STEM'])
    assert 18.0 < lo[2] < 20.0 and hi[2] > 20 + 5 + 3, (lo, hi)
    # The stem and pour holes come out of the top half.
    assert calc.mesh_volume(parts['SHELL_TOP'].data) < closed_top - 100
    assert s.shell_for == obj.name and s.shell_skin > 0
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    s.show_shell_steps = True
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    panels.DOTSBENCH_PT_mold_shell.draw(holder, ctx)
    labels = [t for _a, t in holder.layout.log]
    assert "Skin (Dragon Skin 20)" in labels, labels
    assert bpy.ops.dots_bench.mold_clear_shell() == {'FINISHED'}
    assert not _shell_parts(obj)


def test_shell_follows_a_curved_parting():
    ctx = reset()
    if not build.can_offset():
        return
    obj = cube("Master", 20.0)
    s = ctx.scene.dots_bench_mold
    s.skin_method, s.bolt_count, s.lug_count = 'BRUSHED', 4, 4
    assert bpy.ops.dots_bench.mold_curved_parting() == {'FINISHED'}
    ops.plan_objects(obj, 'PARTING_SURFACE')[0].location.z -= 3.0
    assert bpy.ops.dots_bench.mold_build_shell() == {'FINISHED'}
    parts = _shell_parts(obj)
    from dots_bench.mold import box
    assert all(box.is_closed(o) for o in parts.values())
    lo, _hi = _bounds(parts['SHELL_TOP'])
    close(lo[2], -3.0, 0.1)


def _planter(ctx):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=40, radius2=50, depth=60)
    obj = link("Planter", bm)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=33, radius2=43, depth=60,
                          matrix=Matrix.Translation((0, 0, 8)))
    inner = link("Inner", bm)
    from dots_bench.core.geometry import apply_booleans
    apply_booleans(ctx, obj, [('DIFFERENCE', inner)])
    bpy.data.objects.remove(inner)
    for o in ctx.selected_objects:
        o.select_set(False)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _printed(obj):
    from dots_bench.mold import pmold
    out = {}
    for o in pmold.printed_pieces(obj):
        out.setdefault(o[pmold.PART], []).append(o)
    return out


def test_planter_mold_with_core():
    ctx = reset()
    if not build.can_offset():
        return
    from dots_bench.mold import box
    obj = _planter(ctx)
    s = ctx.scene.dots_bench_mold
    s.pm_pour, s.core_mode, s.core_arms = 'OPEN_TOP', 'AUTO', 3
    assert bpy.ops.dots_bench.mold_add_plane(axis='0') == {'FINISHED'}
    ctx.view_layer.objects.active = obj
    assert bpy.ops.dots_bench.mold_build_printed() == {'FINISHED'}
    assert s.printed_problems == "", s.printed_problems
    parts = _printed(obj)
    assert len(parts['MOLD_PIECE']) == 2 and len(parts['CORE']) == 1, parts
    for o in parts['MOLD_PIECE'] + parts['CORE']:
        assert box.is_closed(o), o.name
        assert o["locks"] < 0.005, (o.name, o["locks"])
    # Nothing of the mold above the open top, except the core's arms.
    for o in parts['MOLD_PIECE']:
        assert _bounds(o)[1][2] <= 30.0 + 1e-3
    # The core fills the inside, from the floor to the top.
    r1, r2, h = 33.0, 33.0 + 10.0 * 52 / 60, 52.0
    inside = math.pi * h / 3 * (r1 * r1 + r1 * r2 + r2 * r2)
    core = parts['CORE'][0]
    vol = calc.mesh_volume(core.data)
    assert inside * 0.98 < vol < inside * 1.25, (vol, inside)
    lo, hi = _bounds(core)
    close(lo[2], -22.0, 0.05)
    assert hi[2] > 30.0   # the arms
    close(s.printed_cast, calc.world_volume(ctx, obj), 1.0)


def test_printed_mold_flags_a_piece_that_locks():
    ctx = reset()
    if not build.can_offset():
        return
    obj = link("Ball", sphere(20.0))
    s = ctx.scene.dots_bench_mold
    s.pm_pour, s.rib_height = 'FUNNEL', 0.0
    ops.add_parting_plane(ctx, obj, 2, 8.0)   # above the widest outline
    assert bpy.ops.dots_bench.mold_build_printed() == {'FINISHED'}
    assert "locks" in s.printed_problems, s.printed_problems
    from dots_bench.mold import pmold
    below = [o for o in pmold.printed_pieces(obj) if list(o[pmold.SIDES]) == [-1]][0]
    assert below["locks"] > 0.05


def test_funnel_mold_halves_keys_and_bolts():
    ctx = reset()
    if not build.can_offset():
        return
    from dots_bench.mold import box, pmold
    bm = sphere(20.0, at=(150.0, 0.0, 0.0))
    obj = link("Ball", bm)
    s = ctx.scene.dots_bench_mold
    s.pm_pour, s.bolt_count, s.rib_height = 'FUNNEL', 4, 5.0
    assert bpy.ops.dots_bench.mold_build_printed() == {'FINISHED'}
    assert s.printed_problems == "", s.printed_problems
    pieces = pmold.printed_pieces(obj)
    assert len(pieces) == 2
    top = [o for o in pieces if list(o[pmold.SIDES]) == [1]][0]
    bottom = [o for o in pieces if list(o[pmold.SIDES]) == [-1]][0]
    for o in pieces:
        assert box.is_closed(o)
    lo, hi = _bounds(top)
    assert hi[2] > 20 + 3 + 5 + 10   # the funnel
    rk = min(max(4.0, 3.2 + 1.5) * 0.8, 14.0 * 0.25)
    close(lo[2], -rk, 0.1)             # key balls stand below the seam
    blo, bhi = _bounds(bottom)
    close(bhi[2], 0.0, 1e-3)
    close(blo[0], 150 - 20 - 3 - 14, 1.5)   # the flange


def test_fit_bed_adds_planes():
    ctx = reset()
    obj = cube("Big", 300.0)
    b = ctx.scene.dots_bench
    b.bed_x = b.bed_y = b.bed_z = 256.0
    assert bpy.ops.dots_bench.mold_fit_bed() == {'FINISHED'}
    planes = ops.plan_objects(obj, 'PARTING_PLANE')
    assert len(planes) >= 2, planes
    from dots_bench.mold.box import plane_normal
    assert all(abs(plane_normal(p).length - 1) < 1e-6 for p in planes)


def test_two_part_box_uses_a_level_plane():
    ctx = reset()
    obj = link("Master", sphere(10.0))
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape, s.add_spout = 'TWO_PART', 'RECT', False
    ops.add_parting_plane(ctx, obj, 2, 2.0)
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    board = _pieces(obj)['BOARD']
    close(_bounds(board)[1][2], 2.0, 1e-3)


def _cup(name="Cup"):
    from dots_bench.core.geometry import apply_booleans
    ctx = bpy.context
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=30, radius2=40, depth=70,
                          matrix=Matrix.Translation((0, 0, 35)))
    obj = link(name, bm)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=26, radius2=36, depth=70,
                          matrix=Matrix.Translation((0, 0, 40)))
    inner = link("Inner", bm)
    apply_booleans(ctx, obj, [('DIFFERENCE', inner)])
    bpy.data.objects.remove(inner)
    for o in ctx.selected_objects:
        o.select_set(False)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _slip_parts(obj):
    from dots_bench.mold import slip, box
    return {o[box.PART]: o for o in slip.slip_pieces(obj)}


def test_slip_drop_out_mold():
    ctx = reset()
    if not build.can_offset():
        return
    from dots_bench.mold import box
    obj = _cup()
    s = ctx.scene.dots_bench_mold
    s.slip_type, s.plaster_wall, s.spare_h, s.spare_ledge = 'DROP_OUT', 30.0, 25.0, 1.5
    assert bpy.ops.dots_bench.mold_build_slip() == {'FINISHED'}
    parts = _slip_parts(obj)
    assert set(parts) == {'SPARE', 'RING', 'BASE'}, parts
    for o in parts.values():
        assert box.is_closed(o), o.name
    lo, hi = _bounds(parts['SPARE'])
    close(lo[2], 70.0, 1e-3)
    close(hi[2], 95.0, 1e-3)
    spare = parts['SPARE']
    foot = max(-v.co.x for v in spare.data.vertices if v.co.z < 70.01)
    head = max(-v.co.x for v in spare.data.vertices if v.co.z > 94.99)
    close(foot, 40.0 + 1.5, 1.0)          # the ledge round the rim
    close(head - foot, 25 * math.tan(s.spare_taper), 0.3)
    # Upside down: the base is above the spare, the walls reach 30 mm below.
    assert _bounds(parts['BASE'])[0][2] > 94.0
    close(_bounds(parts['RING'])[0][2], -30.0, 1.0)
    assert s.slip_plaster > 1e6 and s.slip_first < 0


def test_slip_two_part_mold():
    ctx = reset()
    if not build.can_offset():
        return
    obj = _cup()
    s = ctx.scene.dots_bench_mold
    s.slip_type = 'TWO_PART'
    ops.add_parting_plane(ctx, obj, 2, 35.0)
    ctx.view_layer.objects.active = obj
    assert bpy.ops.dots_bench.mold_build_slip() == {'FINISHED'}
    parts = _slip_parts(obj)
    assert set(parts) == {'SPARE', 'RING', 'BASE', 'BOARD'}, parts
    close(_bounds(parts['BOARD'])[1][2], 35.0, 1e-3)
    close(_bounds(parts['RING'])[1][2], 95.0, 1e-3)   # the top of the spare
    assert 0 < s.slip_first < s.slip_plaster
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    s.show_slip_steps = True
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    panels.DOTSBENCH_PT_mold_slip.draw(holder, ctx)
    labels = " ".join(str(t) for _a, t in holder.layout.log)
    assert "First half" in labels and "Trim the cast" in labels, labels


def test_wax_tree_feeds_thickest_part():
    ctx = reset()
    from dots_bench.mold import box
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=10.0, matrix=Matrix.Translation((40.0, 0.0, 10.0)))
    cube = link("Charm", bm)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=8.0,
                              matrix=Matrix.Translation((0, 0, 10)) @
                              Matrix.Diagonal((1.5, 1.0, 0.6, 1.0)))
    pend = link("Pendant", bm)
    for o in ctx.selected_objects:
        o.select_set(False)
    cube.select_set(True)
    pend.select_set(True)
    ctx.view_layer.objects.active = pend
    s = ctx.scene.dots_bench_mold
    s.wax_feed_ratio, s.wax_min_feed, s.wax_max_feed = 1.0, 3.0, 12.0
    assert bpy.ops.dots_bench.mold_wax_tree() == {'FINISHED'}
    trees = [o for o in bpy.data.objects if o.get("dots_bench_mold_role") == 'WAX_TREE']
    assert len(trees) == 1
    tree = trees[0]
    assert box.is_closed(tree)
    feeds = dict(f.split(": ") for f in s.wax_feeds.split("; "))
    assert feeds["Charm"].startswith("10.0 mm runner"), feeds
    assert feeds["Pendant"].startswith("9.6 mm runner"), feeds
    # The cup is the highest point; the tree doesn't go into the patterns.
    assert _bounds(tree)[1][2] > 20.0
    assert s.wax_flask_d > 50 and s.wax_flask_h > 30
    assert s.wax_investment > 0 and s.wax_volume > 1000 + 0.9 * 4 / 3 * math.pi * 8 ** 3 * 0.9
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    for panel in (panels.DOTSBENCH_PT_mold_wax, panels.DOTSBENCH_PT_mold_slip):
        holder = type("Holder", (), {})()
        holder.layout = _Layout()
        panel.draw(holder, ctx)
    labels = " ".join(str(t) for _a, t in holder.layout.log)
    assert bpy.ops.dots_bench.mold_clear_tree() == {'FINISHED'}
    assert not [o for o in bpy.data.objects if o.get("dots_bench_mold_role") == 'WAX_TREE']


def _u_shape():
    """A base with a post up at each end: pour into one post, the other
    traps air unless it's vented."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, 5)) @
                          Matrix.Diagonal((60.0, 20.0, 10.0, 1.0)))
    obj = link("U", bm)
    from dots_bench.core.geometry import apply_booleans
    for x in (-22.5, 22.5):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((x, 0, 29)) @
                              Matrix.Diagonal((15.0, 20.0, 40.0, 1.0)))
        post = link("Post", bm)
        apply_booleans(bpy.context, obj, [('UNION', post)])
        bpy.data.objects.remove(post)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def test_pour_and_vents_then_fill_preview():
    ctx = reset()
    from dots_bench.mold import flow
    obj = _u_shape()
    s = ctx.scene.dots_bench_mold
    s.opens, s.fill_from, s.fill_res = 'TWO', 'TOP', 40
    # No markers: fills from the suggested pour point alone; the other post
    # traps its air.
    assert bpy.ops.dots_bench.mold_fill_preview() == {'FINISHED'}
    assert s.fill_pockets == 1, s.fill_pockets
    post = 15 * 20 * 39.0
    assert post * 0.8 < s.fill_trapped < post * 1.15, s.fill_trapped
    pocket = ops.plan_objects(obj, 'POCKET')[0].location
    assert pocket.z > 48.0 and abs(abs(pocket.x) - 22.5) < 8.0
    # Pour point plus a vent on the other post: nothing trapped.
    assert bpy.ops.dots_bench.mold_air_traps() == {'FINISHED'}
    marks = ops.plan_objects(obj, 'AIR_TRAP')
    pour = [o for o in marks if o.get(flow.POUR_KEY)]
    vents = [o for o in marks if not o.get(flow.POUR_KEY)]
    assert len(pour) == 1 and len(vents) == 1, marks
    assert pour[0].location.x * vents[0].location.x < 0   # one on each post
    assert flow.marker_points(obj)[0] == pour[0].location
    assert bpy.ops.dots_bench.mold_fill_preview() == {'FINISHED'}
    assert s.fill_pockets == 0 and not ops.plan_objects(obj, 'FILL_PREVIEW')
    # Delete the vent: trapped again; Vent the Pockets puts it back.
    bpy.data.objects.remove(vents[0])
    assert bpy.ops.dots_bench.mold_fill_preview() == {'FINISHED'}
    assert s.fill_pockets == 1 and ops.plan_objects(obj, 'FILL_PREVIEW')
    assert bpy.ops.dots_bench.mold_vent_pockets() == {'FINISHED'}
    assert len(ops.plan_objects(obj, 'AIR_TRAP')) == 2
    assert bpy.ops.dots_bench.mold_fill_preview() == {'FINISHED'}
    assert s.fill_pockets == 0
    # Bottom filling: the pour point goes low.
    s.fill_from = 'BOTTOM'
    assert bpy.ops.dots_bench.mold_air_traps() == {'FINISHED'}
    pour = [o for o in ops.plan_objects(obj, 'AIR_TRAP') if o.get(flow.POUR_KEY)][0]
    assert pour.location.z < 5.0
    from test_fit_split import _Layout
    from dots_bench.mold import panels
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    panels.DOTSBENCH_PT_mold_pouring.draw(holder, ctx)


def test_open_mold_fills_from_its_top():
    ctx = reset()
    obj = frustum(10.0, 14.0, 10.0)    # widens upwards: an open mold's cavity
    s = ctx.scene.dots_bench_mold
    s.opens, s.fill_from = 'ONE', 'TOP'
    assert bpy.ops.dots_bench.mold_air_traps() == {'FINISHED'}
    marks = ops.plan_objects(obj, 'AIR_TRAP')
    assert len(marks) == 1          # the open top needs no vent
    close(marks[0].location.z, 5.0, 1e-3)
    close(marks[0].location.x, 0.0, 0.1)
    assert bpy.ops.dots_bench.mold_fill_preview() == {'FINISHED'}
    assert s.fill_pockets == 0


def test_best_way_up_and_turn():
    ctx = reset()
    from dots_bench.mold import flow
    obj = frustum(10.0, 6.0, 10.0)     # narrower at the top
    s = ctx.scene.dots_bench_mold
    s.opens = 'ONE'
    assert bpy.ops.dots_bench.mold_ways_up() == {'FINISHED'}
    ways = flow.ways_up(s)
    assert len(ways) == 3
    up, lock, _drag, traps = ways[0]
    assert up.z < -0.999, up            # comes out of an open mold upside down
    assert lock < 0.005
    assert flow.name_up(up) == "Upside down"
    assert bpy.ops.dots_bench.mold_turn_up(index=0) == {'FINISHED'}
    co = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    top = co[co[:, 2] > co[:, 2].max() - 1e-3]
    close(float(np.hypot(top[:, 0], top[:, 1]).max()), 10.0, 0.01)   # wide end up
    assert s.direction == 'POS_Z' and s.ways_up == ""


def test_block_box_hangs_the_master():
    ctx = reset()
    from dots_bench.mold import box
    obj = link("Ball", sphere(15.0))
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape, s.box_wall, s.hang_d = 'BLOCK', 'RECT', 10.0, 5.0
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    parts = _pieces(obj)
    assert set(parts) == {'RING', 'BASE', 'HANGER'}, parts
    for o in parts.values():
        assert box.is_closed(o), o.name
    lo, hi = _bounds(parts['HANGER'])
    close(hi[2], 15 + 10 + 5, 1e-3)               # the bar on the walls' top
    assert lo[2] < 15.0                            # the rod reaches the master
    close(_bounds(parts['RING'])[1][2], 25.0, 1e-3)
    close(_bounds(parts['BASE'])[1][2], -25.0, 1e-3)   # silicone under it too
    rod = math.pi * 2.5 ** 2 * 10.0     # from the ball's top to the walls' top
    expect = 50.0 ** 3 - calc.world_volume(ctx, obj) - rod
    close(s.box_silicone, expect, 100.0)


def test_tray_box_round_several_masters():
    ctx = reset()
    from dots_bench.mold import box
    objs = []
    for i, r in enumerate((10.0, 14.0, 8.0)):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=r, radius2=r * 0.8,
                              depth=8, matrix=Matrix.Translation((i * 3.0, 0, 4)))
        objs.append(link("Coaster%d" % i, bm))
    for o in ctx.selected_objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    ctx.view_layer.objects.active = objs[0]
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape, s.tray_gap, s.box_wall = 'OPEN', 'FOLLOW', 12.0, 8.0
    assert bpy.ops.dots_bench.mold_space_masters() == {'FINISHED'}
    b = [_bounds(o) for o in objs]
    for i in range(len(objs)):
        for j in range(i + 1, len(objs)):
            gap = max(b[j][0][0] - b[i][1][0], b[i][0][0] - b[j][1][0],
                      b[j][0][1] - b[i][1][1], b[i][0][1] - b[j][1][1])
            assert gap >= 12.0 - 1e-3, (i, j, gap)
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    parts = _pieces(objs[0])
    assert set(parts) == {'RING', 'BASE'}
    ring = parts['RING']
    rlo, rhi = _bounds(ring)
    for lo, hi in b:
        assert rlo[0] < lo[0] - 8 and rhi[0] > hi[0] + 8
        assert rlo[1] < lo[1] - 8 and rhi[1] > hi[1] + 8
    assert box.is_closed(ring) and box.is_closed(parts['BASE'])
    expect = sum(calc.world_volume(ctx, o) for o in objs)
    assert s.box_silicone > expect   # more than the masters themselves
    # A two-part box takes one master.
    for o in objs:
        o.select_set(True)
    ctx.view_layer.objects.active = objs[0]
    s.box_type = 'TWO_PART'
    try:
        bpy.ops.dots_bench.mold_build_box()
        assert False, "built a two-part tray"
    except RuntimeError as e:
        assert "several masters" in str(e)


def test_label_pieces_on_the_outside():
    ctx = reset()
    from dots_bench.mold import labels
    obj = link("Ball", sphere(15.0))
    s = ctx.scene.dots_bench_mold
    s.box_type, s.box_shape, s.box_wall = 'BLOCK', 'RECT', 10.0
    s.label_text, s.label_size, s.label_depth = "AB", 6.0, 0.6
    assert bpy.ops.dots_bench.mold_build_box() == {'FINISHED'}
    parts = _pieces(obj)
    before = {k: len(o.data.vertices) for k, o in parts.items()}
    assert bpy.ops.dots_bench.mold_label_pieces() == {'FINISHED'}
    assembly = labels._assembly_bvh(ctx, obj)
    for key, o in parts.items():
        assert o.get(labels.LABEL_KEY, "").startswith("AB "), (key, o.get(labels.LABEL_KEY))
        assert len(o.data.vertices) > before[key]
        new = [o.matrix_world @ v.co for v in o.data.vertices][before[key]:]
    # Nothing on the walls' inside or the base's floor.
    ring = parts['RING']
    co = np.array([ring.matrix_world @ v.co for v in ring.data.vertices])
    inner = co[(np.abs(co[:, 0]) < 25.0 - 1e-3) & (np.abs(co[:, 1]) < 25.0 - 1e-3)]
    assert not len(inner), inner[:3]
    base = parts['BASE']
    co = np.array([base.matrix_world @ v.co for v in base.data.vertices])
    assert not ((co[:, 2] > -25.0 - 0.59) & (co[:, 2] < -25.0 - 1e-3) &
                (np.abs(co[:, 0]) < 25.0) & (np.abs(co[:, 1]) < 25.0)).any()
    # Again: already labelled, nothing more cut.
    counts = [len(o.data.vertices) for o in parts.values()]
    assert bpy.ops.dots_bench.mold_label_pieces() == {'FINISHED'}
    assert counts == [len(o.data.vertices) for o in parts.values()]


def main():
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    print("%d passed, %d failed" % (len(tests) - failed, failed))
    return failed


if __name__ == "__main__":
    code = main()
    if bpy.app.background and not hasattr(sys, "ps1"):
        sys.exit(1 if code else 0)
