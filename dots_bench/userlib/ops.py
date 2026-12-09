"""Library buttons: save and remove your printers, materials, defaults and
stamps, and the My Library panel. The files themselves are in ``store``."""

import os

import bpy
from bpy.app.handlers import persistent
from bpy.props import EnumProperty, StringProperty

from ..core.panel import BenchPanel, prefs
from . import store

LIB_STAMP = "dots_bench_lib_stamp"
LIB_MTIME = "dots_bench_lib_mtime"
BRUSH_COLL = "Library Brushes"
ASSET_LIB_NAME = "Dot's Bench Stamps"

# Settings groups saved as your defaults: (key in defaults.json, scene attribute).
GROUPS = (("bench", "dots_bench"), ("stamp", "dots_bench_stamp"), ("mold", "dots_bench_mold"))
# Stamp settings that belong to the session, not to a stamp.
STAMP_SKIP = {"live", "solver"}


# ---------------------------------------------------------------------------
# Settings to and from plain values
# ---------------------------------------------------------------------------

def snapshot(pg, hidden=(), skip=()):
    """The settings of property group ``pg`` as plain JSON values. Objects
    and hidden values are left out, except hidden names listed in ``hidden``."""
    out = {}
    for p in pg.bl_rna.properties:
        k = p.identifier
        if k in ("rna_type", "name") or k in skip or p.is_readonly:
            continue
        if p.type in ('POINTER', 'COLLECTION'):
            continue
        if p.is_hidden and k not in hidden:
            continue
        v = getattr(pg, k)
        if p.type == 'ENUM' and p.is_enum_flag:
            v = sorted(v)
        elif getattr(p, "is_array", False):
            v = list(v)
        out[k] = v
    return out


def apply_values(pg, data, skip=()):
    """Set ``pg`` from ``data`` in the group's own order, so a preset choice
    is set before the numbers it fills in. Returns the names that could not
    be set (gone from this version, or a library entry not on this computer)."""
    failed = []
    if not isinstance(data, dict):
        return failed
    for p in pg.bl_rna.properties:
        k = p.identifier
        if k not in data or k in skip or p.is_readonly or p.type in ('POINTER', 'COLLECTION'):
            continue
        v = data[k]
        if p.type == 'ENUM' and p.is_enum_flag:
            v = set(v)
        try:
            setattr(pg, k, v)
        except (TypeError, ValueError, AttributeError):
            failed.append(k)
    return failed


def save_defaults(context):
    data = {key: snapshot(getattr(context.scene, attr)) for key, attr in GROUPS}
    store.save("defaults", data, context)


def load_defaults(context):
    """Apply defaults.json to the scene. Returns (applied?, names not set)."""
    data = store.load("defaults", context)
    if not any(isinstance(data.get(key), dict) and data[key] for key, _a in GROUPS):
        return False, []
    failed = []
    for key, attr in GROUPS:
        pg = getattr(context.scene, attr, None)
        if pg is not None:
            failed += apply_values(pg, data.get(key))
    return True, failed


@persistent
def _new_file(_dummy):
    """New files start with your defaults."""
    if bpy.data.filepath or not store.ready():
        return
    try:
        load_defaults(bpy.context)
    except Exception as e:  # never break opening a file
        print("Dot's Bench: could not apply your defaults:", e)


# ---------------------------------------------------------------------------
# Stamps
# ---------------------------------------------------------------------------

def find_stamp(context, name):
    for e in store.stamps(context):
        if e["name"] == name:
            return e
    return None


def save_stamp(context, name, note=""):
    """Write the current stamp settings, and its brush shape when it has
    one, to the library."""
    s = context.scene.dots_bench_stamp
    settings = snapshot(s, hidden={"custom_face_normal"}, skip=STAMP_SKIP)
    root = store.root(context)
    if not root:
        raise RuntimeError("Set a library folder first")
    store.ensure(root)
    _json, blend = store.stamp_paths(name, context)
    mesh_file = obj_name = None
    if s.shape == 'CUSTOM':
        src = s.custom_shape
        if src is None or src.type != 'MESH':
            raise RuntimeError("Pick the brush shape first")
        deps = context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(src.evaluated_get(deps))
        me.name = name
        ob = bpy.data.objects.new(name, me)
        ob.matrix_world = src.matrix_world.copy()
        ob[LIB_STAMP] = name
        try:
            ob.asset_mark()
            ob.asset_data.description = "Dot's Bench stamp brush"
            ob.asset_data.tags.new("Dot's Bench stamp")
            ob.asset_generate_preview()
        except (AttributeError, RuntimeError):
            pass
        obj_name = ob.name
        try:
            bpy.data.libraries.write(blend, {ob}, fake_user=True, compress=True)
        finally:
            bpy.data.objects.remove(ob)
            bpy.data.meshes.remove(me)
        mesh_file = blend
    elif os.path.exists(blend):
        os.remove(blend)  # this name now holds a built-in shape
    store.write_stamp(name, settings, mesh_file, obj_name, note, context)


