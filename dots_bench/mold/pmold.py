"""Printed molds that concrete or plaster is poured straight into.

The mold is a printed wall of even thickness round the master (stiffened by
ribs), split into pieces along every parting: the flat parting planes in
any direction, and the curved parting. Each parting gets a flange with
bolts (nuts trapped underneath) and round keys that line the pieces up. The
pieces come apart and are used again.

Every piece is checked: it must pull straight off the cast (away from its
partings) with the draft you set. Pieces that can't are named.

Pouring: either the mold is open at the top (the master's top is the face
poured into: stepping stones, planters) or closed, with a funnel at the
highest point and vents at the other air traps.

Cores: for hollow casts like planters, a core fills the inside. It can be
found from the opening at the top, or be an object you model. It bolts to
a flange round the top with arms, so it can't float up in the wet mix.
"""

import math
from types import SimpleNamespace

import bmesh
import bpy
import numpy as np
from bpy.props import EnumProperty
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from .flow import marker_points
from . import analysis, box, build, calc, parting
from .settings import get_master, printer, settings
from .box import plane_normal
from .shell import BOLTS, _cylinder
from ..core.units import bu_to_mm, mm_to_bu

PART = box.PART   # MOLD_PIECE, CORE
ROLE_NAME = 'PRINTED_PIECE'
SIDES = "dots_bench_mold_sides"
Z = Vector((0.0, 0.0, 1.0))


# --------------------------------------------------------------------------
# Partings
# --------------------------------------------------------------------------

class Parting:
    """A flat plane (origin, normal) or the curved parting (along Z). Works in
    a local frame where the parting's normal is +Z."""

    def __init__(self, name, origin=None, normal=None, surface=None):
        self.name, self.surface = name, surface
        if surface is not None:
            self.o, self.n, self.R = Vector(), Z.copy(), Matrix.Identity(3)
        else:
            self.o, self.n = Vector(origin), Vector(normal).normalized()
            self.R = self.n.rotation_difference(Z).to_matrix()
        self.world = Matrix.Translation(self.o) @ self.R.inverted().to_4x4()

    def local(self, p):
        return self.R @ (Vector(p) - self.o)

    def height(self, x, y):
        return self.surface.at(Vector((x, y, 0.0))) if self.surface is not None else 0.0

    def side(self, p):
        q = self.local(p)
        return q.z - self.height(q.x, q.y)

    def to_world(self, bm):
        bm.transform(self.world)
        return bm

    def local_master(self, m):
        """The master's points in this frame, for outlines and bolt spots."""
        R, o = np.array(self.R), np.array(self.o)
        co = (m.co - o) @ R.T
        centers = (m.centers - o) @ R.T
        bvh = BVHTree.FromPolygons([Vector(p) for p in co], m.tris.tolist())
        return SimpleNamespace(co=co, centers=centers, bvh=bvh, lo=co.min(0), hi=co.max(0),
                               size=m.size)


def partings(context, master, m):
    """Every parting of the master: level or tilted planes and the curved
    surface (along Z)."""
    from .ops import plan_objects
    out = []
    for obj in plan_objects(master, 'PARTING_SURFACE'):
        info = obj.get(parting.GRID_KEY)
        if info is not None and int(info[0]) == 2:
            surface = parting.from_object(obj)
            if surface is not None:
                out.append(Parting(obj.name, surface=surface))
    for obj in plan_objects(master, 'PARTING_PLANE'):
        n = plane_normal(obj)
        if n.length > 0:
            out.append(Parting(obj.name, obj.matrix_world.translation, n))
    return out


# --------------------------------------------------------------------------
# Release check
# --------------------------------------------------------------------------

def piece_release(m, faces, pull, min_draft):
    """(locks, drags) as shares of the area of ``faces`` (a mask over the
    master's triangles) when the piece moves along ``pull``."""
    area = float(m.areas[faces].sum())
    if area <= 0:
        return 0.0, 0.0
    p = np.asarray(pull, float)
    facing = m.normals @ p
    s = math.sin(min_draft)
    drag = faces & (np.abs(facing) < s)
    lock = faces & (facing <= -s)
    eps = m.size * 1e-6 + 1e-6
    for i in np.nonzero(faces & (facing >= s))[0]:
        if m.bvh.ray_cast(Vector(m.centers[i] + m.normals[i] * eps), Vector(p))[0] is not None:
            lock[i] = True
    return float(m.areas[lock].sum()) / area, float(m.areas[drag].sum()) / area


