"""Engrave a label and number on each printed mold piece, so the pieces of
a big mold go back together the right way.

A label goes on a flat patch of a piece's outside: never on a face that
touches the silicone, skin, plaster or cast (it would print into them). The
patch has to hold the whole label; if none does, the label is tried smaller,
then the piece is skipped and named in the report.
"""

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import box
from .settings import get_master, settings
from ..core.units import mm_to_bu

LABEL_KEY = "dots_bench_label"
PIECE_ROLES = ('BOX_PIECE', 'SHELL_PIECE', 'PRINTED_PIECE', 'SLIP_PIECE')


def contact(s, role, k):
    """How far from the master the liquid reaches next to a piece of
    ``role``: faces closer than this (plus half a wall) touch it."""
    return {'BOX_PIECE': s.box_wall, 'SLIP_PIECE': s.plaster_wall,
            'SHELL_PIECE': s.skin, 'PRINTED_PIECE': 0.0}.get(role, 0.0) * k


def _world_bvh(obj):
    me = obj.data
    mw = obj.matrix_world
    verts = [mw @ v.co for v in me.vertices]
    polys = [tuple(p.vertices) for p in me.polygons]
    return BVHTree.FromPolygons(verts, polys), verts


def _master_bvh(context, master):
    dg = context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(master.evaluated_get(dg))
    me.transform(master.matrix_world)
    bvh = BVHTree.FromPolygons([v.co.copy() for v in me.vertices],
                               [tuple(p.vertices) for p in me.polygons])
    bpy.data.meshes.remove(me)
    return bvh


def _assembly_bvh(context, master):
    """The master and all its mold pieces, as they sit together."""
    from .ops import ROLE, plan_objects
    dg = context.evaluated_depsgraph_get()
    verts, polys = [], []
    for o in [master] + [o for o in plan_objects(master) if o.get(ROLE) in PIECE_ROLES]:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        me.transform(o.matrix_world)
        base = len(verts)
        verts.extend(v.co.copy() for v in me.vertices)
        polys.extend(tuple(base + i for i in p.vertices) for p in me.polygons)
        bpy.data.meshes.remove(me)
    return BVHTree.FromPolygons(verts, polys)


def text_mesh(text, size, depth):
    """A closed mesh of ``text``, centred on its origin, ``size`` tall in
    local Y, from -depth to +depth in Z."""
    cu = bpy.data.curves.new("label", type='FONT')
    cu.body = text
    cu.size = size
    cu.extrude = depth
    cu.align_x, cu.align_y = 'CENTER', 'CENTER'
    obj = bpy.data.objects.new("label", cu)
    bpy.context.scene.collection.objects.link(obj)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    bpy.data.objects.remove(obj)
    bpy.data.curves.remove(cu)
    if not me.vertices:
        bpy.data.meshes.remove(me)
        return None
    co = np.array([v.co[:] for v in me.vertices])
    mid = (co.min(0) + co.max(0)) * 0.5
    me.transform(Matrix.Translation((-mid[0], -mid[1], 0.0)))
    return me


def frame(n):
    """(right, up) on a face whose outward normal is ``n``: up is as near
    world up as the face allows."""
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.9 else Vector((0.0, 1.0, 0.0))
    up = (ref - n * ref.dot(n)).normalized()
    right = up.cross(n).normalized()
    return right, up


SIDEWAYS = (Vector((1.0, 0.0, 0.0)), Vector((-1.0, 0.0, 0.0)),
            Vector((0.0, 1.0, 0.0)), Vector((0.0, -1.0, 0.0)))


def enclosed(assembly, p):
    """Is ``p`` walled in on every side by the mold, where the liquid goes?"""
    return all(assembly.ray_cast(p, d)[0] is not None for d in SIDEWAYS)


def find_spot(bvh, master_bvh, assembly, keep_off, n, centre, width, height, depth):
    """True if the label fits flat on the piece at ``centre``, facing
    ``n``, clear of the liquid."""
    right, up = frame(n)
    lift = depth * 4.0
    tol = depth * 0.5
    for a in np.linspace(-0.5, 0.5, 5):
        for b in np.linspace(-0.5, 0.5, 3):
            q = centre + right * (a * width) + up * (b * height)
            hit = bvh.ray_cast(q + n * lift, -n)
            if hit[0] is None or abs(hit[3] - lift) > tol or Vector(hit[1]).dot(n) < 0.98:
                return False
            near = master_bvh.find_nearest(hit[0])
            if near[0] is not None and near[3] < keep_off:
                return False
            if enclosed(assembly, Vector(hit[0]) + n * depth * 2.0):
                return False
    return True