def _brush_collection(context):
    coll = bpy.data.collections.get(BRUSH_COLL)
    if coll is None:
        coll = bpy.data.collections.new(BRUSH_COLL)
    if context.scene.collection.children.get(coll.name) is None:
        context.scene.collection.children.link(coll)
    return coll


def load_brush(context, entry):
    """The brush object of a saved stamp, brought into this file once (again
    only when the library copy changed)."""
    path = entry["mesh"]
    mtime = int(os.path.getmtime(path))
    for ob in bpy.data.objects:
        if ob.get(LIB_STAMP) == entry["name"] and ob.get(LIB_MTIME) == mtime and \
                ob.type == 'MESH':
            return ob
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        names = [n for n in src.objects if n == entry["object"]] or src.objects[:1]
        dst.objects = names
    obs = [ob for ob in dst.objects if ob is not None]
    if not obs:
        raise RuntimeError("No brush shape in %s" % os.path.basename(path))
    ob = obs[0]
    try:
        ob.asset_clear()
    except AttributeError:
        pass
    ob.use_fake_user = False
    ob[LIB_STAMP] = entry["name"]
    ob[LIB_MTIME] = mtime
    _brush_collection(context).objects.link(ob)
    return ob


def use_stamp(context, name):
    """Set the stamp settings (and brush) from a saved stamp. Returns the
    names of settings that could not be set."""
    e = find_stamp(context, name)
    if e is None:
        raise RuntimeError("No stamp called %s in the library" % name)
    s = context.scene.dots_bench_stamp
    failed = apply_values(s, e["settings"], skip=STAMP_SKIP)
    if e["mesh"]:
        if not os.path.exists(e["mesh"]):
            raise RuntimeError("Brush file missing: %s" % os.path.basename(e["mesh"]))
        s.custom_shape = load_brush(context, e)
        s.shape = 'CUSTOM'
    return failed


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

def _need_folder(op, context):
    if store.root(context):
        return True
    op.report({'ERROR'}, "Choose a library folder first (My Library, or the add-on's "
              "preferences)")
    return False


class DOTSBENCH_OT_library_setup(bpy.types.Operator):
    """Make the library's subfolders and files where they are missing. Nothing
    already there is changed"""
    bl_idname = "dots_bench.library_setup"
    bl_label = "Set Up Folder"

    def execute(self, context):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        try:
            made = store.ensure(store.root(context))
        except OSError as e:
            self.report({'ERROR'}, "Can't make the folder: %s" % e)
            return {'CANCELLED'}
        self.report({'INFO'}, "Made: " + ", ".join(made) if made else "Library is complete")
        return {'FINISHED'}


class DOTSBENCH_OT_library_open(bpy.types.Operator):
    """Open the library folder in your file manager"""
    bl_idname = "dots_bench.library_open"
    bl_label = "Open Folder"

    def execute(self, context):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        root = store.root(context)
        store.ensure(root)
        bpy.ops.wm.path_open(filepath=root)
        return {'FINISHED'}


class _Named:
    name: StringProperty(name="Name", description="Saving under a name already used "
                         "replaces that entry")

    def invoke(self, context, _event):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=320)


