"""Mold operators: check the master, find the direction it comes out, mark air
traps, lay out the parting, work out amounts and export the pieces."""

import math
import os

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy_extras.io_utils import ExportHelper
from mathutils import Matrix, Vector

from . import analysis, build, calc, parting
from .settings import DIRECTION_VECTORS, DIRECTIONS, get_master, printer, settings
from ..core.units import bu_to_mm, mm_to_bu

ROLE = "dots_bench_mold_role"
PLAN_KEY = "dots_bench_mold_plan"
PLAN_PARENT = "Mold Plans"
MAP_ATTR = "Draft"
COLORS = {analysis.OK: (0.30, 0.75, 0.35, 1.0),
          analysis.NO_DRAFT: (0.95, 0.80, 0.15, 1.0),
          analysis.UNDERCUT: (0.90, 0.20, 0.15, 1.0)}
SHADING_KEY = "dots_bench_mold_shading"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def direction_vector(s):
    return Vector(DIRECTION_VECTORS[s.direction])


def axis_index(s):
    return {'X': 0, 'Y': 1, 'Z': 2}[s.direction[-1]]


def plan_collection(master, create=True):
    """Collection for the plan objects of one master (map, markers, parting)."""
    coll = master.get(PLAN_KEY)
    if isinstance(coll, bpy.types.Collection):
        return coll
    if not create:
        return None
    parent = bpy.data.collections.get(PLAN_PARENT)
    if parent is None:
        parent = bpy.data.collections.new(PLAN_PARENT)
    root = bpy.context.scene.collection
    if parent.name not in root.children:
        root.children.link(parent)
    coll = bpy.data.collections.new("%s Mold" % master.name)
    coll.hide_render = True
    parent.children.link(coll)
    master[PLAN_KEY] = coll
    return coll


def plan_objects(master, role=None):
    coll = plan_collection(master, create=False)
    if coll is None:
        return []
    return [o for o in coll.objects if o.get(ROLE) and (role is None or o.get(ROLE) == role)]


def remove_plan_objects(master, role):
    n = 0
    for obj in plan_objects(master, role):
        me = obj.data if obj.type == 'MESH' else None
        bpy.data.objects.remove(obj)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
        n += 1
    return n


def _view3d_spaces(context):
    screen = context.window.screen if context.window else None
    if screen is None:
        return []
    return [a.spaces.active for a in screen.areas if a.type == 'VIEW_3D']


def show_attribute_colors(context, on):
    """Solid view colours from the draft map's attribute, or back as before."""
    for space in _view3d_spaces(context):
        shading = space.shading
        if on:
            if shading.color_type != 'VERTEX':  # "Attribute" in the menu
                context.scene[SHADING_KEY] = shading.color_type
            shading.color_type = 'VERTEX'
        elif shading.color_type == 'VERTEX':
            shading.color_type = context.scene.get(SHADING_KEY, 'MATERIAL')


def preflight(context, master):
    """Problems to fix before making a mold, as short lines."""
    from ..stamp.tool import is_watertight
    out = []
    if master.modifiers:
        out.append("Has modifiers: the check uses the result")
    elif not is_watertight(master):
        out.append("Not watertight: Clean Up or Rebuild Solid")
    sc = master.scale
    if abs(sc.x - sc.y) > 1e-6 or abs(sc.y - sc.z) > 1e-6 or sc.x < 0:
        out.append("Scaled unevenly or mirrored: Apply Scale")
    return out


def master_size_mm(context, master):
    return tuple(d * bu_to_mm(context) for d in master.dimensions)


def lay_flat(verts, tris):
    """Turn a piece so its biggest flat face lies on the bed (z = 0), centred
    on x, y = 0. Returns the new vertices."""
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1) * 0.5
    keep = area > 0
    if not keep.any():
        return verts
    normal = cross[keep] / (2 * area[keep])[:, None]
    area = area[keep]
    # Group faces by direction and try the biggest groups.
    keys = np.round(normal / 0.02).astype(np.int64)
    groups, sums = {}, {}
    for key, w, nrm in zip(map(tuple, keys), area, normal):
        groups[key] = groups.get(key, 0.0) + w
        sums[key] = sums.get(key, 0.0) + nrm * w
    candidates = sorted(groups, key=groups.get, reverse=True)[:12]
    size = float(np.linalg.norm(verts.max(0) - verts.min(0))) or 1.0
    best, best_n = -1.0, np.array((0.0, 0.0, -1.0))
    for key in candidates:
        n = sums[key] / (np.linalg.norm(sums[key]) or 1.0)  # the group's own normal
        on_plane = (normal @ n > 0.999)
        h = (a[keep] @ n)
        support = float(area[on_plane & (h >= (verts @ n).max() - size * 1e-4)].sum())
        if support > best:
            best, best_n = support, n
    rot = np.array(Vector(best_n).rotation_difference(Vector((0.0, 0.0, -1.0))).to_matrix())
    out = verts @ rot.T
    lo, hi = out.min(0), out.max(0)
    return out - np.array(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, lo[2]))