# --------------------------------------------------------------------------
# The mold
# --------------------------------------------------------------------------

class MoldResult:
    def __init__(self):
        self.pieces = []
        self.notes = []
        self.problems = []     # pieces that don't release, or don't fit
        self.cast = 0.0        # world units cubed


def auto_core_loop(m, cell, top, tol):
    """Outline (world XY) of the opening at the top of a hollow master: the
    nodes where a ray from above reaches down inside it, closed in by the
    master all round. None if there's no opening."""
    lo, hi = m.lo[:2] - 2 * cell, m.hi[:2] + 2 * cell
    nx = int(math.ceil((hi[0] - lo[0]) / cell)) + 1
    ny = int(math.ceil((hi[1] - lo[1]) / cell)) + 1
    xs, ys = lo[0] + np.arange(nx) * cell, lo[1] + np.arange(ny) * cell
    state = np.zeros((nx, ny), dtype=np.int8)   # 0 miss, 1 rim, 2 inside
    down = Vector((0.0, 0.0, -1.0))
    for i in range(nx):
        for j in range(ny):
            hit = m.bvh.ray_cast(Vector((xs[i], ys[j], top + 1.0)), down)[0]
            if hit is not None:
                state[i, j] = 2 if hit.z < top - tol else 1
    # Inside nodes that can't reach a miss without crossing the rim.
    outside = state == 0
    stack = list(zip(*np.nonzero(outside)))
    while stack:
        i, j = stack.pop()
        for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if 0 <= a < nx and 0 <= b < ny and state[a, b] == 2 and not outside[a, b]:
                outside[a, b] = True
                stack.append((a, b))
    hole = (state == 2) & ~outside
    if hole.sum() < 4:
        return None
    foot = box.Footprint.from_mask(hole, lo[0], lo[1], cell)
    return foot.loop(cell * 1.5)