class DOTSBENCH_OT_library_save_printer(_Named, bpy.types.Operator):
    """Save the bed size under a name. It then appears in the printer list on
    every computer that uses this library"""
    bl_idname = "dots_bench.library_save_printer"
    bl_label = "Save Printer"

    kind: EnumProperty(name="Type", items=[('FDM', "FDM", "Filament printer"),
                                           ('RESIN', "Resin", "SLA / MSLA printer")])
    note: StringProperty(name="Note")

    def invoke(self, context, event):
        b = context.scene.dots_bench
        m = getattr(context.scene, "dots_bench_mold", None)
        if m is not None:
            self.kind = m.printer
        if not self.name:
            label = b.bl_rna.properties["printer_model"].enum_items.get(b.printer_model)
            self.name = "My printer" if b.printer_model == 'CUSTOM' or label is None \
                else label.name + " (mine)"
        return super().invoke(context, event)

    def draw(self, context):
        b = context.scene.dots_bench
        col = self.layout.column()
        col.prop(self, "name")
        col.prop(self, "kind", expand=True)
        col.prop(self, "note")
        col.label(text="Bed: %g × %g × %g mm" % (b.bed_x, b.bed_y, b.bed_z))

    def execute(self, context):
        name = self.name.strip()
        if not name or not _need_folder(self, context):
            self.report({'ERROR'}, "Give the printer a name")
            return {'CANCELLED'}
        b = context.scene.dots_bench
        store.add_printer(name, self.kind, (b.bed_x, b.bed_y, b.bed_z), self.note, context)
        b.printer_model = store.user_key(name)
        self.report({'INFO'}, "Saved printer %s" % name)
        return {'FINISHED'}


class DOTSBENCH_OT_library_remove_printer(bpy.types.Operator):
    """Remove the chosen printer from your library"""
    bl_idname = "dots_bench.library_remove_printer"
    bl_label = "Remove Printer"

    @classmethod
    def poll(cls, context):
        return context.scene.dots_bench.printer_model.startswith("USER_")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        from ..props import printer_preset
        b = context.scene.dots_bench
        p = printer_preset(b.printer_model)
        if p is None:
            return {'CANCELLED'}
        store.remove_entry("printers", "printers", p[0], context)
        b.printer_model = 'CUSTOM'
        self.report({'INFO'}, "Removed printer %s" % p[0])
        return {'FINISHED'}


_KIND = [('MOLD', "Mold", "The mold material (silicone, plaster…)"),
         ('CAST', "Cast", "What is poured into the mold")]


class DOTSBENCH_OT_library_save_material(_Named, bpy.types.Operator):
    """Save the material's numbers (density, mix, names, shrinkage) under a
    name in your library"""
    bl_idname = "dots_bench.library_save_material"
    bl_label = "Save Material"

    kind: EnumProperty(name="Kind", items=_KIND, options={'HIDDEN'})
    note: StringProperty(name="Note")

    def invoke(self, context, event):
        from ..mold.settings import material_info
        s = context.scene.dots_bench_mold
        key = s.mold_material if self.kind == 'MOLD' else s.cast_material
        if not self.name:
            self.name = material_info(self.kind, key)[0] + " (mine)"
        return super().invoke(context, event)

    def execute(self, context):
        name = self.name.strip()
        if not name:
            self.report({'ERROR'}, "Give the material a name")
            return {'CANCELLED'}
        s = context.scene.dots_bench_mold
        p = "mold_" if self.kind == 'MOLD' else "cast_"
        entry = {"name": name, "density": getattr(s, p + "density"),
                 "part_a": getattr(s, p + "mix_a"), "part_b": getattr(s, p + "mix_b"),
                 "mix_by": getattr(s, p + "mix_by"), "name_a": getattr(s, p + "part_a"),
                 "name_b": getattr(s, p + "part_b"), "note": self.note}
        if self.kind == 'CAST':
            entry["shrink"] = s.cast_shrink
        store.add_material(self.kind.lower(), entry, context)
        setattr(s, p + "material", store.user_key(name))
        self.report({'INFO'}, "Saved %s material %s" % (self.kind.lower(), name))
        return {'FINISHED'}