def _new_marker(coll, name, role, location, size):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = 'SPHERE'
    obj.empty_display_size = size
    obj.show_in_front = True
    obj.location = location
    obj[ROLE] = role
    coll.objects.link(obj)
    return obj


# --------------------------------------------------------------------------
# Master
# --------------------------------------------------------------------------

class _MasterOp:
    @classmethod
    def poll(cls, context):
        if get_master(context) is None:
            cls.poll_message_set("Select the master, or set it in the Mold panel")
            return False
        return context.mode == 'OBJECT'


class DOTSBENCH_OT_mold_repair(_MasterOp, bpy.types.Operator):
    """Fix the master's mesh so a mold can be made from it"""
    bl_idname = "dots_bench.mold_repair"
    bl_label = "Repair Master"
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(
        name="Repair",
        items=[('CLEAN', "Clean Up", "Merge doubled points, fill holes and point every "
                "face outwards; keeps all the detail"),
               ('REBUILD', "Rebuild Solid", "Remake the surface as one closed solid "
                "(voxel remesh): fixes anything, smooths the smallest detail")],
        default='CLEAN')

    def execute(self, context):
        from ..stamp.tool import is_watertight
        master = get_master(context)
        if self.mode == 'CLEAN':
            bm = bmesh.new()
            bm.from_mesh(master.data)
            size = max(master.dimensions) or 1.0
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=size * 1e-6)
            edges = [e for e in bm.edges if e.is_boundary]
            if edges:
                bmesh.ops.holes_fill(bm, edges=edges, sides=0)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.to_mesh(master.data)
            bm.free()
            master.data.update()
        else:
            dims = master.dimensions
            mod = master.modifiers.new("Rebuild", 'REMESH')
            mod.mode = 'VOXEL'
            mod.voxel_size = max(max(dims) / 400.0, 1e-4) / max(max(master.scale), 1e-9)
            with context.temp_override(object=master, active_object=master):
                bpy.ops.object.modifier_apply(modifier=mod.name)
        ok = is_watertight(master)
        self.report({'INFO'} if ok else {'WARNING'},
                    "%s is watertight now" % master.name if ok else
                    "Still has open edges: try Rebuild Solid")
        return {'FINISHED'}


class DOTSBENCH_OT_mold_apply_scale(_MasterOp, bpy.types.Operator):
    """Make the master's scale 1 without changing its size"""
    bl_idname = "dots_bench.mold_apply_scale"
    bl_label = "Apply Scale"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        master = get_master(context)
        if master.data.users > 1:
            self.report({'ERROR'}, "The mesh is shared with other objects: make it single "
                        "user first (Object > Relations)")
            return {'CANCELLED'}
        m = Matrix.Diagonal(master.scale).to_4x4()
        master.data.transform(m)
        if m.determinant() < 0:
            master.data.flip_normals()
        master.scale = (1.0, 1.0, 1.0)
        for child in master.children:
            child.matrix_parent_inverse = m @ child.matrix_parent_inverse
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Direction
# --------------------------------------------------------------------------

def make_draft_map(context, master, classes, m):
    """Coloured copy of the master over it: green releases, yellow drags,
    red locks."""
    remove_plan_objects(master, 'DRAFT_MAP')
    inv = np.array(master.matrix_world.inverted())
    co = m.co @ inv[:3, :3].T + inv[:3, 3]
    me = bpy.data.meshes.new("Draft Map")
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.ravel())
    me.loops.add(len(m.tris) * 3)
    me.loops.foreach_set("vertex_index", m.tris.ravel())
    me.polygons.add(len(m.tris))
    me.polygons.foreach_set("loop_start", np.arange(0, len(m.tris) * 3, 3))
    me.update()
    attr = me.color_attributes.new(MAP_ATTR, 'FLOAT_COLOR', 'CORNER')
    colors = np.array([COLORS[c] for c in classes], dtype=np.float32)
    attr.data.foreach_set("color", np.repeat(colors, 3, axis=0).ravel())
    me.color_attributes.active_color = attr
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    obj = bpy.data.objects.new("%s Draft Map" % master.name, me)
    obj[ROLE] = 'DRAFT_MAP'
    obj.hide_select = True
    plan_collection(master).objects.link(obj)
    obj.matrix_world = master.matrix_world
    obj.parent = master
    obj.matrix_parent_inverse = master.matrix_world.inverted()
    obj.show_in_front = True  # it sits exactly over the master
    return obj


