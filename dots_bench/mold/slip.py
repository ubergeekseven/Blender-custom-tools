"""Plaster molds for slip casting.

The master stands upright with its opening (its flat top) up. A printed
spare sits on the top: a collar that tapers outwards, so the mold has a
reservoir of slip above the piece. A ledge where it meets the master marks
the line to trim the cast at. Plaster is poured round master and spare in
the printed walls and base of the silicone box:

* Drop-Out: a one-piece mold for cups, bowls and tapered pots. It's poured
  upside down: the spare stands on the base, plaster over the master.
* Two Part: split at a level parting with a printed board and natches
  (round keys), the spare coming up through the top half.

Plaster wants to be thick (25-40 mm) so it can soak up the slip's water.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import analysis, box, calc
from .settings import get_master, settings
from ..core.units import bu_to_mm, mm_to_bu

ROLE_NAME = 'SLIP_PIECE'
# Pottery plaster: 100 plaster to 70 water by weight; the slurry's density.
PLASTER = (1.65, 100.0, 70.0)


def top_outline(m, cell, tol):
    """Outline (world XY, anticlockwise) of the master's flat top: the nodes
    where a ray from above lands within ``tol`` of the top."""
    top = float(m.hi[2])
    lo, hi = m.lo[:2] - 2 * cell, m.hi[:2] + 2 * cell
    nx = int(math.ceil((hi[0] - lo[0]) / cell)) + 1
    ny = int(math.ceil((hi[1] - lo[1]) / cell)) + 1
    mask = np.zeros((nx, ny), dtype=bool)
    down = Vector((0.0, 0.0, -1.0))
    for i in range(nx):
        for j in range(ny):
            hit = m.bvh.ray_cast(Vector((lo[0] + i * cell, lo[1] + j * cell, top + 1.0)),
                                 down)[0]
            mask[i, j] = hit is not None and hit.z >= top - tol
    if mask.sum() < 3:
        return None, top
    return box.Footprint.from_mask(mask, lo[0], lo[1], cell), top


def loft_bmesh(bottom, z0, top, z1):
    """Closed solid between two outlines with the same number of points."""
    bm = bmesh.new()
    a = [bm.verts.new((x, y, z0)) for x, y in bottom]
    b = [bm.verts.new((x, y, z1)) for x, y in top]
    bm.faces.new(list(reversed(a)))
    bm.faces.new(b)
    n = len(a)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def spare_bmesh(m, s, k):
    """The spare: the master's top outline (grown by the ledge), tapering
    out as it rises."""
    cell = max(m.size / 150.0, 0.25 * k)
    foot, top = top_outline(m, cell, max(0.5 * k, m.size / 300.0))
    if foot is None:
        raise ValueError("The master has no flat top for the spare: the opening of a "
                         "slip-cast piece must be a flat face at the top")
    loop = foot.loop(s.spare_ledge * k + cell * 0.5)
    if loop is None:
        raise ValueError("Couldn't trace the master's top")
    p = np.asarray(loop)
    centre = p.mean(0)
    across = 2.0 * math.sqrt(abs(box.loop_area(loop)) / math.pi)
    h = s.spare_h * k
    grow = 1.0 + 2.0 * h * math.tan(s.spare_taper) / max(across, 1e-9)
    upper = centre + (p - centre) * grow
    return loft_bmesh(loop, top, [tuple(q) for q in upper], top + h), top + h


def build_slip(context, master, s):
    """Spare and plaster box round ``master``. Returns the box's result with
    the spare added to its pieces."""
    from .ops import ROLE, plan_collection, remove_plan_objects
    from ..core.geometry import apply_booleans
    k = mm_to_bu(context)
    m = analysis.Master(context, master)
    if not len(m.tris):
        raise ValueError("The master has no faces")
    sb, spare_top = spare_bmesh(m, s, k)
    remove_plan_objects(master, ROLE_NAME)
    coll = plan_collection(master)
    spare = box._object(context, "%s Spare" % master.name, sb, coll)
    # What the plaster goes round: the master and its spare, as one.
    dg = context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(master.evaluated_get(dg))
    me.transform(master.matrix_world)
    shape = bpy.data.objects.new("slip shape", me)
    context.scene.collection.objects.link(shape)
    try:
        box._cut(context, shape, [('UNION', spare)], 'MANIFOLD')
        if s.slip_type == 'DROP_OUT':
            # Poured upside down: turn the shape over about its middle, build
            # the open box, and turn the pieces back.
            centre = Vector(((m.lo + m.hi) * 0.5).tolist())
            centre.z = (float(m.lo[2]) + spare_top) * 0.5
            flip = Matrix.Translation(centre) @ Matrix.Rotation(math.pi, 4, 'X') @ \
                Matrix.Translation(-centre)
            shape.data.transform(flip)
            shape.data.update()
            result = box.build_box(context, master, s, shape=shape, wall=s.plaster_wall,
                                   box_type='OPEN', spout=False, role=ROLE_NAME,
                                   label="Plaster")
            for obj in result.pieces:
                obj.data.transform(flip)   # a turn, so the faces still point out
                obj.data.update()
        else:
            result = box.build_box(context, master, s, shape=shape, wall=s.plaster_wall,
                                   box_type='TWO_PART', top=spare_top,
                                   key_size=s.natch_size, spout=False, role=ROLE_NAME,
                                   label="Plaster")
    except Exception:
        box._remove(spare)
        raise
    finally:
        box._remove(shape)
    spare[ROLE] = ROLE_NAME
    spare[box.PART] = 'SPARE'
    result.pieces.append(spare)
    result.trim = float(m.hi[2])
    return result


def plaster_needs(s, volume_mm3):
    density, a, b = PLASTER
    return calc.needs(volume_mm3, density, a, b, 'WEIGHT', s.waste)


class DOTSBENCH_OT_mold_build_slip(box._MasterOp, bpy.types.Operator):
    """Make the pieces for a plaster slip-casting mold: a spare on the
    master's top, and printed walls and base (and for two parts a parting
    board with natches) to pour the plaster in"""
    bl_idname = "dots_bench.mold_build_slip"
    bl_label = "Build Plaster Mold"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import preflight
        s = settings(context)
        master = get_master(context)
        if any("watertight" in p for p in preflight(context, master)):
            self.report({'ERROR'}, "The master isn't watertight: Clean Up or Rebuild Solid "
                        "first")
            return {'CANCELLED'}
        try:
            result = build_slip(context, master, s)
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        to_mm3 = bu_to_mm(context) ** 3
        s.slip_plaster = result.silicone * to_mm3
        s.slip_first = result.first_half * to_mm3 if result.first_half >= 0 else -1.0
        s.slip_for = master.name
        for o in context.selected_objects:
            o.select_set(False)
        for o in result.pieces:
            o.select_set(True)
        need = plaster_needs(s, s.slip_plaster)
        notes = [n for n in result.notes if "Board" not in n]
        self.report({'WARNING'} if notes else {'INFO'},
                    "%d pieces. Plaster: %.0f g and water %.0f g%s" % (
                        len(result.pieces), need['a'], need['b'],
                        "".join(". " + n for n in notes)))
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_slip(box._MasterOp, bpy.types.Operator):
    """Remove the plaster mold pieces"""
    bl_idname = "dots_bench.mold_clear_slip"
    bl_label = "Clear Plaster Mold"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import remove_plan_objects
        remove_plan_objects(get_master(context), ROLE_NAME)
        settings(context).slip_for = ""
        return {'FINISHED'}


def slip_pieces(master):
    from .ops import plan_objects
    return plan_objects(master, ROLE_NAME)


classes = (DOTSBENCH_OT_mold_build_slip, DOTSBENCH_OT_mold_clear_slip)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
