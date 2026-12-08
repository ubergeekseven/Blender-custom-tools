"""Headless tests for Stamp & Cut.

    blender -b --factory-startup --python tests/test_stamp.py
    # or: python tests/test_stamp.py   (with pip install bpy)
"""

import math
import os
import sys
import traceback

import bpy  # first: the PyPI bpy module provides bmesh/mathutils
import bmesh  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dots_bench  # noqa: E402
from dots_bench.stamp import tool as stamp  # noqa: E402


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
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def slab(name="Slab", x=100.0, y=100.0, z=5.0):
    """Box from z=0 to z=``z``."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.transform(Matrix.Diagonal((x, y, z, 1.0)))
    bm.transform(Matrix.Translation((0, 0, z / 2)))
    return link(name, bm)


def vase(outer=40.0, inner=36.0, height=100.0, segments=64):
    """Closed hollow tube centred on the origin, axis Z."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=outer,
                          radius2=outer, depth=height)
    inner_bm = bmesh.new()
    bmesh.ops.create_cone(inner_bm, cap_ends=True, segments=segments, radius1=inner,
                          radius2=inner, depth=height - 8.0)
    bmesh.ops.reverse_faces(inner_bm, faces=inner_bm.faces[:])
    tmp = bpy.data.meshes.new("tmp")
    inner_bm.to_mesh(tmp)
    inner_bm.free()
    bm.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    return link("Vase", bm)


def eval_volume(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    bm = bmesh.new()
    bm.from_object(obj.evaluated_get(dg), dg)
    vol = bm.calc_volume(signed=True)
    bm.free()
    return vol


def non_manifold_edges(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return n


def mesh_dims(me):
    co = [v.co for v in me.vertices]
    return [max(c[i] for c in co) - min(c[i] for c in co) for i in range(3)], \
        min(c.z for c in co), max(c.z for c in co)


# --------------------------------------------------------------------------

def test_built_in_shapes_are_true_size():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    s.depth, s.standoff = 10.0, 1.0
    s.shape, s.size = 'ROUND', 10.0
    d, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    assert 10.0 <= d[0] <= 10.0 / math.cos(math.pi / 48) + 1e-6, d
    assert 10.0 * math.cos(math.pi / 48) <= d[1] and d[1] >= 9.999, d
    close(zlo, -10.0, 1e-5)
    close(zhi, 1.0, 1e-5)
    s.shape, s.size, s.length = 'BOX', 10.0, 20.0
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[0], 10.0, 1e-5)
    close(d[1], 20.0, 1e-5)
    s.shape, s.size = 'HEX', 10.0
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[1], 10.0, 1e-5)  # across flats
    close(d[0], 20.0 / math.sqrt(3.0), 1e-5)  # across corners
    s.shape, s.size, s.length = 'SLOT', 6.0, 20.0
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    assert 20.0 <= d[0] < 20.1 and 6.0 <= d[1] < 6.1, d
    # Add stands out of the surface instead.
    s.operation = 'ADD'
    _, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    close(zlo, -1.0, 1e-5)
    close(zhi, 10.0, 1e-5)


def test_same_settings_share_a_mesh():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    a = stamp.shape_mesh(ctx, s)
    b = stamp.shape_mesh(ctx, s)
    assert a is b
    s.size = 12.0
    assert stamp.shape_mesh(ctx, s) is not a


def test_custom_shape_keeps_its_real_size():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.transform(Matrix.Diagonal((4.0, 6.0, 8.0, 1.0)))
    shape = link("Leaf", bm)
    shape.scale = (2.0, 2.0, 2.0)
    ctx.view_layer.update()
    s.shape, s.custom_shape, s.standoff = 'CUSTOM', shape, 1.0
    d, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[0], 8.0, 1e-5)
    close(d[1], 12.0, 1e-5)
    close(zhi, 1.0, 1e-5)
    close(zlo, -15.0, 1e-5)
    s.custom_scale = 50.0
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[0], 4.0, 1e-5)


