"""Headless tests for My Library (your printers, materials, defaults and
stamps kept in a folder).

    blender -b --factory-startup --python tests/test_library.py
    # or: python tests/test_library.py   (with pip install bpy)
"""

import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import bpy  # first: the PyPI bpy module provides bmesh/mathutils
import bmesh  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import dots_bench  # noqa: E402
from dots_bench.userlib import ops, store  # noqa: E402

TMP = tempfile.mkdtemp(prefix="dots_bench_lib_")


def reset(folder="lib"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        dots_bench.unregister()
    except Exception:
        pass
    dots_bench.register()
    path = os.path.join(TMP, folder)
    shutil.rmtree(path, ignore_errors=True)
    store.set_root(path)
    return bpy.context, path


def cube(name, size, location=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def test_folder_is_made_and_kept():
    _ctx, path = reset()
    made = store.ensure(path)
    for f in ("README.txt", "printers.json", "materials.json", "defaults.json"):
        assert os.path.isfile(os.path.join(path, f)), f
    assert os.path.isdir(os.path.join(path, "stamps"))
    assert "printers.json" in made
    # Existing files are never overwritten.
    with open(os.path.join(path, "printers.json"), "w") as f:
        json.dump({"printers": [{"name": "Kept", "bed": [1, 2, 3]}]}, f)
    assert store.ensure(path) == []
    assert [p["name"] for p in store.printers()] == ["Kept"]


def test_printer_saved_listed_and_removed():
    ctx, path = reset()
    b = ctx.scene.dots_bench
    b.printer_model = 'CUSTOM'
    b.bed_x, b.bed_y, b.bed_z = 250.0, 210.0, 220.0
    ctx.scene.dots_bench_mold.printer = 'FDM'
    bpy.ops.dots_bench.library_save_printer(name="Shop Prusa", kind='FDM')
    assert b.printer_model == store.user_key("Shop Prusa")
    with open(os.path.join(path, "printers.json")) as f:
        data = json.load(f)
    assert data["printers"][0]["bed"] == [250.0, 210.0, 220.0]
    # Choosing it from another printer fills the bed back in.
    b.printer_model = 'BAMBU_H3C'
    assert (b.bed_x, b.bed_y, b.bed_z) == (330.0, 320.0, 325.0)
    b.printer_model = store.user_key("Shop Prusa")
    assert (b.bed_x, b.bed_y, b.bed_z) == (250.0, 210.0, 220.0)
    # A second printer saved later doesn't change the first choice.
    store.add_printer("A big resin", 'RESIN', (200, 120, 250))
    assert b.printer_model == store.user_key("Shop Prusa")
    b.printer_model = store.user_key("A big resin")
    assert ctx.scene.dots_bench_mold.printer == 'RESIN'
    bpy.ops.dots_bench.library_remove_printer()
    assert b.printer_model == 'CUSTOM'
    assert [p["name"] for p in store.printers()] == ["Shop Prusa"]


def test_printer_written_by_hand_appears():
    ctx, path = reset()
    store.ensure(path)
    with open(os.path.join(path, "printers.json"), "w") as f:
        json.dump({"printers": [{"name": "Hand made", "type": "resin", "bed": [100, 60, 150]},
                                {"name": "Broken", "bed": "big"}]}, f)
    assert [p["name"] for p in store.printers()] == ["Hand made"]
    b = ctx.scene.dots_bench
    b.printer_model = store.user_key("Hand made")
    assert (b.bed_x, b.bed_y, b.bed_z) == (100.0, 60.0, 150.0)
    assert ctx.scene.dots_bench_mold.printer == 'RESIN'


def test_bad_json_is_reported_not_fatal():
    ctx, path = reset()
    store.ensure(path)
    with open(os.path.join(path, "materials.json"), "w") as f:
        f.write("{ not json")
    assert store.materials("mold") == []
    assert "materials.json" in store.problems
    from test_fit_split import _Layout
    holder = type("Holder", (), {})()
    holder.layout = _Layout()
    ops.DOTSBENCH_PT_library.draw(holder, ctx)
    assert any("materials.json" in str(t) for _a, t in holder.layout.log)


def test_material_saved_and_used():
    ctx, _path = reset()
    s = ctx.scene.dots_bench_mold
    s.mold_material = 'DS30'
    s.mold_density, s.mold_mix_a, s.mold_mix_b = 1.2, 100.0, 7.0
    bpy.ops.dots_bench.library_save_material(name="My tin mix", kind='MOLD')
    assert s.mold_material == store.user_key("My tin mix")
    s.mold_material = 'DS20'
    assert abs(s.mold_density - 1.08) < 1e-6
    s.mold_material = store.user_key("My tin mix")
    assert abs(s.mold_density - 1.2) < 1e-6 and s.mold_mix_b == 7.0
    s.cast_material = 'CONCRETE'
    s.cast_density, s.cast_shrink = 2.1, 0.5
    bpy.ops.dots_bench.library_save_material(name="Glass fibre concrete", kind='CAST')
    s.cast_material = 'WAX'
    s.cast_material = store.user_key("Glass fibre concrete")
    assert abs(s.cast_density - 2.1) < 1e-6 and abs(s.cast_shrink - 0.5) < 1e-6
    from dots_bench.mold.settings import material_info
    assert material_info('CAST', s.cast_material)[0] == "Glass fibre concrete"
    bpy.ops.dots_bench.library_remove_material(kind='CAST')
    assert s.cast_material == 'CONCRETE'
    assert material_info('CAST', store.user_key("Glass fibre concrete"))[0].startswith("(")


def test_defaults_saved_and_applied_to_new_files():
    ctx, path = reset()
    b, st, m = ctx.scene.dots_bench, ctx.scene.dots_bench_stamp, ctx.scene.dots_bench_mold
    b.printer_model = 'BAMBU_H2D'
    b.bed_x = 300.0  # both nozzles
    st.shape, st.size, st.depth = 'HEX', 6.5, 3.0
    m.mold_material, m.box_wall = 'SC40', 12.0
    b.head_width = 161.0
    bpy.ops.dots_bench.library_save_defaults()
    with open(os.path.join(path, "defaults.json")) as f:
        data = json.load(f)
    assert data["bench"]["printer_model"] == 'BAMBU_H2D'
    assert "target" not in data["stamp"] and "master" not in data["mold"]
    assert "cast_volume" not in data["mold"]  # results aren't settings
    # A new file: the load handler applies them.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    ops._new_file(None)
    b, st, m = ctx.scene.dots_bench, ctx.scene.dots_bench_stamp, ctx.scene.dots_bench_mold
    assert b.printer_model == 'BAMBU_H2D' and b.bed_x == 300.0
    assert (st.shape, st.size, st.depth) == ('HEX', 6.5, 3.0)
    assert m.mold_material == 'SC40' and m.box_wall == 12.0
    assert b.head_width == 161.0


def test_built_in_stamp_saved_and_used():
    ctx, path = reset()
    st = ctx.scene.dots_bench_stamp
    st.shape, st.size, st.length, st.depth, st.operation = 'SLOT', 4.0, 12.0, 2.0, 'ADD'
    bpy.ops.dots_bench.library_save_stamp(name="Strap slot")
    assert os.path.isfile(os.path.join(path, "stamps", "Strap slot.json"))
    assert not os.path.exists(os.path.join(path, "stamps", "Strap slot.blend"))
    st.shape, st.size, st.operation = 'ROUND', 10.0, 'CUT'
    bpy.ops.dots_bench.library_use_stamp(name="Strap slot")
    assert (st.shape, st.size, st.length, st.depth, st.operation) == \
        ('SLOT', 4.0, 12.0, 2.0, 'ADD')
    bpy.ops.dots_bench.library_delete_stamp(name="Strap slot")
    assert store.stamps() == []


def test_custom_stamp_brings_its_shape():
    ctx, path = reset()
    st = ctx.scene.dots_bench_stamp
    brush = cube("Leaf", 4.0, location=(50, 0, 0))
    brush.rotation_euler = (0.0, 0.0, math.radians(30))
    brush.scale = (1.0, 2.0, 0.5)
    st.shape, st.custom_shape, st.custom_lead = 'CUSTOM', brush, 'FACE'
    st.custom_face_normal = (1.0, 0.0, 0.0)
    st.custom_scale = 150.0
    bpy.ops.dots_bench.library_save_stamp(name="Leaf / small")  # "/" can't be in a file name
    e = ops.find_stamp(ctx, "Leaf / small")
    assert e is not None and e["mesh"] and os.path.isfile(e["mesh"])
    # Another computer: a new file with nothing in it.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    st = ctx.scene.dots_bench_stamp
    bpy.ops.dots_bench.library_use_stamp(name="Leaf / small")
    shape = st.custom_shape
    assert st.shape == 'CUSTOM' and shape is not None
    assert shape.name in ctx.scene.objects
    assert len(shape.data.vertices) == 8
    d = shape.dimensions
    assert abs(d.x - 4.0) < 1e-4 and abs(d.y - 8.0) < 1e-4 and abs(d.z - 2.0) < 1e-4
    assert abs(shape.rotation_euler.z - math.radians(30)) < 1e-5
    assert st.custom_lead == 'FACE' and tuple(st.custom_face_normal) == (1.0, 0.0, 0.0)
    assert abs(st.custom_scale - 150.0) < 1e-4
    # Using it again doesn't bring in a second copy.
    bpy.ops.dots_bench.library_use_stamp(name="Leaf / small")
    assert st.custom_shape is shape
    assert len([o for o in bpy.data.objects if o.get(ops.LIB_STAMP)]) == 1


def test_panels_draw():
    from test_fit_split import _Layout
    from dots_bench.core.panel import draw_bed
    from dots_bench.mold import panels as mold_panels
    for with_folder in (False, True):
        ctx, path = reset()
        if not with_folder:
            store.set_root("")
        else:
            store.add_printer("Mine", 'FDM', (100, 100, 100))
            store.add_material("mold", {"name": "My silicone", "density": 1.1})
            ctx.scene.dots_bench_mold.mold_material = store.user_key("My silicone")
            bpy.ops.dots_bench.library_save_stamp(name="Round")
        for panel in (ops.DOTSBENCH_PT_library, ops.DOTSBENCH_PT_stamp_library,
                      mold_panels.DOTSBENCH_PT_mold_amounts):
            holder = type("Holder", (), {})()
            holder.layout = _Layout()
            if panel is mold_panels.DOTSBENCH_PT_mold_amounts:
                cube("Master", 10.0)
                ctx.view_layer.objects.active = ctx.scene.objects["Master"]
            panel.draw(holder, ctx)
        draw_bed(_Layout(), ctx)
    log = []
    ops.draw_stamp_library(_Layout(log), ctx)
    assert any(t == "Round" for _a, t in log)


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
    store.set_root(None)
    shutil.rmtree(TMP, ignore_errors=True)
    print("%d passed, %d failed" % (len(tests) - failed, failed))
    return failed


if __name__ == "__main__":
    code = main()
    if bpy.app.background and not hasattr(sys, "ps1"):
        sys.exit(1 if code else 0)
