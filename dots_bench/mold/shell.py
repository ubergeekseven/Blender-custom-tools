"""Silicone skin in a hard printed shell (a mother mold).

The shell's inside is the master grown by the skin thickness; its outside is
that plus the printed wall, with ribs for stiffness instead of a solid
block. It splits in two along the parting, with flanges that bolt together
(nut traps underneath). Pockets in the inside form lugs on the skin, which
lock it into the shell.

Two ways to make the skin:

* Poured: the shell closes round the master, which hangs from a printed
  stem through the top (later the cast's pour channel). Silicone goes in
  through a pour hole; vents let the air out of the high points.
* Brushed: brush the skin on the master, then press the shell halves on
  over the last, thickened coat, which fills the lug pockets.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from .flow import marker_points
from . import analysis, box, build, calc, parting
from .settings import get_master, printer, settings
from ..core.units import bu_to_mm, mm_to_bu

PART = box.PART   # SHELL_TOP, SHELL_BOTTOM, STEM
# Metric bolt: (thread diameter, nut across flats, nut height), mm.
BOLTS = {'M3': (3.0, 5.5, 2.4), 'M4': (4.0, 7.0, 3.2), 'M5': (5.0, 8.0, 4.0),
         'M6': (6.0, 10.0, 5.0)}


class ShellResult:
    def __init__(self):
        self.pieces = []
        self.skin = 0.0      # silicone, world units cubed
        self.locks = 0.0     # share of the master the shell locks on
        self.notes = []


def _cylinder(bm, x, y, z0, z1, r, segments=24):
    r = r / math.cos(math.pi / segments)
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=r, radius2=r,
                          depth=z1 - z0,
                          matrix=Matrix.Translation((x, y, (z0 + z1) * 0.5)))


def _shifted(surface, by):
    return parting.PartingSurface(surface.axis, surface.origin, surface.cell,
                                  surface.values + by)


def _spread(points, count, start=None):
    """Indices of ``count`` of ``points`` spread as far apart as possible."""
    if count <= 0 or not len(points):
        return []
    first = int(np.argmax(((points - points.mean(0)) ** 2).sum(1))) if start is None else start
    chosen = [first]
    near = ((points - points[first]) ** 2).sum(1)
    while len(chosen) < min(count, len(points)):
        k = int(np.argmax(near))
        if near[k] <= 0:
            break
        chosen.append(k)
        near = np.minimum(near, ((points - points[k]) ** 2).sum(1))
    return chosen


def build_shell(context, master, s):
    """Make the shell halves (and, for a poured skin, the stem) round
    ``master``. Pieces go in the master's plan collection."""
    from .ops import ROLE, plan_collection, plan_objects, remove_plan_objects
    if not build.can_offset():
        raise RuntimeError("Needs Blender 5.1 or newer")
    k = mm_to_bu(context)
    fit = printer(s)[0] * k
    skin, T, R = s.skin * k, s.box_shell * k, s.rib_height * k
    fw = s.flange_w * k
    bolt_d, nut_af, nut_h = (v * k for v in BOLTS[s.bolt_size])
    ft = max(s.flange_t * k, nut_h + 1.5 * k)   # flange thickness each side
    poured = s.skin_method == 'POURED'
    m = analysis.Master(context, master)
    if not len(m.tris):
        raise ValueError("The master has no faces")
    kind, where, pname = box.find_parting(context, master, m)
    if kind == 'CURVED':
        surface = where
        height = lambda x, y: surface.at(Vector((x, y, 0.0)))
    else:
        surface = None
        height = lambda x, y: float(where)

    result = ShellResult()
    remove_plan_objects(master, 'SHELL_PIECE')
    coll = plan_collection(master)
    temp = []
    big = m.size + skin + T + R + fw + 50.0 * k
    low, high = float(m.lo[2]) - big, float(m.hi[2]) + big

    def cut(obj, steps):
        box._cut(context, obj, steps, 'MANIFOLD')

    def tool(name, data):
        if isinstance(data, bpy.types.Mesh):
            obj = bpy.data.objects.new(name, data)
            context.scene.collection.objects.link(obj)
        else:
            obj = box._object(context, name, data)
        obj.hide_viewport = obj.hide_render = True
        temp.append(obj)
        return obj

    def piece(name, data, part):
        if isinstance(data, bpy.types.Mesh):
            obj = bpy.data.objects.new(name, data)
            coll.objects.link(obj)
        else:
            obj = box._object(context, name, data, coll)
        obj[ROLE] = 'SHELL_PIECE'
        obj[PART] = part
        result.pieces.append(obj)
        return obj

    try:
        voxel = max(min(skin, T) / 3.0, m.size / 300.0, 1e-4)
        inner = tool("inner", build.offset_mesh(context, master, skin, voxel, 0.0))
        outer = build.offset_mesh(context, master, skin + T, voxel, 0.0)
        result.skin = max(calc.mesh_volume(inner.data) - calc.world_volume(context, master), 0)
        m1 = analysis.Master(context, inner)

        # Flange: a plate round the parting, out to the flange width.
        cell = max(min(fw / 4.0, m.size / 100.0), m.size / 400.0, 1e-4)
        foot = box.Footprint(m, cell, skin + T + fw + cell)
        rim = foot.loop(skin + T + fw)
        if rim is None:
            raise ValueError("Couldn't trace the master's outline")
        if surface is not None:
            r = np.asarray(rim)
            us, vs = surface.origin
            nu, nv = surface.values.shape
            if (r[:, 0].min() < us or r[:, 1].min() < vs or
                    r[:, 0].max() > us + (nu - 1) * surface.cell or
                    r[:, 1].max() > vs + (nv - 1) * surface.cell):
                raise ValueError("The shell is wider than the curved parting: make the "
                                 "curved parting again")
            z_lo = float(surface.values.min()) - ft - k
            z_hi = float(surface.values.max()) + ft + k
            flange = tool("flange", box.prism_bmesh(rim, z_lo, z_hi))
            cut(flange, [
                ('INTERSECT', tool("under", _shifted(surface, ft).solid_mesh("u", low))),
                ('INTERSECT', tool("over", _shifted(surface, -ft).solid_mesh("o", high)))])
            above = tool("above", surface.solid_mesh("above", high))
        else:
            p = float(where)
            flange = tool("flange", box.prism_bmesh(rim, p - ft, p + ft))
            from ..core.geometry import halfspace_mesh
            above = tool("above", halfspace_mesh("above", big))
            c = (m.lo + m.hi) * 0.5
            above.location = (float(c[0]), float(c[1]), p)

        # Ribs: fins standing out of the shell on a grid, for stiffness.
        ribs = []
        if R > 0:
            reach = tool("reach", build.offset_mesh(context, master, skin + T + R, voxel, 0.0))
            step = max(s.rib_spacing * k, T * 4)
            lo, hi = m.lo - big * 0.5, m.hi + big * 0.5
            for axis in (0, 1):
                bm = bmesh.new()
                centre = (m.lo[axis] + m.hi[axis]) * 0.5
                n = int((m.hi[axis] - m.lo[axis]) * 0.5 / step) + 1
                for i in range(-n, n + 1):
                    at = centre + i * step
                    a, b = list(lo), list(hi)
                    a[axis], b[axis] = at - T * 0.5, at + T * 0.5
                    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(
                        [(x + y) * 0.5 for x, y in zip(a, b)]) @ Matrix.Diagonal(
                        [y - x for x, y in zip(a, b)] + [1.0]))
                ribs.append(tool("ribs", bm))
            # One grid, trimmed once: two trimmed sets would share faces.
            cut(ribs[0], [('UNION', ribs[1]), ('INTERSECT', reach)])
            ribs = ribs[:1]

        # Lugs: shallow round pockets in the inside of the shell.
        r_lug = s.lug_size * 0.5 * k
        depth = min(r_lug, T - 1.0 * k) if T > 1.0 * k else T * 0.5
        clear = r_lug + ft + 1.0 * k
        pts, nrm = m1.co, m1.vertex_normals
        keep = np.array([abs(z - height(x, y)) > clear for x, y, z in pts])
        lugs = None
        if s.lug_count > 0 and keep.any():
            idx = np.nonzero(keep)[0]
            if len(idx) > 4000:
                idx = idx[np.linspace(0, len(idx) - 1, 4000).astype(int)]
            lb = bmesh.new()
            for i in _spread(pts[idx], s.lug_count):
                c = pts[idx[i]] + nrm[idx[i]] * (depth - r_lug)
                bmesh.ops.create_uvsphere(lb, u_segments=20, v_segments=10, radius=r_lug,
                                          matrix=Matrix.Translation(Vector(c)))
            lugs = tool("lugs", lb)

        # Holes: the stem the master hangs from, the pour hole and vents.
        holes, stem_at = None, None
        top_z = float(m.hi[2]) + skin + T + R + 20.0 * k
        if poured:
            hb = bmesh.new()
            stem_r = s.spout_d * 0.5 * k
            pour_r = s.skin_pour_d * 0.5 * k
            vent_r = s.vent_d * 0.5 * k
            up = Vector((0.0, 0.0, 1.0))
            traps = marker_points(master)   # your pour point first
            if not traps:
                traps = sorted((Vector(p) for p in analysis.air_traps(m, up, s.trap_radius * k)),
                               key=lambda t: -t.z)
            traps = [t for t in traps
                     if t.z > height(t.x, t.y) + clear and
                     m.bvh.ray_cast(t + up * (m.size * 1e-4 + 1e-6), up)[0] is None]
            if not traps:
                raise ValueError("No high point above the parting to hang the master from: "
                                 "move the parting down")
            stem_at = traps[0]
            sb = bmesh.new()
            z0 = stem_at.z - 2.0 * k
            bmesh.ops.create_cone(sb, cap_ends=True, segments=32, radius1=stem_r,
                                  radius2=stem_r, depth=top_z - z0,
                                  matrix=Matrix.Translation((stem_at.x, stem_at.y,
                                                             (top_z + z0) * 0.5)))
            stem = piece("%s Stem" % master.name, sb, 'STEM')
            cut(stem, [('DIFFERENCE', master)])
            _cylinder(hb, stem_at.x, stem_at.y, stem_at.z, top_z + k, stem_r + fit, 32)
            # Silicone goes in at the gap's highest point beside the stem, and
            # vents let the air out of the others.
            gap_traps = analysis.air_traps(m1, up, max(s.trap_radius * k, pour_r * 2))
            free = []
            for t in gap_traps:
                t = Vector(t)
                if t.z <= height(t.x, t.y) + clear:
                    continue
                if m1.bvh.ray_cast(t + up * (m1.size * 1e-4 + 1e-6), up)[0] is not None:
                    continue
                free.append(t)
            beside = stem_r + fit + pour_r + 2.0 * k
            pour = next((t for t in free if (t.xy - stem_at.xy).length > beside), None)
            if pour is None or pour.z < stem_at.z - skin:
                pour = stem_at + Vector((beside, 0.0, 0.0))
                hit = m1.bvh.ray_cast(Vector((pour.x, pour.y, top_z)), -up)[0]
                pour = hit if hit is not None else Vector((pour.x, pour.y, stem_at.z + skin))
            _cylinder(hb, pour.x, pour.y, pour.z - k, top_z + k, pour_r)
            vents = 0
            for t in free:
                if (t.xy - stem_at.xy).length < stem_r + vent_r + 1.0 * k or \
                        (t.xy - pour.xy).length < pour_r + vent_r + 1.0 * k:
                    continue
                _cylinder(hb, t.x, t.y, t.z - k, top_z + k, vent_r, 12)
                vents += 1
            holes = tool("holes", hb)
            result.notes.append("pour hole and %d vent%s" % (vents, "" if vents == 1 else "s"))

        # Bolts through the flanges, nuts trapped under the lower one.
        bolts = nuts = None
        spots = foot.spots(skin + T + fw * 0.5, s.bolt_count, skin + T + nut_af * 0.6)
        if spots:
            bb, nb = bmesh.new(), bmesh.new()
            across = nut_af / math.cos(math.pi / 6) + 2 * fit
            from ..core.geometry import hex_pin_bmesh
            for x, y in spots:
                h = height(x, y)
                _cylinder(bb, x, y, h - ft - k, h + ft + k, bolt_d * 0.5 + 0.2 * k + fit, 20)
                nut = hex_pin_bmesh(across, nut_h + k + fit, 0.0)
                nut.transform(Matrix.Translation((x, y, h - ft - k)))
                me = bpy.data.meshes.new("nut")
                nut.to_mesh(me)
                nut.free()
                nb.from_mesh(me)
                bpy.data.meshes.remove(me)
            bolts, nuts = tool("bolts", bb), tool("nuts", nb)
        if len(spots) < s.bolt_count:
            result.notes.append("room for %d of %d bolts" % (len(spots), s.bolt_count))

        # The shell, then its two halves.
        shell = tool("shell", outer)
        cut(shell, [('UNION', flange)] + [('UNION', r) for r in ribs] +
                 [('DIFFERENCE', inner), ('DIFFERENCE', lugs), ('DIFFERENCE', holes),
                  ('DIFFERENCE', bolts)])
        top = piece("%s Shell Top" % master.name, shell.data.copy(), 'SHELL_TOP')
        bottom = piece("%s Shell Bottom" % master.name, shell.data.copy(), 'SHELL_BOTTOM')
        cut(top, [('INTERSECT', above)])
        cut(bottom, [('DIFFERENCE', above), ('DIFFERENCE', nuts)])
        for half in (top, bottom):
            if not half.data.polygons:
                raise ValueError("The parting misses the shell: put it across the master")
        classes = analysis.classify(m, 'TWO', (0.0, 0.0, 1.0), 0.0)
        result.locks = analysis.undercut_report(m, classes)[1]
        result.notes.insert(0, "parting at %s" % (pname or "the widest outline"))
    except Exception:
        for obj in result.pieces:
            box._remove(obj)
        raise
    finally:
        for obj in temp:
            box._remove(obj)
    return result