def _box(name, x, y, z):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.transform(Matrix.Diagonal((x, y, z, 1.0)))
    return link(name, bm)


def test_custom_shape_side_into_surface():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    shape = _box("Key", 4.0, 6.0, 8.0)
    s.shape, s.custom_shape, s.standoff, s.operation = 'CUSTOM', shape, 1.0, 'CUT'
    d, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[2], 8.0, 1e-5)
    s.custom_lead = 'FRONT'
    d, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[2], 6.0, 1e-5)
    close(zhi, 1.0, 1e-5)
    s.custom_lead = 'RIGHT'
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[2], 4.0, 1e-5)
    # A cone with its tip up: Top in puts the tip deepest.
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=3.0, radius2=0.0, depth=5.0)
    cone = link("Cone", bm)
    s.custom_shape, s.custom_lead = cone, 'BOTTOM'
    me = stamp.shape_mesh(ctx, s)
    lo = min(v.co.z for v in me.vertices)
    assert sum(1 for v in me.vertices if abs(v.co.z - lo) < 1e-5) > 1
    s.custom_lead = 'TOP'
    me = stamp.shape_mesh(ctx, s)
    lo = min(v.co.z for v in me.vertices)
    assert sum(1 for v in me.vertices if abs(v.co.z - lo) < 1e-5) == 1
    # Stepping with F goes round the sides.
    s.custom_lead = 'RIGHT'
    stamp.next_lead(s)
    assert s.custom_lead == 'BOTTOM'


def test_custom_shape_uses_its_rotation():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    shape = _box("Key", 4.0, 6.0, 8.0)
    shape.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    ctx.view_layer.update()
    s.shape, s.custom_shape = 'CUSTOM', shape
    d, _, _ = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[2], 6.0, 1e-4)  # it lies on its side in the scene
    close(sorted(d[:2])[1], 8.0, 1e-4)


def test_pick_face_of_brush():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    shape = _box("Key", 4.0, 6.0, 8.0)
    shape.location = (50.0, 0.0, 0.0)
    shape.rotation_euler = (0.0, 0.0, math.radians(90.0))
    ctx.view_layer.update()
    s.shape, s.custom_shape = 'CUSTOM', shape
    assert not stamp.pick_face(ctx, Vector((0, 50, 0)), Vector((1, 0, 0)))
    # Hit the face that looks towards world -X: turned 90° that is local +Y.
    assert stamp.pick_face(ctx, Vector((0, 0, 0)), Vector((1, 0, 0)))
    assert s.custom_lead == 'FACE'
    close(Vector(s.custom_face_normal).dot(Vector((0, 1, 0))), 1.0, 1e-5)
    d, zlo, zhi = mesh_dims(stamp.shape_mesh(ctx, s))
    close(d[2], 6.0, 1e-4)
    close(zhi, s.standoff, 1e-4)
    stamp.next_lead(s)  # the picked face is in the F cycle now
    assert s.custom_lead == 'BOTTOM'
    stamp.next_lead(s, -1)
    assert s.custom_lead == 'FACE'


def test_brush_shape_is_not_the_model():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    model = slab()
    shape = _box("Key", 4.0, 6.0, 8.0)  # now active
    s.shape, s.custom_shape = 'CUSTOM', shape
    assert stamp.get_target(ctx) is None
    assert stamp.is_brush(ctx, shape)
    assert not stamp._target_ok(s, shape)
    assert not stamp._brush_ok(s, shape) or s.target is None
    s.target = model
    assert stamp.get_target(ctx) is model
    assert not stamp._brush_ok(s, model)
    s.shape = 'ROUND'
    s.target = None
    assert stamp.get_target(ctx) is shape  # not a brush when not Custom