class DOTSBENCH_OT_mold_check_draft(_MasterOp, bpy.types.Operator):
    """Colour the master by how it comes out of the mold: green releases,
    yellow drags (no draft), red locks (undercut)"""
    bl_idname = "dots_bench.mold_check_draft"
    bl_label = "Check Draft"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        m = analysis.Master(context, master)
        if not len(m.tris):
            self.report({'ERROR'}, "The master has no faces")
            return {'CANCELLED'}
        classes = analysis.classify(m, s.opens, direction_vector(s), s.min_draft)
        make_draft_map(context, master, classes, m)
        show_attribute_colors(context, True)
        drag, lock = analysis.undercut_report(m, classes)
        self.report({'WARNING'} if lock > 0.001 else {'INFO'},
                    "Locks: %.1f%% of the surface, drags: %.1f%%%s" % (
                        lock * 100, drag * 100,
                        "" if lock > 0.001 else ". It comes out cleanly"))
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_map(_MasterOp, bpy.types.Operator):
    """Remove the draft colours"""
    bl_idname = "dots_bench.mold_clear_map"
    bl_label = "Clear Draft Map"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        master = get_master(context)
        remove_plan_objects(master, 'DRAFT_MAP')
        show_attribute_colors(context, False)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_best_direction(_MasterOp, bpy.types.Operator):
    """Try every direction and pick the one with the least locked surface"""
    bl_idname = "dots_bench.mold_best_direction"
    bl_label = "Find Best Direction"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        m = analysis.Master(context, master)
        cands = [(k, DIRECTION_VECTORS[k]) for k, _l, _d in DIRECTIONS]
        key, lock, drag = analysis.best_direction(m, s.opens, s.min_draft, cands)
        s.direction = key
        label = dict((k, l) for k, l, _d in DIRECTIONS)[key] if s.opens == 'ONE'             else "apart along %s" % key[-1]
        self.report({'INFO'}, "Best: %s. Locks %.1f%%, drags %.1f%%" % (
            label, lock * 100, drag * 100))
        if any(plan_objects(master, 'DRAFT_MAP')):
            bpy.ops.dots_bench.mold_check_draft()
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Air traps and through-holes
# --------------------------------------------------------------------------

class DOTSBENCH_OT_mold_air_traps(_MasterOp, bpy.types.Operator):
    """Suggest where to pour in and where to vent, for the mold poured as
    the master stands: a marker for the pour point and one at every other
    high point where air gets trapped. Move or delete them as you like"""
    bl_idname = "dots_bench.mold_air_traps"
    bl_label = "Suggest Pour & Vents"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .flow import POUR_KEY, suggest
        s = settings(context)
        master = get_master(context)
        k = mm_to_bu(context)
        m = analysis.Master(context, master)
        pour, vents, how = suggest(m, s, k)
        remove_plan_objects(master, 'AIR_TRAP')
        coll = plan_collection(master)
        size = max(s.trap_radius * k * 0.4, m.size * 0.01)
        mark = _new_marker(coll, "Pour Point", 'AIR_TRAP', pour, size * 1.5)
        mark.empty_display_type = 'CONE'
        mark[POUR_KEY] = True
        for p in vents:
            _new_marker(coll, "Vent", 'AIR_TRAP', p, size)
        holes = sum(len(analysis.through_holes(m, a, max(m.size / 120.0, 1e-4)))
                    for a in range(3))
        msg = "Pour at %s; %d vent%s" % (how, len(vents), "" if len(vents) == 1 else "s")
        if holes:
            msg += "; %d hole%s right through: needs a blocker or a core" % (
                holes, "" if holes == 1 else "s")
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_markers(_MasterOp, bpy.types.Operator):
    """Remove the pour point and vent markers"""
    bl_idname = "dots_bench.mold_clear_markers"
    bl_label = "Clear Pour & Vents"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        remove_plan_objects(get_master(context), 'AIR_TRAP')
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Parting
# --------------------------------------------------------------------------

_AXIS_ROT = {0: Matrix.Rotation(math.radians(90.0), 3, 'Y'),
             1: Matrix.Rotation(math.radians(-90.0), 3, 'X'),
             2: Matrix.Identity(3)}