def candidates(obj, limit_groups=15, per_group=25):
    """(normal, centre) to try, biggest flat areas first."""
    me = obj.data
    mw = obj.matrix_world
    rot = mw.to_3x3().inverted().transposed()
    groups = {}
    for p in me.polygons:
        n = (rot @ p.normal).normalized()
        key = tuple(np.round(np.array(n[:]) / 0.05).astype(int))
        g = groups.setdefault(key, [0.0, Vector(), []])
        g[0] += p.area
        g[1] += n * p.area
        g[2].append((p.area, mw @ p.center))
    out = []
    for area, nsum, faces in sorted(groups.values(), key=lambda g: -g[0])[:limit_groups]:
        n = nsum.normalized()
        faces.sort(key=lambda f: -f[0])
        tot = sum(f[0] for f in faces) or 1.0
        out.append((n, sum((f[1] * f[0] for f in faces), Vector()) / tot))
        out.extend((n, c) for _a, c in faces[:per_group])
    return out


def label_piece(context, obj, text, s, master_bvh, assembly, keep_off, k):
    """Engrave ``text`` on ``obj``. Returns the text height used (mm) or 0."""
    from .ops import ROLE
    bvh, _verts = _world_bvh(obj)
    depth = s.label_depth * k
    for scale in (1.0, 0.75, 0.5):
        size = s.label_size * k * scale
        me = text_mesh(text, size, depth)
        if me is None:
            return 0.0
        co = np.array([v.co[:] for v in me.vertices])
        width = float(co[:, 0].max() - co[:, 0].min()) + 2.0 * k
        height = float(co[:, 1].max() - co[:, 1].min()) + 2.0 * k
        for n, centre in candidates(obj):
            if not find_spot(bvh, master_bvh, assembly, keep_off, n, centre, width, height,
                             depth):
                continue
            right, up = frame(n)
            m = Matrix((right, up, n)).transposed().to_4x4()
            m.translation = centre
            me.transform(m)
            cutter = bpy.data.objects.new("label cutter", me)
            context.scene.collection.objects.link(cutter)
            cutter.hide_render = True
            before = len(obj.data.vertices)
            try:
                # Letters' outlines can touch, so the exact solver.
                box._cut(context, obj, [('DIFFERENCE', cutter)], 'EXACT')
            finally:
                box._remove(cutter)
            if len(obj.data.vertices) == before:
                return 0.0
            obj[LABEL_KEY] = text
            return s.label_size * scale
        bpy.data.meshes.remove(me)
    return 0.0


def pieces_to_label(context, master):
    from .ops import ROLE, plan_objects
    mine = [o for o in plan_objects(master) if o.get(ROLE) in PIECE_ROLES]
    chosen = [o for o in mine if o.select_get()]
    return sorted(chosen or mine, key=lambda o: o.name)


class DOTSBENCH_OT_mold_label_pieces(bpy.types.Operator):
    """Engrave the label and a number on the outside of each mold piece
    (the selected ones, or all of the master's), so they go back together
    the right way"""
    bl_idname = "dots_bench.mold_label_pieces"
    bl_label = "Label Pieces"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        master = get_master(context)
        if master is None or context.mode != 'OBJECT':
            cls.poll_message_set("Select the master, or set it in the Mold panel")
            return False
        return True

    def execute(self, context):
        from .ops import ROLE
        s = settings(context)
        master = get_master(context)
        pieces = pieces_to_label(context, master)
        if not pieces:
            self.report({'ERROR'}, "Build the mold pieces first")
            return {'CANCELLED'}
        k = mm_to_bu(context)
        name = (s.label_text or master.name).strip()[:16]
        mb = _master_bvh(context, master)
        assembly = _assembly_bvh(context, master)
        done, skipped, again, smaller = 0, [], 0, 0
        for i, obj in enumerate(pieces, 1):
            if obj.get(LABEL_KEY):
                again += 1
                continue
            keep_off = contact(s, obj.get(ROLE), k) + s.box_shell * k * 0.5
            used = label_piece(context, obj, "%s %d" % (name, i), s, mb, assembly, keep_off, k)
            assembly = _assembly_bvh(context, master)
            if used:
                done += 1
                smaller += used < s.label_size
            else:
                skipped.append(obj.name)
        msg = "Labelled %d piece%s" % (done, "" if done == 1 else "s")
        if smaller:
            msg += " (%d smaller, to fit)" % smaller
        if again:
            msg += "; %d already labelled" % again
        if skipped:
            msg += "; no room on %s" % ", ".join(skipped)
        self.report({'WARNING'} if skipped else {'INFO'}, msg)
        return {'FINISHED'}


classes = (DOTSBENCH_OT_mold_label_pieces,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