class DOTSBENCH_OT_library_remove_material(bpy.types.Operator):
    """Remove the chosen material from your library"""
    bl_idname = "dots_bench.library_remove_material"
    bl_label = "Remove Material"

    kind: EnumProperty(name="Kind", items=_KIND, options={'HIDDEN'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        from ..mold.settings import material_info
        s = context.scene.dots_bench_mold
        attr = "mold_material" if self.kind == 'MOLD' else "cast_material"
        key = getattr(s, attr)
        if not key.startswith("USER_"):
            self.report({'ERROR'}, "Only your own materials can be removed")
            return {'CANCELLED'}
        name = material_info(self.kind, key)[0]
        store.remove_entry("materials", self.kind.lower(), name, context)
        setattr(s, attr, 'DS20' if self.kind == 'MOLD' else 'CONCRETE')
        self.report({'INFO'}, "Removed %s" % name)
        return {'FINISHED'}


class DOTSBENCH_OT_library_save_defaults(bpy.types.Operator):
    """Save the current Dot's Bench settings (printer, bed, split, stamp, mold
    and measurements) as the settings every new file starts with"""
    bl_idname = "dots_bench.library_save_defaults"
    bl_label = "Save as My Defaults"

    def invoke(self, context, event):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        save_defaults(context)
        self.report({'INFO'}, "Saved your defaults; new files start with them")
        return {'FINISHED'}


class DOTSBENCH_OT_library_load_defaults(bpy.types.Operator):
    """Set this file's Dot's Bench settings back to your saved defaults"""
    bl_idname = "dots_bench.library_load_defaults"
    bl_label = "Load My Defaults"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        done, failed = load_defaults(context)
        if not done:
            self.report({'WARNING'}, "No defaults saved yet")
            return {'CANCELLED'}
        if failed:
            self.report({'WARNING'}, "Defaults loaded; not set: " + ", ".join(failed))
        else:
            self.report({'INFO'}, "Defaults loaded")
        return {'FINISHED'}


class DOTSBENCH_OT_library_save_stamp(_Named, bpy.types.Operator):
    """Save the current stamp (shape, size, depth, side into the surface and
    the brush shape itself) to your library"""
    bl_idname = "dots_bench.library_save_stamp"
    bl_label = "Save Stamp"

    note: StringProperty(name="Note")

    def invoke(self, context, event):
        s = context.scene.dots_bench_stamp
        if not self.name:
            self.name = s.custom_shape.name if s.shape == 'CUSTOM' and s.custom_shape \
                else "%s %g mm" % (s.bl_rna.properties["shape"].enum_items[s.shape].name,
                                   s.size)
        return super().invoke(context, event)

    def execute(self, context):
        name = self.name.strip()
        if not name:
            self.report({'ERROR'}, "Give the stamp a name")
            return {'CANCELLED'}
        try:
            save_stamp(context, name, self.note)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, "Saved stamp %s" % name)
        return {'FINISHED'}


class DOTSBENCH_OT_library_use_stamp(bpy.types.Operator):
    """Set the stamp settings, and the brush shape, from this saved stamp"""
    bl_idname = "dots_bench.library_use_stamp"
    bl_label = "Use Stamp"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Stamp")

    def execute(self, context):
        try:
            failed = use_stamp(context, self.name)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if failed:
            self.report({'WARNING'}, "Using %s; not set: %s" % (self.name, ", ".join(failed)))
        else:
            self.report({'INFO'}, "Using %s" % self.name)
        return {'FINISHED'}


class DOTSBENCH_OT_library_delete_stamp(bpy.types.Operator):
    """Delete this stamp's files from the library (on every synced computer)"""
    bl_idname = "dots_bench.library_delete_stamp"
    bl_label = "Delete Stamp"

    name: StringProperty(name="Stamp")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Delete %s?" % self.name,
            message="Its files are removed from the library folder", confirm_text="Delete")

    def execute(self, context):
        gone = store.delete_stamp(self.name, context)
        if not gone:
            self.report({'WARNING'}, "Nothing to delete")
            return {'CANCELLED'}
        self.report({'INFO'}, "Deleted %s" % self.name)
        return {'FINISHED'}


def asset_library(context):
    """Blender's asset library entry for the stamps folder, or None."""
    d = store.stamps_dir(context)
    if not d:
        return None
    for lib in context.preferences.filepaths.asset_libraries:
        if os.path.normcase(os.path.normpath(bpy.path.abspath(lib.path))) == \
                os.path.normcase(os.path.normpath(d)):
            return lib
    return None


class DOTSBENCH_OT_library_asset_browser(bpy.types.Operator):
    """Add the stamps folder to Blender's Asset Libraries, so saved brush
    shapes show in the Asset Browser with previews. Changes Blender's own
    preferences on this computer"""
    bl_idname = "dots_bench.library_asset_browser"
    bl_label = "Show Stamps in Asset Browser"

    def execute(self, context):
        if not _need_folder(self, context):
            return {'CANCELLED'}
        store.ensure(store.root(context))
        if asset_library(context) is not None:
            self.report({'INFO'}, "Already in the Asset Browser")
            return {'CANCELLED'}
        libs = context.preferences.filepaths.asset_libraries
        before = set(libs.keys())
        bpy.ops.preferences.asset_library_add(directory=store.stamps_dir(context))
        for lib in libs:
            if lib.name not in before:
                lib.name = ASSET_LIB_NAME
        context.preferences.is_dirty = True
        self.report({'INFO'}, "Added %s to the Asset Libraries" % ASSET_LIB_NAME)
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------