def test_stamp_matrix_faces_the_normal():
    m = stamp.stamp_matrix(Vector((1, 2, 3)), Vector((1, 0, 0)))
    r = m.to_3x3()
    close((r @ Vector((0, 0, 1))).dot(Vector((1, 0, 0))), 1.0, 1e-6)
    close((r @ Vector((0, 1, 0))).dot(Vector((0, 0, 1))), 1.0, 1e-6)  # up stays up
    close((m.translation - Vector((1, 2, 3))).length, 0.0, 1e-9)
    m = stamp.stamp_matrix(Vector(), Vector((1, 0, 0)), math.radians(90))
    close((m.to_3x3() @ Vector((1, 0, 0))).dot(Vector((0, 0, 1))), 1.0, 1e-6)
    # Normal along up: still a valid frame.
    m = stamp.stamp_matrix(Vector(), Vector((0, 0, 1)))
    close(abs(m.to_3x3().determinant()), 1.0, 1e-6)


def _hole_through_slab(solver):
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    s.solver = solver
    s.shape, s.size, s.depth = 'ROUND', 10.0, 10.0
    full = eval_volume(obj)
    ob = stamp.add_stamp(ctx, obj, stamp.stamp_matrix(Vector((0, 0, 5)), Vector((0, 0, 1))))
    assert ob.parent is obj
    ctx.view_layer.update()
    close((ob.matrix_world.translation - Vector((0, 0, 5))).length, 0.0, 1e-5)
    mod = obj.modifiers[stamp.MOD_NAMES['CUT']]
    assert mod.solver == (solver if solver != 'AUTO' else 'MANIFOLD'), mod.solver
    hole = full - eval_volume(obj)
    # Circumscribed 48-gon: a touch more than the true circle.
    assert math.pi * 25 * 5 * 0.999 <= hole <= math.pi * 25 * 5 * 1.01, hole


def test_hole_through_slab_manifold():
    _hole_through_slab('AUTO')


def test_hole_through_slab_exact():
    _hole_through_slab('EXACT')


def test_add_boss():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    s.operation, s.shape, s.size, s.depth = 'ADD', 'ROUND', 10.0, 10.0
    full = eval_volume(obj)
    stamp.add_stamp(ctx, obj, stamp.stamp_matrix(Vector((20, 0, 5)), Vector((0, 0, 1))))
    added = eval_volume(obj) - full
    assert math.pi * 25 * 10 * 0.999 <= added <= math.pi * 25 * 10 * 1.01, added


def test_stamp_follows_a_scaled_moved_model():
    ctx = reset()
    obj = slab()
    obj.scale = (2.0, 1.0, 0.5)
    obj.location = (10, 0, 0)
    ctx.view_layer.update()
    want = stamp.stamp_matrix(Vector((15, 3, 2.5)), Vector((0, 0.6, 0.8)))
    ob = stamp.add_stamp(ctx, obj, want)
    ctx.view_layer.update()
    for a, b in zip(ob.matrix_world, want):
        for x, y in zip(a, b):
            close(x, y, 1e-4)
    obj.location.x += 5
    ctx.view_layer.update()
    close(ob.matrix_world.translation.x, 20.0, 1e-4)


def test_session_hover_place_undo():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    sess = stamp.StampSession(ctx, obj)
    ghost = sess.ghost
    assert not sess.hover((300, 0, 50), (0, 0, -1)), "missed the slab"
    assert ghost.hide_viewport
    assert sess.hover((20, 0, 50), (0, 0, -1))
    assert not ghost.hide_viewport
    cuts = stamp.stamp_collection(obj, 'CUT', create=False)
    assert ghost.name in cuts.objects, "live preview: ghost cuts too"
    sess.hover((20, 0, 50), (0, 0, -1), preview=False)
    assert ghost.name not in cuts.objects, "while moving: drawn, not cut"
    sess.hover((20, 0, 50), (0, 0, -1))
    ob = sess.place()
    ctx.view_layer.update()
    close((ob.matrix_world.translation - Vector((20, 0, 5))).length, 0.0, 1e-4)
    # Looking from below lands on the bottom face, pointing down.
    sess.hover((0, 20, -50), (0, 0, 1))
    ob2 = sess.place()
    ctx.view_layer.update()
    close((ob2.matrix_world.to_3x3() @ Vector((0, 0, 1))).z, -1.0, 1e-6)
    sess.adjust('SIZE', 2)
    close(s.size, 10.0 * 1.05 ** 2, 1e-4)
    sess.adjust('TURN', 1)
    close(math.degrees(s.spin), 15.0, 1e-3)
    sess.adjust('DEPTH', -2)
    close(s.depth, 9.0, 1e-5)
    assert sess.undo_last()
    assert len(stamp.stamps_of(obj)) == 1
    s.operation = 'ADD'
    sess.sync()
    adds = stamp.stamp_collection(obj, 'ADD', create=False)
    assert ghost.name in adds.objects and ghost.name not in cuts.objects
    s.live = False
    sess.sync()
    assert ghost.name not in adds.objects
    assert sess.finish() == 1
    assert GHOST_GONE()
    assert not obj.modifiers[stamp.MOD_NAMES['CUT']].show_viewport