def add_parting_plane(context, master, axis, height):
    """A flat parting across world ``axis`` at ``height``: a Split cut plane,
    so Split for Printing can cut along it too."""
    from ..split.ops_split import make_cut_plane
    m_lo = [min((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
    m_hi = [max((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
    centre = Vector([(a + b) * 0.5 for a, b in zip(m_lo, m_hi)])
    centre[axis] = height
    size = max((Vector(m_hi) - Vector(m_lo)).length * 0.75, 1e-3)
    plane = make_cut_plane(context, master, centre, _AXIS_ROT[axis], size)
    plane.name = "Parting Plane"
    plane[ROLE] = 'PARTING_PLANE'
    for c in list(plane.users_collection):
        c.objects.unlink(plane)
    plan_collection(master).objects.link(plane)
    return plane


class DOTSBENCH_OT_mold_suggest_parting(_MasterOp, bpy.types.Operator):
    """Put a flat parting at the master's widest outline across the pull
    direction"""
    bl_idname = "dots_bench.mold_suggest_parting"
    bl_label = "Suggest Parting"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        m = analysis.Master(context, master)
        a = axis_index(s)
        axis_vec = [0.0, 0.0, 0.0]
        axis_vec[a] = 1.0
        height = analysis.parting_height(m, axis_vec)
        add_parting_plane(context, master, a, height)
        self.report({'INFO'}, "Parting at %.1f mm along %s: move it if you like" % (
            height * bu_to_mm(context), "XYZ"[a]))
        return {'FINISHED'}


class DOTSBENCH_OT_mold_add_plane(_MasterOp, bpy.types.Operator):
    """Add another flat parting through the middle of the master, for molds in
    more than two pieces. Move and turn it freely"""
    bl_idname = "dots_bench.mold_add_plane"
    bl_label = "Add Parting Plane"
    bl_options = {'REGISTER', 'UNDO'}

    axis: EnumProperty(name="Across", items=[('2', "Z", ""), ('1', "Y", ""), ('0', "X", "")],
                       default='2')

    def execute(self, context):
        master = get_master(context)
        a = int(self.axis)
        lo = min((master.matrix_world @ Vector(c))[a] for c in master.bound_box)
        hi = max((master.matrix_world @ Vector(c))[a] for c in master.bound_box)
        plane = add_parting_plane(context, master, a, (lo + hi) * 0.5)
        for o in context.selected_objects:
            o.select_set(False)
        plane.select_set(True)
        context.view_layer.objects.active = plane
        return {'FINISHED'}


class DOTSBENCH_OT_mold_curved_parting(_MasterOp, bpy.types.Operator):
    """Make a parting surface that follows the master's widest outline along
    the pull axis. It's a mesh: move, edit or sculpt it before building"""
    bl_idname = "dots_bench.mold_curved_parting"
    bl_label = "Curved Parting"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        m = analysis.Master(context, master)
        k = mm_to_bu(context)
        surface = parting.trace(m, axis_index(s), margin=(max(s.box_wall, s.skin + s.box_shell + s.flange_w) + 10.0) * k)
        remove_plan_objects(master, 'PARTING_SURFACE')
        me = surface.surface_mesh("Parting Surface")
        obj = bpy.data.objects.new("%s Parting Surface" % master.name, me)
        obj[ROLE] = 'PARTING_SURFACE'
        obj[parting.GRID_KEY] = surface.grid_info()
        obj.display_type = 'WIRE'
        obj.show_in_front = True
        obj.hide_render = True
        plan_collection(master).objects.link(obj)
        self.report({'INFO'}, "Parting surface made: edit it in Edit or Sculpt Mode if "
                    "the line needs to go elsewhere")
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Amounts
# --------------------------------------------------------------------------

class DOTSBENCH_OT_mold_amounts(_MasterOp, bpy.types.Operator):
    """Work out how much to mix for one cast, a poured silicone box and a
    silicone skin"""
    bl_idname = "dots_bench.mold_amounts"
    bl_label = "Work Out Amounts"
    bl_options = {'REGISTER'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        k = mm_to_bu(context)
        to_mm3 = 1.0 / k ** 3
        vol = calc.world_volume(context, master)
        if vol <= 0:
            self.report({'ERROR'}, "The master has no volume: is it closed?")
            return {'CANCELLED'}
        lo = [min((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
        hi = [max((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
        s.cast_volume = vol * to_mm3
        s.box_volume = max(calc.box_volume(lo, hi, s.box_wall * k) - vol, 0.0) * to_mm3
        s.skin_volume = -1.0
        if build.can_offset():
            try:
                me = build.offset_mesh(context, master, s.skin * k, name="Skin Estimate")
                s.skin_volume = max(calc.mesh_volume(me) - vol, 0.0) * to_mm3
                bpy.data.meshes.remove(me)
            except RuntimeError:
                pass
        s.amounts_for = master.name
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

class DOTSBENCH_OT_mold_export(bpy.types.Operator, ExportHelper):
    """Export the selected mold pieces for the slicer: each laid on its
    biggest flat face, sized in millimetres, checked against the bed"""
    bl_idname = "dots_bench.mold_export"
    bl_label = "Export Mold Pieces"
    bl_options = {'REGISTER'}

    filename_ext = ".3mf"
    filter_glob: StringProperty(default="*.3mf;*.stl", options={'HIDDEN'})
    file_format: EnumProperty(
        name="Format",
        items=[('3MF', "3MF (one file)", "All pieces in one file, in millimetres"),
               ('STL', "STL (file per piece)", "One STL per piece")],
        default='3MF')
    lay_flat: BoolProperty(name="Lay Flat", default=True,
                           description="Turn each piece onto its biggest flat face")

    @classmethod
    def poll(cls, context):
        return any(o.type == 'MESH' for o in context.selected_objects)

    def check(self, context):
        ext = ".3mf" if self.file_format == '3MF' else ".stl"
        changed = self.filename_ext != ext
        self.filename_ext = ext
        root, old = os.path.splitext(self.filepath)
        if old.lower() in (".3mf", ".stl") and old.lower() != ext:
            self.filepath = root + ext
            changed = True
        return changed or super().check(context)

    def execute(self, context):
        from ..split.export import _safe, printable_objects, world_triangles, write_3mf, write_stl
        s = settings(context)
        objects = [o for o in printable_objects(context.selected_objects)
                   if o.get(ROLE) not in ('DRAFT_MAP', 'PARTING_SURFACE', 'PARTING_PLANE')]
        if not objects:
            self.report({'ERROR'}, "Select the mold pieces to export")
            return {'CANCELLED'}
        parts, x = [], 0.0
        for obj in objects:
            verts, tris = world_triangles(context, obj, bu_to_mm(context))
            if not len(tris):
                continue
            if self.lay_flat:
                verts = lay_flat(verts, tris)
                width = verts[:, 0].max() - verts[:, 0].min()
                verts = verts + np.array((x + width * 0.5, 0.0, 0.0))
                x += width + 10.0
            parts.append((obj.name, verts, tris))
        if not parts:
            self.report({'ERROR'}, "The selected objects have no faces")
            return {'CANCELLED'}
        root, _ext = os.path.splitext(bpy.path.abspath(self.filepath))
        try:
            if self.file_format == '3MF':
                written = [root + ".3mf"]
                write_3mf(written[0], parts)
            else:
                written = []
                for name, verts, tris in parts:
                    path = root + ".stl" if len(parts) == 1 else "%s_%s.stl" % (root, _safe(name))
                    write_stl(path, verts, tris)
                    written.append(path)
        except OSError as e:
            self.report({'ERROR'}, "Couldn't write the file: %s" % e)
            return {'CANCELLED'}
        _fit, _wall, bed = printer(s)
        too_big = []
        for name, verts, _t in parts:
            size = verts.max(0) - verts.min(0)
            fits = all(a <= b for a, b in zip(size, bed)) if self.lay_flat else \
                all(a <= b for a, b in zip(sorted(size), sorted(bed)))
            if not fits:
                too_big.append("%s (%.0f x %.0f x %.0f)" % (name, *size))
        where = os.path.basename(written[0]) if len(written) == 1 else "%d files" % len(written)
        if too_big:
            self.report({'WARNING'}, "Wrote %s. Too big for the %s bed (%.0f x %.0f x %.0f): %s"
                        % (where, "resin" if s.printer == 'RESIN' else "FDM",
                           *bed, ", ".join(too_big)))
        else:
            self.report({'INFO'}, "Wrote %s: %d piece%s, all fit the bed" % (
                where, len(parts), "" if len(parts) == 1 else "s"))
        return {'FINISHED'}


classes = (DOTSBENCH_OT_mold_repair, DOTSBENCH_OT_mold_apply_scale,
           DOTSBENCH_OT_mold_check_draft, DOTSBENCH_OT_mold_clear_map,
           DOTSBENCH_OT_mold_best_direction, DOTSBENCH_OT_mold_air_traps,
           DOTSBENCH_OT_mold_clear_markers, DOTSBENCH_OT_mold_suggest_parting,
           DOTSBENCH_OT_mold_add_plane, DOTSBENCH_OT_mold_curved_parting,
           DOTSBENCH_OT_mold_amounts, DOTSBENCH_OT_mold_export)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