class DOTSBENCH_OT_mold_build_shell(box._MasterOp, bpy.types.Operator):
    """Make a hard printed shell for a silicone skin: two halves that bolt
    together along the parting, with lugs that hold the skin, and for a
    poured skin the stem the master hangs from"""
    bl_idname = "dots_bench.mold_build_shell"
    bl_label = "Build Shell"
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
            result = build_shell(context, master, s)
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        s.shell_skin = result.skin * bu_to_mm(context) ** 3
        s.shell_for = master.name
        for o in context.selected_objects:
            o.select_set(False)
        for o in result.pieces:
            o.select_set(True)
        need = calc.mold_needs(s, s.shell_skin)
        msg = "%d pieces, %s. Skin: %.0f ml (%.0f g)" % (
            len(result.pieces), ", ".join(result.notes), need['ml'], need['g'])
        level = {'INFO'}
        if result.locks > 0.02:
            msg += ". The shell grips %.0f%% of the master: the skin must flex" \
                   " that much to come out" % (result.locks * 100)
            level = {'WARNING'}
        if any("room for" in n for n in result.notes):
            level = {'WARNING'}
        self.report(level, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_shell(box._MasterOp, bpy.types.Operator):
    """Remove the shell pieces"""
    bl_idname = "dots_bench.mold_clear_shell"
    bl_label = "Clear Shell"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import remove_plan_objects
        remove_plan_objects(get_master(context), 'SHELL_PIECE')
        settings(context).shell_for = ""
        return {'FINISHED'}


def shell_pieces(master):
    from .ops import plan_objects
    return plan_objects(master, 'SHELL_PIECE')


classes = (DOTSBENCH_OT_mold_build_shell, DOTSBENCH_OT_mold_clear_shell)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
