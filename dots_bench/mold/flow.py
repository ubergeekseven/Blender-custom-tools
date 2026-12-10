"""Flow and placement suggestions: which way up to pour, where to pour in,
where to vent, and a fill preview that shows where air would be trapped.

Everything here is a suggestion: pour points, vents and air pockets are
markers you can move or delete, and the master is only turned when you
click Turn on one of the ways up.

The fill preview fills the master's inside (the cavity) layer by layer on
a voxel grid. Air in a voxel can leave as long as there's a way from it to
a pour point, a vent (or, for a one-way mold, the open top) that never
dips below the liquid. So each voxel's *escape height* is the best, over
all ways out, of the lowest point on the way; where that is below the
voxel, its air is trapped.
"""

import heapq
import math

import bmesh
import bpy
import numpy as np
from bpy.props import IntProperty
from mathutils import Matrix, Vector

from . import analysis
from .settings import get_master, settings
from ..core.units import bu_to_mm, mm_to_bu

Z = Vector((0.0, 0.0, 1.0))
POUR_KEY = "dots_bench_pour"


# --------------------------------------------------------------------------
# Pour point and vents
# --------------------------------------------------------------------------

def open_top_centre(m):
    """Middle of a one-way mold's open top: the area-weighted centre of the
    level faces at the very top. None if there are none."""
    top = float(m.hi[2])
    tol = max(m.size * 0.002, 1e-4)
    sel = (m.normals[:, 2] > 0.999) & (m.centers[:, 2] >= top - tol)
    if not sel.any():
        return None
    w = m.areas[sel]
    c = (m.centers[sel] * w[:, None]).sum(0) / w.sum()
    return Vector(c.tolist())


def lowest_thick(m, samples=1500):
    """(point, thickness): a surface point low on the master where the
    section behind it is thick, for bottom filling."""
    co, nrm = m.co, m.vertex_normals
    lo, hi = float(m.lo[2]), float(m.hi[2])
    span = max(hi - lo, 1e-9)
    idx = np.nonzero((co[:, 2] <= lo + 0.3 * span) & (nrm[:, 2] < 0.5))[0]
    if not len(idx):
        idx = np.argsort(co[:, 2])[:50]
    if len(idx) > samples:
        idx = idx[np.linspace(0, len(idx) - 1, samples).astype(int)]
    eps = m.size * 1e-4 + 1e-7
    best = (None, -1.0, -1.0)
    for i in idx:
        n, p = Vector(nrm[i]), Vector(co[i])
        if n.length == 0:
            continue
        hit = m.bvh.ray_cast(p - n * eps, -n)
        if hit[0] is None:
            continue
        near = m.bvh.find_nearest((p + hit[0]) * 0.5)
        if near[0] is None:
            continue
        r = near[3]
        score = r * (1.0 - 0.5 * (p.z - lo) / span)
        if score > best[2]:
            best = (p, 2.0 * r, score)
    if best[0] is None:
        p = Vector(co[int(np.argmin(co[:, 2]))])
        return p, 0.0
    return best[0], best[1]


def suggest(m, s, k):
    """(pour point, [vent points], how) for the master as it stands."""
    radius = s.trap_radius * k
    traps = [Vector(p) for p in analysis.air_traps(m, Z, radius)]
    top = float(m.hi[2])
    tol = max(m.size * 0.002, 1e-4)
    if s.opens == 'ONE':
        # The open top is open air: nothing to vent there.
        traps = [t for t in traps if t.z < top - tol]
    pour, how = None, ""
    if s.fill_from == 'BOTTOM':
        pour, t = lowest_thick(m)
        how = "low, thick section (%.1f mm): feed it from above, outside the master" % (
            t / k)
    elif s.opens == 'ONE':
        pour = open_top_centre(m)
        how = "the middle of the open top"
    if pour is None:
        clear = [t for t in traps
                 if m.bvh.ray_cast(t + Z * (m.size * 1e-4 + 1e-6), Z)[0] is None]
        pick = clear or traps
        if not pick:
            pour = Vector(m.co[int(np.argmax(m.co[:, 2]))].tolist())
        else:
            pour = pick[0]
        how = "the highest point with a clear way up"
    vents = [t for t in traps if (t - pour).length > radius]
    return pour, vents, how