def keep_biggest_part(obj):
    """Drop all but the biggest loose part of ``obj``'s mesh."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    parts, seen = [], set()
    for f in bm.faces:
        if f.index in seen:
            continue
        group, stack = [], [f]
        seen.add(f.index)
        while stack:
            g = stack.pop()
            group.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
        parts.append(group)
    if len(parts) > 1:
        def volume(group):
            return abs(sum(f.calc_center_median().dot(f.normal) * f.calc_area()
                           for f in group)) / 3.0
        keep = set(f.index for f in max(parts, key=volume))
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep],
                         context='FACES')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        bm.to_mesh(obj.data)
    bm.free()


def build_printed(context, master, s):
    from .ops import ROLE, plan_collection, plan_objects, remove_plan_objects
    if not build.can_offset():
        raise RuntimeError("Needs Blender 5.1 or newer")
    k = mm_to_bu(context)
    fit = printer(s)[0] * k
    T, R, fw = s.box_shell * k, s.rib_height * k, s.flange_w * k
    bolt_d, nut_af, nut_h = (v * k for v in BOLTS[s.bolt_size])
    ft = max(s.flange_t * k, nut_h + 1.5 * k)
    open_top = s.pm_pour == 'OPEN_TOP'
    m = analysis.Master(context, master)
    if not len(m.tris):
        raise ValueError("The master has no faces")
    parts = partings(context, master, m)
    if not parts and not open_top:
        h = analysis.parting_height(m, (0.0, 0.0, 1.0))
        parts = [Parting("the widest outline", (0.0, 0.0, h), Z)]
    top = float(m.hi[2])

    result = MoldResult()
    remove_plan_objects(master, ROLE_NAME)
    coll = plan_collection(master)
    temp = []
    big = m.size + T + R + fw + 50.0 * k
    centre = Vector(((m.lo + m.hi) * 0.5).tolist())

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

    def halfspace(at, normal):
        from ..core.geometry import halfspace_mesh
        obj = tool("half", halfspace_mesh("half", big))
        obj.matrix_world = Matrix.Translation(at) @ \
            Vector(normal).rotation_difference(Z).to_matrix().inverted().to_4x4()
        return obj

    def joined(name, bms):
        out = bmesh.new()
        for bm in bms:
            me = bpy.data.meshes.new("tmp")
            bm.to_mesh(me)
            bm.free()
            out.from_mesh(me)
            bpy.data.meshes.remove(me)
        return tool(name, out) if out.verts else None

    try:
        voxel = max(T / 3.0, m.size / 300.0, 1e-4)
        outer = tool("outer", build.offset_mesh(context, master, T, voxel, 0.0))
        adds, holes, nuts = [], [], []
        keys = []   # (parting index, world point, radius)
        cell = max(min(fw / 4.0, m.size / 100.0), m.size / 400.0, 1e-4)

        # Flanges, bolts and keys along each parting.
        for pi, pa in enumerate(parts):
            lm = pa.local_master(m)
            foot = box.Footprint(lm, cell, T + fw + cell)
            rim = foot.loop(T + fw)
            if rim is None:
                raise ValueError("Couldn't trace the outline at %s" % pa.name)
            if pa.surface is not None:
                sv = pa.surface.values
                fl = tool("flange", box.prism_bmesh(rim, float(sv.min()) - ft - k,
                                                   float(sv.max()) + ft + k))
                from .shell import _shifted
                cut(fl, [('INTERSECT', tool("u", _shifted(pa.surface, ft).solid_mesh(
                            "u", float(m.lo[2]) - big))),
                         ('INTERSECT', tool("o", _shifted(pa.surface, -ft).solid_mesh(
                             "o", float(m.hi[2]) + big)))])
            else:
                fl = tool("flange", pa.to_world(box.prism_bmesh(rim, -ft, ft)))
            adds.append(fl)
            margin = max(nut_af, ft) + 2.0 * k
            below_top = (lambda x, y, pa=pa: (pa.world @ Vector(
                (x, y, pa.height(x, y)))).z < top - margin) if open_top else None
            spots = foot.spots(T + fw * 0.5, 2 * s.bolt_count, T + nut_af * 0.6, below_top)
            bolts, key_spots = spots[:s.bolt_count], spots[s.bolt_count:]
            if len(bolts) < s.bolt_count:
                result.notes.append("room for %d of %d bolts at %s" % (
                    len(bolts), s.bolt_count, pa.name))
            across = nut_af / math.cos(math.pi / 6) + 2 * fit
            from ..core.geometry import hex_pin_bmesh
            bb, nb = bmesh.new(), bmesh.new()
            for x, y in bolts:
                h = pa.height(x, y)
                _cylinder(bb, x, y, h - ft - k, h + ft + k, bolt_d * 0.5 + 0.2 * k + fit, 20)
                nut = hex_pin_bmesh(across, nut_h + k + fit, 0.0)
                nut.transform(Matrix.Translation((x, y, h - ft - k)))
                me = bpy.data.meshes.new("nut")
                nut.to_mesh(me)
                nut.free()
                nb.from_mesh(me)
                bpy.data.meshes.remove(me)
            if bolts:
                holes.append(tool("bolts", pa.to_world(bb)))
                nuts.append(tool("nuts", pa.to_world(nb)))
            else:
                bb.free()
                nb.free()
            rk = min(ft * 0.8, fw * 0.25)
            for x, y in key_spots:
                keys.append((pi, pa.world @ Vector((x, y, pa.height(x, y))), rk))

        # Ribs on a grid, trimmed to stand R out of the wall.
        if R > 0:
            reach = tool("reach", build.offset_mesh(context, master, T + R, voxel, 0.0))
            step = max(s.rib_spacing * k, T * 4)
            lo, hi = m.lo - big * 0.5, m.hi + big * 0.5
            slabs = []
            for axis in (0, 1):
                bm = bmesh.new()
                mid = (m.lo[axis] + m.hi[axis]) * 0.5
                n = int((m.hi[axis] - m.lo[axis]) * 0.5 / step) + 1
                for i in range(-n, n + 1):
                    a, b = list(lo), list(hi)
                    a[axis], b[axis] = mid + i * step - T * 0.5, mid + i * step + T * 0.5
                    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(
                        [(x + y) * 0.5 for x, y in zip(a, b)]) @ Matrix.Diagonal(
                        [y - x for x, y in zip(a, b)] + [1.0]))
                slabs.append(tool("ribs", bm))
            cut(slabs[0], [('UNION', slabs[1]), ('INTERSECT', reach)])
            adds.append(slabs[0])

        # Pouring.
        up = Vector((0.0, 0.0, 1.0))
        core_obj, core_loop = None, None
        if open_top:
            if s.core_mode == 'AUTO':
                core_loop = auto_core_loop(m, max(m.size / 150.0, 0.5 * k), top,
                                           max(2.0 * k, m.size / 150.0))
                if core_loop is None:
                    result.notes.append("no opening at the top for a core")
            # Flange round the top for the core's arms.
            arm_spots = []
            if (core_loop is not None or s.core_mode == 'PICK') and s.core_arms > 0:
                tf = box.Footprint(m, cell, T + fw + cell)
                ring = tf.loop(T + fw)
                adds.append(tool("top flange", box.prism_bmesh(ring, top - ft, top)))
                arm_spots = tf.spots(T + fw * 0.5, s.core_arms, T + nut_af * 0.6)
                bb, nb = bmesh.new(), bmesh.new()
                from ..core.geometry import hex_pin_bmesh
                across = nut_af / math.cos(math.pi / 6) + 2 * fit
                for x, y in arm_spots:
                    _cylinder(bb, x, y, top - ft - k, top + ft + k,
                              bolt_d * 0.5 + 0.2 * k + fit, 20)
                    nut = hex_pin_bmesh(across, nut_h + k + fit, 0.0)
                    nut.transform(Matrix.Translation((x, y, top - ft - k)))
                    me = bpy.data.meshes.new("nut")
                    nut.to_mesh(me)
                    nut.free()
                    nb.from_mesh(me)
                    bpy.data.meshes.remove(me)
                if arm_spots:
                    holes.append(tool("arm bolts", bb))
                    nuts.append(tool("arm nuts", nb))
        else:
            traps = marker_points(master)   # your pour point first
            if not traps:
                traps = sorted((Vector(p) for p in analysis.air_traps(m, up, s.trap_radius * k)),
                               key=lambda t: -t.z)
            traps = [t for t in traps
                     if m.bvh.ray_cast(t + up * (m.size * 1e-4 + 1e-6), up)[0] is None]
            if not traps:
                raise ValueError("No high point with a clear way up for the funnel")
            pour = traps[0]
            r_in, r_top = s.sprue_d * 0.5 * k, s.funnel_d * 0.5 * k
            z_f = pour.z + T + R + 2.0 * k
            fh = max((r_top - r_in) * 1.2, 10.0 * k)
            sb = bmesh.new()
            _cylinder(sb, pour.x, pour.y, pour.z - k, z_f + k, r_in + T, 32)
            bmesh.ops.create_cone(sb, cap_ends=True, segments=48, radius1=r_in + T,
                                  radius2=r_top + T, depth=fh,
                                  matrix=Matrix.Translation((pour.x, pour.y, z_f + fh * 0.5)))
            adds.append(tool("funnel", sb))
            hb = bmesh.new()
            _cylinder(hb, pour.x, pour.y, pour.z - k, z_f + 0.01 * k, r_in, 32)
            bmesh.ops.create_cone(hb, cap_ends=True, segments=48, radius1=r_in,
                                  radius2=r_top, depth=fh + 0.02 * k,
                                  matrix=Matrix.Translation((pour.x, pour.y, z_f + fh * 0.5)))
            holes.append(tool("sprue", hb))
            vb, vents = bmesh.new(), 0
            vent_r = s.vent_d * 0.5 * k
            for t in traps[1:]:
                if (t.xy - pour.xy).length < r_top + T + vent_r:
                    continue
                _cylinder(vb, t.x, t.y, t.z - k, float(m.hi[2]) + T + R + 20.0 * k, vent_r, 12)
                vents += 1
            if vents:
                holes.append(tool("vents", vb))
            else:
                vb.free()
            result.notes.append("funnel and %d vent%s" % (vents, "" if vents == 1 else "s"))

        # The mold: wall, flanges, ribs, funnel; less the cavity and holes.
        shell = tool("mold", outer.data.copy())
        cut(shell, [('UNION', a) for a in adds] + [('DIFFERENCE', master)] +
            [('DIFFERENCE', h) for h in holes])
        if open_top:
            cut(shell, [('DIFFERENCE', halfspace(Vector((centre.x, centre.y, top)), Z))])

        # Split along every parting.
        pieces = [(shell.data.copy(), ())]
        for pa in parts:
            if pa.surface is not None:
                above = tool("above", pa.surface.solid_mesh("above", float(m.hi[2]) + big))
            else:
                d = centre - pa.o
                above = halfspace(pa.o + d - pa.n * d.dot(pa.n), pa.n)
            out = []
            for me, sides in pieces:
                for sign, op in ((1, 'INTERSECT'), (-1, 'DIFFERENCE')):
                    o = tool("piece", me.copy())
                    cut(o, [(op, above)])
                    if len(o.data.polygons):
                        out.append((o.data.copy(), sides + (sign,)))
            pieces = out
        for i, (me, sides) in enumerate(pieces):
            obj = bpy.data.objects.new("%s Mold %d" % (master.name, i + 1), me)
            coll.objects.link(obj)
            obj[ROLE] = ROLE_NAME
            obj[PART] = 'MOLD_PIECE'
            obj[SIDES] = list(sides)
            result.pieces.append(obj)
        # Keys: a ball on the piece above each parting, a socket below.
        for pi, at, rk in keys:
            for obj in result.pieces:
                sides = list(obj[SIDES])
                if any(j != pi and (parts[j].side(at) > 0) != (sv > 0)
                       for j, sv in enumerate(sides)):
                    continue
                bm = bmesh.new()
                r = rk if sides[pi] > 0 else rk + fit
                bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=10, radius=r,
                                          matrix=Matrix.Translation(at))
                cut(obj, [('UNION' if sides[pi] > 0 else 'DIFFERENCE', tool("key", bm))])
        # Nut pockets: each lies under its flange, in the piece below.
        if nuts:
            for obj in result.pieces:
                cut(obj, [('DIFFERENCE', n) for n in nuts])

        # The core.
        if open_top and (core_loop is not None or
                         (s.core_mode == 'PICK' and s.core_object is not None)):
            if core_loop is not None:
                cb = box.prism_bmesh(core_loop, float(m.lo[2]) - k, top)
            else:
                cb = bmesh.new()
                dg = context.evaluated_depsgraph_get()
                cb.from_object(s.core_object.evaluated_get(dg), dg)
                cb.transform(s.core_object.matrix_world)
            core_obj = bpy.data.objects.new("%s Core" % master.name, bpy.data.meshes.new("Core"))
            cb.to_mesh(core_obj.data)
            cb.free()
            coll.objects.link(core_obj)
            core_obj[ROLE] = ROLE_NAME
            core_obj[PART] = 'CORE'
            result.pieces.append(core_obj)
            # Arms from the middle of the core out to the top flange's bolts.
            ab = bmesh.new()
            cc = Vector(np.asarray([v.co for v in core_obj.data.vertices]).mean(0).tolist())
            width = max(nut_af + 6.0 * k, 10.0 * k)
            for x, y in arm_spots:
                d = Vector((x - cc.x, y - cc.y, 0.0))
                length = d.length + width * 0.5
                if length <= 0:
                    continue
                rot = Matrix.Rotation(math.atan2(d.y, d.x), 4, 'Z')
                mid = Vector((cc.x, cc.y, 0.0)) + d * 0.5 + d.normalized() * width * 0.25
                bmesh.ops.create_cube(ab, size=1.0, matrix=Matrix.Translation(
                    (mid.x, mid.y, top + ft * 0.5)) @ rot @ Matrix.Diagonal(
                    (length, width, ft, 1.0)))
            # Only the inside: a straight core also catches bits outside walls
            # that lean out.
            cut(core_obj, [('DIFFERENCE', master)])
            keep_biggest_part(core_obj)
            if not core_obj.data.polygons:
                raise ValueError("The core came out empty")
            if arm_spots:
                cut(core_obj, [('UNION', tool("arms", ab))] +
                    [('DIFFERENCE', h) for h in holes if h.name.startswith("arm bolts")])
            else:
                ab.free()

        # Release check, per piece.
        k_draft = s.min_draft
        inside_core = np.zeros(len(m.tris), dtype=bool)
        if core_obj is not None:
            from ..core.geometry import is_inside
            cm = analysis.Master(context, core_obj)
            eps = max(m.size * 1e-3, 0.2 * k)
            for i in range(len(m.tris)):
                inside_core[i] = is_inside(cm.bvh, Vector(m.centers[i] + m.normals[i] * eps))
            locks, drags = piece_release(m, inside_core, (0.0, 0.0, 1.0), k_draft)
            core_obj["locks"] = locks
            if locks > 0.005:
                result.problems.append("the core is locked in (%.0f%%): the inside widens "
                                       "below the opening" % (locks * 100))
        at_top = (m.normals[:, 2] > 0.999) & (m.centers[:, 2] > top - max(m.size * 2e-3, 1e-4))
        for obj in result.pieces:
            if obj[PART] != 'MOLD_PIECE':
                continue
            sides = list(obj[SIDES])
            faces = ~inside_core & ~(at_top if open_top else np.zeros_like(at_top))
            pull = Vector()
            for pa, sv in zip(parts, sides):
                faces &= np.array([(pa.side(c) > 0) == (sv > 0) for c in m.centers])
                pull += pa.n * sv
            if pull.length < 1e-6:
                pull = -Z if open_top else Z
            pull.normalize()
            locks, drags = piece_release(m, faces, pull, k_draft)
            obj["locks"], obj["drags"] = locks, drags
            if locks > 0.005:
                result.problems.append("%s locks on %.0f%% of the cast" % (
                    obj.name, locks * 100))
        result.cast = calc.world_volume(context, master)
        _w, _wall, bed = printer(s)
        bed = [b * k for b in bed]
        for obj in result.pieces:
            if not box.is_closed(obj):
                result.notes.append("%s isn't fully closed" % obj.name)
            co = np.array([v.co[:] for v in obj.data.vertices])
            size = co.max(0) - co.min(0)
            if not all(a <= b for a, b in zip(sorted(size), sorted(bed))):
                result.problems.append("%s is too big for the bed" % obj.name)
    except Exception:
        for obj in result.pieces:
            box._remove(obj)
        raise
    finally:
        for obj in temp:
            box._remove(obj)
    return result


def mold_size(context, master, s):
    """World size of the printed mold round ``master`` (bounding box)."""
    k = mm_to_bu(context)
    grow = (s.box_shell + s.rib_height + s.flange_w) * k
    lo = [min((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
    hi = [max((master.matrix_world @ Vector(c))[i] for c in master.bound_box) for i in range(3)]
    return [h - l + 2 * grow for l, h in zip(lo, hi)], lo, hi


# --------------------------------------------------------------------------
# Operators
# --------------------------------------------------------------------------

class DOTSBENCH_OT_mold_build_printed(box._MasterOp, bpy.types.Operator):
    """Make a printed mold to pour concrete or plaster straight into: a
    wall round the master split along every parting, with bolted flanges,
    keys, ribs, a funnel or open top, and a core for hollow casts"""
    bl_idname = "dots_bench.mold_build_printed"
    bl_label = "Build Printed Mold"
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
            result = build_printed(context, master, s)
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        s.printed_for = master.name
        s.printed_cast = result.cast * bu_to_mm(context) ** 3
        s.printed_problems = "; ".join(result.problems)
        for o in context.selected_objects:
            o.select_set(False)
        for o in result.pieces:
            o.select_set(True)
        need = calc.cast_needs(s, s.printed_cast)
        msg = "%d pieces. Cast: %.0f g%s" % (
            len(result.pieces), need['g'],
            "".join(". " + n for n in result.notes))
        if result.problems:
            msg += ". Check: " + "; ".join(result.problems)
        self.report({'WARNING'} if result.problems else {'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_printed(box._MasterOp, bpy.types.Operator):
    """Remove the printed mold pieces"""
    bl_idname = "dots_bench.mold_clear_printed"
    bl_label = "Clear Printed Mold"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import remove_plan_objects
        remove_plan_objects(get_master(context), ROLE_NAME)
        s = settings(context)
        s.printed_for, s.printed_problems = "", ""
        return {'FINISHED'}


class DOTSBENCH_OT_mold_fit_bed(box._MasterOp, bpy.types.Operator):
    """Add parting planes so every piece of the printed mold fits your
    printer's bed. Upright planes first: they part a mold sideways"""
    bl_idname = "dots_bench.mold_fit_bed"
    bl_label = "Add Planes to Fit Bed"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import add_parting_plane
        from ..split.autosplit import grid_for_bed
        s = settings(context)
        master = get_master(context)
        k = mm_to_bu(context)
        size, lo, hi = mold_size(context, master, s)
        bed = [b * k for b in printer(s)[2]]
        # Count the halves the existing partings already make.
        grid = grid_for_bed(size, bed)
        if grid is None:
            self.report({'ERROR'}, "Too big to split evenly for this bed")
            return {'CANCELLED'}
        added = 0
        for axis, n in enumerate(grid):
            for i in range(1, n):
                add_parting_plane(context, master, axis, lo[axis] + (hi[axis] - lo[axis]) * i / n)
                added += 1
        self.report({'INFO'}, "Added %d parting plane%s: %d x %d x %d pieces" % (
            added, "" if added == 1 else "s", *grid) if added else
            "It fits the bed already; the partings you have stay")
        return {'FINISHED'}


def printed_pieces(master):
    from .ops import plan_objects
    return plan_objects(master, ROLE_NAME)


classes = (DOTSBENCH_OT_mold_build_printed, DOTSBENCH_OT_mold_clear_printed,
           DOTSBENCH_OT_mold_fit_bed)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