def GHOST_GONE():
    return not any(o.get(stamp.GHOST_KEY) for o in bpy.data.objects)


def test_view_facing():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    s.align = 'VIEW'
    sess = stamp.StampSession(ctx, obj)
    d = Vector((0.3, 0, -1)).normalized()
    assert sess.hover(Vector((0, 0, 5)) - d * 60, d)
    z = sess.matrix().to_3x3() @ Vector((0, 0, 1))
    close(z.dot(-d), 1.0, 1e-6)
    sess.finish()


def test_fill_scatter_on_selected_faces():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    for p in obj.data.polygons:
        p.select = p.normal.z > 0.9
    s.fill_pattern, s.spacing, s.size = 'SCATTER', 15.0, 5.0
    assert bpy.ops.dots_bench.stamp_fill() == {'FINISHED'}
    stamps = stamp.stamps_of(obj)
    assert 25 <= len(stamps) <= 60, len(stamps)
    pts = [o.matrix_world.translation for o in stamps]
    for p in pts:
        close(p.z, 5.0, 1e-4)
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            assert (pts[i] - pts[j]).length >= 15.0 - 1e-4
    # Same seed, same spread.
    first = sorted(tuple(round(c, 4) for c in p) for p in pts)
    bpy.ops.dots_bench.stamp_clear('EXEC_DEFAULT')
    assert not stamp.stamps_of(obj) and not obj.modifiers
    bpy.ops.dots_bench.stamp_fill()
    again = sorted(tuple(round(c, 4) for c in o.matrix_world.translation)
                   for o in stamp.stamps_of(obj))
    assert first == again


def test_fill_rings_round_a_vase_and_apply():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = vase()
    s.fill_pattern, s.spacing, s.row_spacing = 'RINGS', 20.0, 20.0
    s.shape, s.size, s.depth = 'HEX', 8.0, 10.0
    assert bpy.ops.dots_bench.stamp_fill() == {'FINISHED'}
    stamps = stamp.stamps_of(obj)
    per_ring = round(2 * math.pi * 40 / 20)  # 13
    assert len(stamps) == 5 * per_ring, len(stamps)
    rows = {}
    for o in stamps:
        p = o.matrix_world.translation
        r = math.hypot(p.x, p.y)
        assert 40 * math.cos(math.pi / 64) - 1e-3 <= r <= 40 + 1e-3, r
        z = o.matrix_world.to_3x3() @ Vector((0, 0, 1))
        assert z.dot(Vector((p.x, p.y, 0)).normalized()) > 0.99, "faces outwards"
        rows.setdefault(round(p.z, 3), []).append(math.atan2(p.y, p.x))
    assert sorted(rows) == [-40.0, -20.0, 0.0, 20.0, 40.0], sorted(rows)
    a0 = min(rows[-40.0], key=abs)
    a1 = min(rows[-20.0], key=abs)
    close(abs(a1 - a0), math.pi / per_ring, 0.02)  # staggered half a step

    obj.modifiers[stamp.MOD_NAMES['CUT']].show_viewport = False
    full = eval_volume(obj)
    obj.modifiers[stamp.MOD_NAMES['CUT']].show_viewport = True
    assert bpy.ops.dots_bench.stamp_apply() == {'FINISHED'}
    assert not obj.modifiers
    assert stamp.stamp_collection(obj, 'CUT', create=False) is None
    assert not any(o.visible_get() for o in stamps)
    after = eval_volume(obj)
    # 65 hexagonal holes through a 4 mm wall.
    hex_area = 8.0 * 8.0 * math.sqrt(3.0) / 2.0
    removed = full - after
    assert 65 * hex_area * 3.5 < removed < 65 * hex_area * 4.6, removed
    assert non_manifold_edges(obj) == 0
    # New stamps start a fresh collection, the applied ones stay put.
    stamp.add_stamp(ctx, obj, stamp.stamp_matrix(Vector((40, 0, 30)), Vector((1, 0, 0))))
    assert len(stamp.stamps_of(obj)) == 1