def marker_points(master):
    """The pour point and vent markers, the pour point first, then highest
    first."""
    from .ops import plan_objects
    marks = plan_objects(master, 'AIR_TRAP')
    marks.sort(key=lambda o: (not o.get(POUR_KEY), -o.matrix_world.translation.z))
    return [Vector(o.matrix_world.translation) for o in marks]


# --------------------------------------------------------------------------
# Best way up
# --------------------------------------------------------------------------

def up_candidates():
    out = []
    for v in ((0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
        out.append(Vector(v))
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for sb in (1, -1):
            for sc in (1, -1):
                v = [0.0, 0.0, 0.0]
                v[b], v[c] = sb, sc
                out.append(Vector(v).normalized())
    return out


def name_up(v):
    """Plain words for 'this side of the master faces up'."""
    if v.z > 0.999:
        return "As it stands"
    if v.z < -0.999:
        return "Upside down"
    names = []
    for i, (pos, neg) in enumerate((("+X", "-X"), ("+Y", "-Y"), ("+Z", "-Z"))):
        if abs(v[i]) > 1e-6:
            names.append(pos if v[i] > 0 else neg)
    return "%s up" % " and ".join(names) if len(names) < 2 else \
        "Between %s up" % " and ".join(names)


def rank_ups(m, s, k):
    """Every way up, best first: (up, locks, drags, air traps)."""
    out = []
    radius = s.trap_radius * k
    for up in up_candidates():
        classes = analysis.classify(m, s.opens, tuple(up), s.min_draft)
        drag, lock = analysis.undercut_report(m, classes)
        traps = len(analysis.air_traps(m, tuple(up), radius))
        out.append((up, lock, drag, traps))
    # Locked surface first (to half a percent), then fewest traps, then drag;
    # ties keep the master as it stands.
    out.sort(key=lambda r: (round(r[1] * 200), r[3], round(r[2] * 100), -r[0].z))
    return out


def turn_up(master, up):
    """Turn ``master`` about its middle so ``up`` points up."""
    rot = Vector(up).normalized().rotation_difference(Z).to_matrix().to_4x4()
    corners = [master.matrix_world @ Vector(c) for c in master.bound_box]
    centre = sum(corners, Vector()) / 8.0
    master.matrix_world = Matrix.Translation(centre) @ rot @ \
        Matrix.Translation(-centre) @ master.matrix_world


# --------------------------------------------------------------------------
# Fill preview
# --------------------------------------------------------------------------

class Grid:
    """The master's inside on a voxel grid (cell centres at lo + (i+0.5)c)."""

    def __init__(self, m, res):
        ext = m.hi - m.lo
        self.cell = c = max(float(ext.max()) / res, 1e-6)
        self.lo = m.lo.astype(np.float64)
        self.shape = nx, ny, nz = tuple(max(1, int(math.ceil(e / c))) for e in ext)
        inside = np.zeros(self.shape, dtype=bool)
        zc = self.lo[2] + (np.arange(nz) + 0.5) * c
        eps = m.size * 1e-6 + 1e-8
        jitter = c * 0.0137
        for i in range(nx):
            x = self.lo[0] + (i + 0.5) * c + jitter
            for j in range(ny):
                y = self.lo[1] + (j + 0.5) * c + jitter * 0.71
                o = Vector((x, y, self.lo[2] - c))
                hits = []
                for _ in range(64):
                    hit = m.bvh.ray_cast(o, Z)
                    if hit[0] is None:
                        break
                    hits.append(hit[0].z)
                    o = Vector((x, y, hit[0].z + eps))
                for a, b in zip(hits[0::2], hits[1::2]):
                    inside[i, j] |= (zc > a) & (zc < b)
        self.inside = inside

    def centre(self, i, j, kz):
        c = self.cell
        return Vector((self.lo[0] + (i + 0.5) * c, self.lo[1] + (j + 0.5) * c,
                       self.lo[2] + (kz + 0.5) * c))

    def nearest_inside(self, p, reach=3):
        c = self.cell
        idx = [int(math.floor((p[a] - self.lo[a]) / c)) for a in range(3)]
        best = None
        for i in range(idx[0] - reach, idx[0] + reach + 1):
            for j in range(idx[1] - reach, idx[1] + reach + 1):
                for kz in range(idx[2] - reach, idx[2] + reach + 1):
                    if not (0 <= i < self.shape[0] and 0 <= j < self.shape[1]
                            and 0 <= kz < self.shape[2]):
                        continue
                    if self.inside[i, j, kz]:
                        d = (self.centre(i, j, kz) - p).length
                        if best is None or d < best[0]:
                            best = (d, (i, j, kz))
        return None if best is None else best[1]


def escape_heights(inside, exits):
    """For every inside voxel, the highest level the liquid can reach before
    its air is cut off from every exit; -1 where it never gets out."""
    nx, ny, nz = inside.shape
    E = np.full(inside.shape, -1, dtype=np.int32)
    heap = []
    for (i, j, kz) in exits:
        if E[i, j, kz] < kz:
            E[i, j, kz] = kz
            heapq.heappush(heap, (-kz, i, j, kz))
    while heap:
        e, i, j, kz = heapq.heappop(heap)
        e = -e
        if e < E[i, j, kz]:
            continue
        for a, b, c in ((i + 1, j, kz), (i - 1, j, kz), (i, j + 1, kz), (i, j - 1, kz),
                        (i, j, kz + 1), (i, j, kz - 1)):
            if 0 <= a < nx and 0 <= b < ny and 0 <= c < nz and inside[a, b, c]:
                cand = min(e, c)
                if cand > E[a, b, c]:
                    E[a, b, c] = cand
                    heapq.heappush(heap, (-cand, a, b, c))
    return E


def pockets(trapped):
    """Connected groups of trapped voxels: lists of (i, j, k)."""
    seen = np.zeros(trapped.shape, dtype=bool)
    nx, ny, nz = trapped.shape
    out = []
    for start in map(tuple, np.argwhere(trapped)):
        if seen[start]:
            continue
        group, stack = [], [start]
        seen[start] = True
        while stack:
            i, j, kz = stack.pop()
            group.append((i, j, kz))
            for a, b, c in ((i + 1, j, kz), (i - 1, j, kz), (i, j + 1, kz),
                            (i, j - 1, kz), (i, j, kz + 1), (i, j, kz - 1)):
                if 0 <= a < nx and 0 <= b < ny and 0 <= c < nz and trapped[a, b, c] \
                        and not seen[a, b, c]:
                    seen[a, b, c] = True
                    stack.append((a, b, c))
        out.append(group)
    return out


def voxel_mesh(name, grid, mask):
    """Mesh of the outside faces of the voxels in ``mask``."""
    c = grid.cell
    verts, faces, index = [], [], {}

    def v(i, j, kz):
        key = (i, j, kz)
        if key not in index:
            index[key] = len(verts)
            verts.append((grid.lo[0] + i * c, grid.lo[1] + j * c, grid.lo[2] + kz * c))
        return index[key]

    nx, ny, nz = mask.shape
    for i, j, kz in map(tuple, np.argwhere(mask)):
        for axis in range(3):
            for side in (0, 1):
                n = [i, j, kz]
                n[axis] += 1 if side else -1
                if 0 <= n[0] < nx and 0 <= n[1] < ny and 0 <= n[2] < nz and mask[tuple(n)]:
                    continue
                base = [i, j, kz]
                base[axis] += side
                a, b = [(1, 2), (2, 0), (0, 1)][axis]
                p0 = list(base)
                p1 = list(base); p1[a] += 1
                p2 = list(base); p2[a] += 1; p2[b] += 1
                p3 = list(base); p3[b] += 1
                quad = [v(*p0), v(*p1), v(*p2), v(*p3)]
                faces.append(quad if side else quad[::-1])
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    return me


class FillResult:
    def __init__(self):
        self.cavity = 0.0         # world units cubed
        self.trapped = 0.0
        self.pockets = []         # (top point, volume)
        self.preview = None
        self.used = ""


def fill_preview(context, master, s):
    from .ops import ROLE, plan_collection, remove_plan_objects, _new_marker
    k = mm_to_bu(context)
    m = analysis.Master(context, master)
    if not len(m.tris):
        raise ValueError("The master has no faces")
    grid = Grid(m, s.fill_res)
    if not grid.inside.any():
        raise ValueError("Couldn't find the master's inside: is it closed?")
    result = FillResult()
    points = marker_points(master)
    if points:
        result.used = "your pour point and vents"
    else:
        pour, _vents, _how = suggest(m, s, k)
        points = [pour]
        result.used = "the suggested pour point alone (no vents)"
    exits = set()
    for p in points:
        cell = grid.nearest_inside(p)
        if cell is not None:
            exits.add(cell)
    if s.opens == 'ONE':
        # The open top is open air.
        top = float(m.hi[2])
        for i, j in np.argwhere(grid.inside.any(2)):
            kz = int(np.nonzero(grid.inside[i, j])[0].max())
            if grid.centre(i, j, kz).z >= top - 1.5 * grid.cell:
                exits.add((int(i), int(j), kz))
    if not exits:
        raise ValueError("No pour point or vent on the master")
    E = escape_heights(grid.inside, exits)
    levels = np.arange(grid.shape[2])[None, None, :]
    trapped = grid.inside & (E < levels)
    vox = grid.cell ** 3
    result.cavity = float(grid.inside.sum()) * vox
    groups = [g for g in pockets(trapped) if len(g) >= 2]
    keep = np.zeros_like(trapped)
    for g in groups:
        for idx in g:
            keep[idx] = True
        i, j, kz = max(g, key=lambda t: t[2])
        c = grid.centre(i, j, kz)
        hit = m.bvh.ray_cast(c, Z)[0]
        result.pockets.append((hit if hit is not None else c, len(g) * vox))
    result.pockets.sort(key=lambda p: -p[1])
    result.trapped = float(keep.sum()) * vox
    remove_plan_objects(master, 'FILL_PREVIEW')
    remove_plan_objects(master, 'POCKET')
    coll = plan_collection(master)
    if keep.any():
        me = voxel_mesh("%s Trapped Air" % master.name, grid, keep)
        mat = bpy.data.materials.get("Dot's Bench Trapped Air")
        if mat is None:
            mat = bpy.data.materials.new("Dot's Bench Trapped Air")
            mat.diffuse_color = (0.95, 0.2, 0.15, 1.0)
        me.materials.append(mat)
        obj = bpy.data.objects.new(me.name, me)
        obj[ROLE] = 'FILL_PREVIEW'
        obj.show_in_front = True
        obj.hide_select = True
        coll.objects.link(obj)
        result.preview = obj
        size = max(s.trap_radius * k * 0.4, m.size * 0.01)
        for p, _vol in result.pockets:
            _new_marker(coll, "Trapped Air", 'POCKET', p, size)
    return result


# --------------------------------------------------------------------------
# Operators
# --------------------------------------------------------------------------

class _MasterOp:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if get_master(context) is None:
            cls.poll_message_set("Select the master, or set it in the Mold panel")
            return False
        return context.mode == 'OBJECT'


class DOTSBENCH_OT_mold_ways_up(_MasterOp, bpy.types.Operator):
    """Try the master every way up and list the best: least locked surface,
    then fewest air traps. Nothing is turned until you click Turn"""
    bl_idname = "dots_bench.mold_ways_up"
    bl_label = "Best Way Up"

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        m = analysis.Master(context, master)
        ranked = rank_ups(m, s, mm_to_bu(context))
        s.ways_up = ";".join("%.6f,%.6f,%.6f,%.6f,%.6f,%d" % (u.x, u.y, u.z, lock, drag, t)
                             for u, lock, drag, t in ranked[:3])
        s.ways_up_for = master.name
        u, lock, _drag, t = ranked[0]
        self.report({'INFO'}, "Best: %s. Locks %.1f%%, %d air trap%s" % (
            name_up(u), lock * 100, t, "" if t == 1 else "s"))
        return {'FINISHED'}


def ways_up(s):
    out = []
    for item in filter(None, s.ways_up.split(";")):
        x, y, z, lock, drag, t = item.split(",")
        out.append((Vector((float(x), float(y), float(z))), float(lock), float(drag), int(t)))
    return out


class DOTSBENCH_OT_mold_turn_up(_MasterOp, bpy.types.Operator):
    """Turn the master so this side faces up. Clears the markers and the
    draft map, which no longer fit"""
    bl_idname = "dots_bench.mold_turn_up"
    bl_label = "Turn Master"

    index: IntProperty(default=0, min=0, options={'HIDDEN'})

    def execute(self, context):
        from .ops import remove_plan_objects, plan_objects
        s = settings(context)
        master = get_master(context)
        ways = ways_up(s)
        if s.ways_up_for != master.name or self.index >= len(ways):
            self.report({'ERROR'}, "Run Best Way Up first")
            return {'CANCELLED'}
        up = ways[self.index][0]
        turn_up(master, up)
        for role in ('AIR_TRAP', 'POCKET', 'FILL_PREVIEW', 'DRAFT_MAP'):
            remove_plan_objects(master, role)
        if s.opens == 'ONE':
            s.direction = 'POS_Z'
        s.ways_up = ""
        msg = "Turned: %s" % name_up(up)
        if plan_objects(master, 'PARTING_PLANE') or plan_objects(master, 'PARTING_SURFACE'):
            msg += ". Check your partings: they didn't turn with it"
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_fill_preview(_MasterOp, bpy.types.Operator):
    """Fill the mold layer by layer from your pour point and vents (or the
    suggested pour point) and show in red where air would be trapped"""
    bl_idname = "dots_bench.mold_fill_preview"
    bl_label = "Fill Preview"

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        try:
            result = fill_preview(context, master, s)
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        to_mm3 = bu_to_mm(context) ** 3
        s.fill_for = master.name
        s.fill_trapped = result.trapped * to_mm3
        s.fill_cavity = result.cavity * to_mm3
        s.fill_pockets = len(result.pockets)
        s.fill_used = result.used
        if result.pockets:
            self.report({'WARNING'}, "%d air pocket%s, %.0f mm³ (%.1f%%), filling from %s" % (
                len(result.pockets), "" if len(result.pockets) == 1 else "s",
                s.fill_trapped, 100.0 * s.fill_trapped / max(s.fill_cavity, 1e-9),
                result.used))
        else:
            self.report({'INFO'}, "No trapped air, filling from %s" % result.used)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_vent_pockets(_MasterOp, bpy.types.Operator):
    """Turn the air pocket markers into vents"""
    bl_idname = "dots_bench.mold_vent_pockets"
    bl_label = "Vent the Pockets"

    def execute(self, context):
        from .ops import ROLE, plan_objects, remove_plan_objects
        master = get_master(context)
        marks = plan_objects(master, 'POCKET')
        for o in marks:
            o[ROLE] = 'AIR_TRAP'
            o.name = "Vent"
        remove_plan_objects(master, 'FILL_PREVIEW')
        settings(context).fill_for = ""
        self.report({'INFO'}, "%d vent%s added: run Fill Preview again to check" % (
            len(marks), "" if len(marks) == 1 else "s"))
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_fill(_MasterOp, bpy.types.Operator):
    """Remove the fill preview and its air pocket markers"""
    bl_idname = "dots_bench.mold_clear_fill"
    bl_label = "Clear Fill Preview"

    def execute(self, context):
        from .ops import remove_plan_objects
        master = get_master(context)
        remove_plan_objects(master, 'FILL_PREVIEW')
        remove_plan_objects(master, 'POCKET')
        settings(context).fill_for = ""
        return {'FINISHED'}


classes = (DOTSBENCH_OT_mold_ways_up, DOTSBENCH_OT_mold_turn_up,
           DOTSBENCH_OT_mold_fill_preview, DOTSBENCH_OT_mold_vent_pockets,
           DOTSBENCH_OT_mold_clear_fill)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