def draw_folder(layout, context):
    """Folder choice and what is in it: the panel and the preferences."""
    p = prefs(context)
    col = layout.column(align=True)
    if p is not None:
        col.prop(p, "library_path", text="")
    root = store.root(context)
    if not root:
        col.label(text="Choose a folder, e.g. in NextCloud,", icon='INFO')
        col.label(text="to keep printers, materials, defaults")
        col.label(text="and stamps the same on every computer.")
        return False
    if not os.path.isdir(root):
        col.alert = True
        col.label(text="Folder not found", icon='ERROR')
        col.operator("dots_bench.library_setup", text="Make It")
        return False
    mats = len(store.materials("mold", context)) + len(store.materials("cast", context))
    col.label(text="%d printers, %d materials, %d stamps" % (
        len(store.printers(context)), mats, len(store.stamps(context))))
    for fn, err in sorted(store.problems.items()):
        sub = col.column(align=True)
        sub.alert = True
        sub.label(text="Can't read %s:" % fn, icon='ERROR')
        sub.label(text=err[:60])
    return True


class DOTSBENCH_PT_library(BenchPanel, bpy.types.Panel):
    bl_label = "My Library"
    bench_area = 'LIBRARY'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        if not draw_folder(layout, context):
            return
        row = layout.row(align=True)
        row.operator("dots_bench.library_open", icon='FILE_FOLDER')
        row.operator("dots_bench.library_setup", text="", icon='FILE_REFRESH')
        col = layout.column(align=True)
        col.label(text="New files start with your defaults:")
        col.operator("dots_bench.library_save_defaults", icon='EXPORT')
        col.operator("dots_bench.library_load_defaults", icon='IMPORT')
        if asset_library(context) is None:
            layout.operator("dots_bench.library_asset_browser", icon='ASSET_MANAGER')
        else:
            layout.label(text="Stamps are in the Asset Browser", icon='ASSET_MANAGER')
        col = layout.column(align=True)
        col.label(text="Save printers and materials with the")
        col.label(text="+ next to their lists; stamps in")
        col.label(text="Stamp & Cut > Stamp Library.")


class DOTSBENCH_PT_stamp_library(BenchPanel, bpy.types.Panel):
    bl_label = "Stamp Library"
    bl_parent_id = "DOTSBENCH_PT_stamp"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        draw_stamp_library(self.layout, context)


def draw_stamp_library(layout, context):
    if not store.ready(context):
        layout.label(text="Choose a folder in My Library first", icon='INFO')
        return
    layout.operator("dots_bench.library_save_stamp", text="Save This Stamp…", icon='ADD')
    entries = store.stamps(context)
    if not entries:
        layout.label(text="No saved stamps yet")
        return
    col = layout.column(align=True)
    for e in entries:
        row = col.row(align=True)
        op = row.operator("dots_bench.library_use_stamp", text=e["name"],
                          icon='MESH_DATA' if e["mesh"] else 'MESH_CIRCLE')
        op.name = e["name"]
        op = row.operator("dots_bench.library_delete_stamp", text="", icon='X')
        op.name = e["name"]


def draw_add_remove(layout, add_op, remove_op, can_remove, **props):
    """+ and - buttons beside a list that takes library entries."""
    op = layout.operator(add_op, text="", icon='ADD')
    for k, v in props.items():
        setattr(op, k, v)
    sub = layout.row(align=True)
    sub.enabled = can_remove
    op = sub.operator(remove_op, text="", icon='REMOVE')
    for k, v in props.items():
        setattr(op, k, v)


classes = (
    DOTSBENCH_OT_library_setup,
    DOTSBENCH_OT_library_open,
    DOTSBENCH_OT_library_save_printer,
    DOTSBENCH_OT_library_remove_printer,
    DOTSBENCH_OT_library_save_material,
    DOTSBENCH_OT_library_remove_material,
    DOTSBENCH_OT_library_save_defaults,
    DOTSBENCH_OT_library_load_defaults,
    DOTSBENCH_OT_library_save_stamp,
    DOTSBENCH_OT_library_use_stamp,
    DOTSBENCH_OT_library_delete_stamp,
    DOTSBENCH_OT_library_asset_browser,
    DOTSBENCH_PT_library,
    DOTSBENCH_PT_stamp_library,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    if _new_file not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_new_file)


def unregister():
    if _new_file in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_new_file)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