def test_fill_rings_only_in_selected_band():
    ctx = reset()
    s = ctx.scene.dots_bench_stamp
    obj = vase(segments=96)
    me = obj.data
    for p in me.polygons:
        p.select = False
    # Select a band of the outer wall: the side faces of the outer cylinder
    # span the whole height, so select by face centre and then check hits.
    for p in me.polygons:
        p.select = abs(p.normal.z) < 0.1 and p.center.length > 38 and p.center.x > 0
    s.fill_pattern, s.spacing, s.row_spacing = 'RINGS', 20.0, 20.0
    assert bpy.ops.dots_bench.stamp_fill() == {'FINISHED'}
    for o in stamp.stamps_of(obj):
        assert o.matrix_world.translation.x > -1e-3


def test_auto_solver_needs_watertight():
    ctx = reset()
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=10.0)
    sheet = link("Sheet", bm)
    assert not stamp.is_watertight(sheet)
    assert stamp.pick_solver(sheet, 'AUTO') == 'EXACT'
    box = slab()
    assert stamp.is_watertight(box)
    assert stamp.pick_solver(box, 'AUTO') == 'MANIFOLD'
    assert stamp.pick_solver(box, 'EXACT') == 'EXACT'
    # The panel asks while drawing, when Blender forbids writing to data.
    assert "ps_watertight" not in box.data and "ps_watertight" not in sheet.data


def test_operators_and_panels():
    ctx = reset()
    for name in ("stamp", "stamp_fill", "stamp_apply", "stamp_clear", "stamp_select"):
        assert hasattr(bpy.ops.dots_bench, name), name
    s = ctx.scene.dots_bench_stamp
    obj = slab()
    stamp.add_stamp(ctx, obj, stamp.stamp_matrix(Vector((0, 0, 5)), Vector((0, 0, 1))))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from test_fit_split import _Layout
    for shape in [i.identifier for i in s.bl_rna.properties["shape"].enum_items]:
        for pattern in ('SCATTER', 'RINGS'):
            s.shape, s.fill_pattern = shape, pattern
            for panel in (stamp.DOTSBENCH_PT_stamp, stamp.DOTSBENCH_PT_stamp_fill):
                holder = type("Holder", (), {})()
                holder.layout = _Layout()
                panel.draw(holder, ctx)
    from dots_bench import popout
    for panel in (popout.DOTSBENCH_OT_stamp_settings, popout.DOTSBENCH_PT_stamp_fill_pop):
        holder = type("Holder", (), {})()
        holder.layout = _Layout()
        panel.draw(holder, ctx)
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    popout.DOTSBENCH_MT_pie.draw(holder, ctx)
    ops = {a for a, _t in holder.layout.log}
    assert {"dots_bench.stamp", "dots_bench.popout", "dots_bench.stamp_settings", "dots_bench.stamp_apply"} <= ops, ops
    assert bpy.ops.dots_bench.stamp_select() == {'FINISHED'}
    assert [o.name for o in ctx.selected_objects] == [stamp.stamps_of(obj)[0].name]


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
