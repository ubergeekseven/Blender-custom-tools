"""Poured silicone in a printed box.

Two kinds of box:

* One piece (open): the master's flat back sits in a shallow recess in the
  floor, which seals it so silicone can't creep under. Silicone is poured
  over it; the cast is poured into the open back.
* Two part: the master sits half sunk in a printed parting board. The first
  half is poured over it; the box is turned over, the board taken out and
  the second half poured against the first. Keys in the board line the
  halves up; a pour spout and vents are printed to glue on the master.

The walls are straight (square) or follow the master's outline at the
silicone thickness, which saves silicone. Walls are a ring that sits in a
groove in the base plate.

Outlines come from a distance field over a grid seen from above: how far
each point is from the master's footprint. A contour of that field at the
silicone thickness is the inside of the wall.
"""

import math

import bmesh
import bpy
import numpy as np
from bpy.props import EnumProperty
from mathutils import Matrix, Vector

from . import analysis, calc, parting
from .settings import get_master, printer, settings
from ..core.units import bu_to_mm, mm_to_bu

PART = "dots_bench_box_part"   # RING, BASE, BOARD, SPOUT, VENT
GROOVE = 1.5   # mm the ring sits down into the base
RIM = 4.0      # mm of base past the ring


# --------------------------------------------------------------------------
# Outlines
# --------------------------------------------------------------------------

class Footprint:
    """Distance (world units, sideways) from each grid node to the master as
    seen from above. ``d`` is 0 on the master."""

    def __init__(self, m, cell, reach):
        self.cell = c = float(cell)
        lo, hi = m.lo[:2] - reach - 2 * c, m.hi[:2] + reach + 2 * c
        self.x0, self.y0 = float(lo[0]), float(lo[1])
        nx = int(math.ceil((hi[0] - lo[0]) / c)) + 1
        ny = int(math.ceil((hi[1] - lo[1]) / c)) + 1
        covered = np.zeros((nx, ny), dtype=bool)
        # Every point and face centre of the master...
        for pts in (m.co, m.centers):
            ij = np.rint((pts[:, :2] - (self.x0, self.y0)) / c).astype(int)
            covered[ij[:, 0], ij[:, 1]] = True
        # ...and every node above or below a face.
        top, down = float(m.hi[2]) + 1.0, Vector((0.0, 0.0, -1.0))
        xs = self.x0 + np.arange(nx) * c
        ys = self.y0 + np.arange(ny) * c
        i_in = np.nonzero((xs >= m.lo[0]) & (xs <= m.hi[0]))[0]
        j_in = np.nonzero((ys >= m.lo[1]) & (ys <= m.hi[1]))[0]
        for i in i_in:
            for j in j_in:
                if not covered[i, j] and \
                        m.bvh.ray_cast(Vector((xs[i], ys[j], top)), down)[0] is not None:
                    covered[i, j] = True
        self._distances(covered, xs, ys)

    @classmethod
    def from_mask(cls, covered, x0, y0, cell):
        """Distances from the True nodes of a grid mask."""
        self = cls.__new__(cls)
        self.cell, self.x0, self.y0 = float(cell), float(x0), float(y0)
        nx, ny = covered.shape
        self._distances(covered, self.x0 + np.arange(nx) * self.cell,
                        self.y0 + np.arange(ny) * self.cell)
        return self

    def _distances(self, covered, xs, ys):
        nx, ny = covered.shape
        p = np.pad(covered, 1)
        edge = covered & ~(p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:])
        bx, by = np.nonzero(edge)
        border = np.stack((xs[bx], ys[by]), axis=1)
        gx, gy = np.meshgrid(xs, ys, indexing='ij')
        nodes = np.stack((gx.ravel(), gy.ravel()), axis=1)
        d = np.empty(len(nodes))
        step = max(1, 4_000_000 // max(len(border), 1))
        for s in range(0, len(nodes), step):
            diff = nodes[s:s + step, None, :] - border[None, :, :]
            d[s:s + step] = np.sqrt((diff ** 2).sum(-1).min(1))
        self.d = np.where(covered.ravel(), 0.0, d).reshape(nx, ny)

    def point(self, i, j):
        return (self.x0 + i * self.cell, self.y0 + j * self.cell)

    def loop(self, level):
        """Outline at ``level`` from the master: the biggest contour, as an
        anticlockwise list of (x, y)."""
        loops = contour(self.d, self.x0, self.y0, self.cell, level)
        if not loops:
            return None
        best = max(loops, key=lambda lp: abs(loop_area(lp)))
        apart = [lp for lp in loops if lp is not best and not inside(lp[0], best)]
        if apart or getattr(self, "merged", False):
            # Separate pieces (masters in a tray): one outline round them all,
            # and so for every outline after.
            self.merged = True
            return hull([p for lp in loops for p in lp])
        return best if loop_area(best) > 0 else best[::-1]

    def spots(self, level, count, keep_off, keep=None):
        """``count`` points about ``level`` from the master, spread out, at
        least ``keep_off`` from the master and from ``level * 2``, and where
        ``keep(x, y)`` says yes."""
        if count <= 0:
            return []
        ok = (np.abs(self.d - level) <= self.cell * 0.75)
        ok &= (self.d >= keep_off) & (self.d <= 2 * level - keep_off)
        ij = np.argwhere(ok)
        if keep is not None:
            ij = np.array([p for p in ij if keep(*self.point(*p))]).reshape(-1, 2)
        if not len(ij):
            return []
        pts = np.stack([self.point(i, j) for i, j in ij])
        centre = pts.mean(0)
        chosen = [int(np.argmax(((pts - centre) ** 2).sum(1)))]
        near = ((pts - pts[chosen[0]]) ** 2).sum(1)
        while len(chosen) < min(count, len(pts)):
            k = int(np.argmax(near))
            if near[k] <= 0:
                break
            chosen.append(k)
            near = np.minimum(near, ((pts - pts[k]) ** 2).sum(1))
        return [tuple(pts[k]) for k in chosen]


def contour(field, x0, y0, c, level):
    """Closed contours of ``field`` (on grid nodes x0 + i c, y0 + j c) at
    ``level`` by marching squares: a list of loops of (x, y)."""
    f = field - level
    inside = f < 0
    A, B = inside[:-1, :-1], inside[1:, :-1]
    C, D = inside[1:, 1:], inside[:-1, 1:]
    code = A * 1 + B * 2 + C * 4 + D * 8
    adj = {}

    def link(p, q):
        adj.setdefault(p, []).append(q)
        adj.setdefault(q, []).append(p)

    for i, j in np.argwhere((code != 0) & (code != 15)):
        i, j = int(i), int(j)
        a, b, cc, d = inside[i, j], inside[i + 1, j], inside[i + 1, j + 1], inside[i, j + 1]
        e = (('h', i, j), ('v', i + 1, j), ('h', i, j + 1), ('v', i, j))
        cross = [k for k, (p, q) in enumerate(((a, b), (b, cc), (d, cc), (a, d))) if p != q]
        if len(cross) == 2:
            link(e[cross[0]], e[cross[1]])
            continue
        centre = (f[i, j] + f[i + 1, j] + f[i + 1, j + 1] + f[i, j + 1]) < 0
        cut_bd = centre if a else not centre   # cut off b and d, or a and c
        pairs = ((0, 1), (2, 3)) if cut_bd else ((0, 3), (1, 2))
        for p, q in pairs:
            link(e[p], e[q])

    def where(edge):
        kind, i, j = edge
        if kind == 'h':
            t = f[i, j] / (f[i, j] - f[i + 1, j])
            return (x0 + (i + t) * c, y0 + j * c)
        t = f[i, j] / (f[i, j] - f[i, j + 1])
        return (x0 + i * c, y0 + (j + t) * c)

    loops, seen = [], set()
    for start in adj:
        if start in seen:
            continue
        loop, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [n for n in adj[cur] if n != prev]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            if cur == start or cur in seen:
                break
            seen.add(cur)
            loop.append(cur)
        if len(loop) >= 3:
            loops.append([where(e) for e in loop])
    return loops


def inside(p, loop):
    """Is point ``p`` inside the closed outline ``loop``?"""
    x, y = p
    n, hit = len(loop), False
    for i in range(n):
        (x1, y1), (x2, y2) = loop[i], loop[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def hull(points):
    """Convex hull, anticlockwise."""
    pts = sorted(set((float(x), float(y)) for x, y in points))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) -
                                     (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out
    lower, upper = half(pts), half(reversed(pts))
    return lower[:-1] + upper[:-1]


def loop_area(loop):
    p = np.asarray(loop)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def rect_loop(lo, hi, grow):
    x0, y0, x1, y1 = lo[0] - grow, lo[1] - grow, hi[0] + grow, hi[1] + grow
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# --------------------------------------------------------------------------
# Meshes
# --------------------------------------------------------------------------

def prism_bmesh(loop, z0, z1, bm=None):
    """Straight solid over an anticlockwise outline, from z0 to z1."""
    bm = bm or bmesh.new()
    bot = [bm.verts.new((x, y, z0)) for x, y in loop]
    top = [bm.verts.new((x, y, z1)) for x, y in loop]
    bm.faces.new(list(reversed(bot)))
    bm.faces.new(top)
    n = len(loop)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    return bm


def _object(context, name, bm, keep=None):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    (keep or context.scene.collection).objects.link(obj)
    return obj


def _remove(obj):
    me = obj.data
    bpy.data.objects.remove(obj)
    if me is not None and me.users == 0:
        bpy.data.meshes.remove(me)


def _cut(context, obj, steps, solver='EXACT'):
    """Booleans on ``obj``. 'MANIFOLD' (Blender 4.5+) is quicker and copes
    better with big closed meshes; it falls back to Exact where missing."""
    from ..core.geometry import apply_booleans
    steps = [s for s in steps if s[1] is not None]
    if not steps:
        return
    hidden = obj.hide_viewport   # hidden objects aren't evaluated
    obj.hide_viewport = False
    try:
        if solver == 'MANIFOLD' and 'MANIFOLD' not in {
                i.identifier for i in bpy.types.BooleanModifier.bl_rna.properties['solver']
                .enum_items}:
            solver = 'EXACT'
        apply_booleans(context, obj, steps, solver=solver)
    finally:
        obj.hide_viewport = hidden


def is_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    ok = bool(bm.edges) and all(e.is_manifold for e in bm.edges)
    bm.free()
    return ok


# --------------------------------------------------------------------------
# The box
# --------------------------------------------------------------------------

def plane_normal(obj):
    """World normal of a parting plane: its local Z."""
    n = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))
    return n.normalized() if n.length > 0 else n


def find_parting(context, master, m):
    """(kind, height or surface, name) of the parting the two-part box
    uses: the curved surface, a level parting plane, or the widest outline."""
    from .ops import plan_objects
    for obj in plan_objects(master, 'PARTING_SURFACE'):
        info = obj.get(parting.GRID_KEY)
        if info is not None and int(info[0]) == 2:
            surface = parting.from_object(obj)
            if surface is not None:
                return 'CURVED', surface, obj.name
    for obj in plan_objects(master, 'PARTING_PLANE'):
        if abs(plane_normal(obj).z) > 0.999:
            return 'FLAT', float(obj.matrix_world.translation.z), obj.name
    return 'FLAT', analysis.parting_height(m, (0.0, 0.0, 1.0)), None


class BoxResult:
    def __init__(self):
        self.pieces = []
        self.silicone = 0.0      # world units cubed
        self.first_half = -1.0   # two-part: the half poured first
        self.notes = []


def build_box(context, master, s, shape=None, wall=None, box_type=None, top=None,
              key_size=None, spout=None, role='BOX_PIECE', label="Box"):
    """Make the printed pieces of a poured silicone box round ``master``.
    Returns a BoxResult; pieces are linked to the master's plan collection.

    The others override the settings, for plaster molds: ``shape`` (what the
    box goes round, e.g. the master with its spare), ``wall`` (mm),
    ``box_type``, ``top`` (world height of the pour's top), ``key_size``
    (mm), ``spout`` (bool) and the pieces' ``role`` and ``label``."""
    from .ops import ROLE, plan_collection, remove_plan_objects
    shape = shape or master
    k = mm_to_bu(context)
    fit, _wall, _bed = printer(s)
    W = (s.box_wall if wall is None else wall) * k
    T, fit = s.box_shell * k, fit * k
    G = GROOVE * k
    m = analysis.Master(context, shape)
    if not len(m.tris):
        raise ValueError("The master has no faces")
    two = (box_type or s.box_type) == 'TWO_PART'
    block = (box_type or s.box_type) == 'BLOCK'
    lo, hi = m.lo, m.hi
    cell = max(min(W / 4.0, m.size / 100.0), m.size / 400.0, 1e-4)
    reach = W + T + fit + RIM * k + cell
    foot = Footprint(m, cell, reach)
    pad = 0.75 * cell  # the grid can miss up to this much of the footprint

    def outline(grow):
        if s.box_shape == 'RECT':
            return rect_loop(lo, hi, grow)
        return foot.loop(grow + pad)

    inner = outline(W)
    board = outline(W - fit)
    outer = outline(W + T)
    groove_in, groove_out = outline(W - fit), outline(W + T + fit)
    base = outline(W + T + fit + RIM * k)
    if None in (inner, board, outer, groove_in, groove_out, base):
        raise ValueError("Couldn't trace the master's outline")

    result = BoxResult()
    remove_plan_objects(master, role)
    coll = plan_collection(master)
    temp = []

    def piece(name, bm, part):
        obj = _object(context, name, bm, coll)
        obj[ROLE] = role
        obj[PART] = part
        result.pieces.append(obj)
        return obj

    def tool(name, bm):
        if isinstance(bm, bpy.types.Mesh):
            obj = bpy.data.objects.new(name, bm)
            context.scene.collection.objects.link(obj)
        else:
            obj = _object(context, name, bm)
        obj.hide_viewport = obj.hide_render = True
        temp.append(obj)
        return obj

    seal = 0.0 if two or block else s.seal_depth * k
    z0 = float(lo[2]) - W if two or block else float(lo[2]) + seal   # inside floor
    top = float(hi[2]) + W if top is None else top
    base_t = G + max(2.0 * k, T)
    try:
        # Ring: the walls, sunk into the base's groove.
        ring = piece("%s %s Walls" % (master.name, label), prism_bmesh(outer, z0 - G, top), 'RING')
        _cut(context, ring, [('DIFFERENCE', tool("hole", prism_bmesh(inner, z0 - G - k, top + k)))])
        # Base plate with the groove (and the seal recess for one piece).
        plate = piece("%s %s Base" % (master.name, label), prism_bmesh(base, z0 - base_t, z0), 'BASE')
        _cut(context, plate, [
            ('DIFFERENCE', tool("groove", prism_bmesh(groove_out, z0 - G, z0 + k))),
            ('UNION', tool("middle", prism_bmesh(groove_in, z0 - G - 0.1 * k, z0))),
            ('DIFFERENCE', shape if seal > 0 else None)])
        silicone = abs(loop_area(inner)) * (top - z0) - _volume_above(context, shape, z0)

        if two:
            kind, where, name = find_parting(context, master, m)
            if kind == 'CURVED':
                surface = where
                b = np.asarray(board)
                us, vs = surface.origin
                nu, nv = surface.values.shape
                if (b[:, 0].min() < us or b[:, 1].min() < vs or
                        b[:, 0].max() > us + (nu - 1) * surface.cell or
                        b[:, 1].max() > vs + (nv - 1) * surface.cell):
                    raise ValueError("The box is wider than the curved parting: make the "
                                     "curved parting again")
                z_top = float(surface.values.max()) + k
                solid = tool("below", surface.solid_mesh("below", z0 - k))
                height = lambda x, y: surface.at(Vector((x, y, 0.0)))
                result.notes.append("Board follows %s" % name)
            else:
                z_top, solid = float(where), None
                height = lambda x, y: float(where)
                result.notes.append("Board top at %s" % (name or "the widest outline"))
            brd = piece("%s Parting Board" % master.name,
                        prism_bmesh(board, z0, z_top), 'BOARD')
            r = (s.key_size if key_size is None else key_size) * 0.5 * k
            keys = foot.spots(W * 0.5 + pad, s.key_count, r + pad + 1.0 * k)
            if len(keys) < s.key_count:
                result.notes.append("Room for %d of %d keys: try thicker silicone"
                                    % (len(keys), s.key_count))
            kb = bmesh.new()
            for x, y in keys:
                bmesh.ops.create_uvsphere(kb, u_segments=24, v_segments=12, radius=r,
                                          matrix=Matrix.Translation((x, y, height(x, y))))
            _cut(context, brd, [('INTERSECT', solid), ('DIFFERENCE', shape),
                                ('DIFFERENCE', tool("keys", kb) if keys else None)])
            result.first_half = max(silicone - calc.mesh_volume(brd.data), 0.0)
            if s.add_spout if spout is None else spout:
                rods = _spout_and_vents(context, master, m, s, top, height, piece, result, k)
                silicone -= rods
                result.first_half = max(result.first_half - rods, 0.0)
        if block:
            silicone -= _hanger(context, master, shape, m, s, top, outer, piece, k)
        result.silicone = max(silicone, 0.0)
    except Exception:
        for obj in result.pieces:
            _remove(obj)
        raise
    finally:
        for obj in temp:
            _remove(obj)
    return result


def _hanger(context, master, shape, m, s, top, outer, piece, k):
    """A bar across the walls' top with a rod down to the master, which
    hangs from it inside a one-piece block. The rod's foot is shaped to sit
    on the master; its hole in the cured block is where the cast is poured.
    Returns the rod's volume inside the silicone."""
    from .flow import marker_points
    up = Vector((0.0, 0.0, 1.0))
    eps = m.size * 1e-4 + 1e-6
    points = marker_points(master) + sorted(
        (Vector(p) for p in analysis.air_traps(m, (0.0, 0.0, 1.0), s.trap_radius * k)),
        key=lambda p: -p.z)
    points = [p for p in points if m.bvh.ray_cast(p + up * eps, up)[0] is None]
    if not points:
        raise ValueError("No point on the master's top with a clear way up for the hanger")
    p = points[0]
    r = s.hang_d * 0.5 * k
    bar_w, bar_h = max(2.0 * r + 4.0 * k, 8.0 * k), max(5.0 * k, r)
    xs = [q[0] for q in outer]
    rod_z0 = p.z - 2.0 * k
    rod_only = bmesh.new()
    bmesh.ops.create_cone(rod_only, cap_ends=True, segments=32, radius1=r, radius2=r,
                          depth=top + bar_h * 0.5 - rod_z0,
                          matrix=Matrix.Translation((p.x, p.y,
                                                     (top + bar_h * 0.5 + rod_z0) * 0.5)))
    bar = bmesh.new()
    bmesh.ops.create_cube(bar, size=1.0, matrix=Matrix.Translation((
        (min(xs) + max(xs)) * 0.5, p.y, top + bar_h * 0.5)) @ Matrix.Diagonal((
            max(xs) - min(xs), bar_w, bar_h, 1.0)))
    obj = piece("%s Hanger" % master.name, bar, 'HANGER')
    rod = _object(context, "rod", rod_only)
    rod.hide_viewport = rod.hide_render = True
    try:
        _cut(context, obj, [('UNION', rod), ('DIFFERENCE', shape)], 'MANIFOLD')
    finally:
        _remove(rod)
    return math.pi * r * r * max(top - p.z, 0.0)


def _volume_above(context, master, z):
    """Volume of the master above height ``z`` (world)."""
    bm = bmesh.new()
    depsgraph = context.evaluated_depsgraph_get()
    bm.from_object(master.evaluated_get(depsgraph), depsgraph)
    bm.transform(master.matrix_world)
    lo = min(v.co.z for v in bm.verts) if bm.verts else z
    if z > lo:
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, z), plane_no=(0, 0, 1),
                                     clear_inner=True)
        edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)
                 and e.is_valid and e.is_boundary]
        if edges:
            bmesh.ops.holes_fill(bm, edges=edges)
    vol = abs(bm.calc_volume(signed=True))
    bm.free()
    return vol


def _spout_and_vents(context, master, m, s, top, height, piece, result, k):
    """Rods to glue on the master before the first pour: a tapered pour
    spout at the highest point and a vent at every other air trap above the
    parting. Each one's foot is shaped to sit on the master. Returns their
    volume inside the silicone."""
    from .flow import marker_points
    points = marker_points(master)   # your pour point first
    if not points:
        points = [Vector(p) for p in analysis.air_traps(m, (0.0, 0.0, 1.0), s.trap_radius * k)]
        points.sort(key=lambda p: -p.z)
    up = Vector((0.0, 0.0, 1.0))
    sink = 2.0 * k
    vol, skipped = 0.0, 0
    made_spout = False
    for p in points:
        if p.z < height(p.x, p.y) + k:
            skipped += 1      # below the parting: inside the second half
            continue
        if m.bvh.ray_cast(p + up * (m.size * 1e-4 + 1e-5), up)[0] is not None:
            skipped += 1      # the master is in the way above it
            continue
        spout = not made_spout
        r_top = (s.spout_d if spout else s.vent_d) * 0.5 * k
        r_foot = r_top * 0.5 if spout else r_top
        z1 = top + 3.0 * k
        length = z1 - (p.z - sink)
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=32 if spout else 16,
                              radius1=r_foot, radius2=r_top, depth=length,
                              matrix=Matrix.Translation((p.x, p.y, p.z - sink + length / 2)))
        name = "%s %s" % (master.name, "Pour Spout" if spout else "Vent")
        obj = piece(name, bm, 'SPOUT' if spout else 'VENT')
        _cut(context, obj, [('DIFFERENCE', master)])
        made_spout = True
        # Only the part between the master and the silicone's top displaces it.
        vol += math.pi * (r_foot ** 2 + r_foot * r_top + r_top ** 2) / 3.0 * (top - p.z)
    if not made_spout:
        result.notes.append("No air trap above the parting for a pour spout: add one by hand")
    if skipped:
        result.notes.append("%d air trap%s below the parting or covered: vent by hand"
                            % (skipped, "" if skipped == 1 else "s"))
    return vol


# --------------------------------------------------------------------------
# Operators
# --------------------------------------------------------------------------

class _MasterOp:
    @classmethod
    def poll(cls, context):
        if get_master(context) is None:
            cls.poll_message_set("Select the master, or set it in the Mold panel")
            return False
        return context.mode == 'OBJECT'


def tray_masters(context, master):
    """The master, then any other selected meshes that aren't mold pieces,
    markers or stamps: they go in one tray."""
    from .ops import ROLE
    out = [master]
    for o in context.selected_objects:
        if o is master or o.type != 'MESH' or o.get(ROLE) or o.get(PART):
            continue
        if any(o.get(key) for key in ("ps_cut_plane", "ps_pin_marker", "ps_stamp",
                                       "ps_stamp_ghost")):
            continue
        out.append(o)
    return out


def joined_shape(context, objs):
    """One temporary object holding all of ``objs``, in world space."""
    dg = context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in objs:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        me.transform(o.matrix_world)
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    obj = _object(context, "tray shape", bm)
    obj.hide_render = True
    return obj


class DOTSBENCH_OT_mold_space_masters(_MasterOp, bpy.types.Operator):
    """Lay the selected masters out in a grid on the master's floor, with
    Gap between them, ready for one tray box"""
    bl_idname = "dots_bench.mold_space_masters"
    bl_label = "Space Out Masters"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = settings(context)
        master = get_master(context)
        objs = tray_masters(context, master)
        if len(objs) < 2:
            self.report({'ERROR'}, "Select two or more masters")
            return {'CANCELLED'}
        k = mm_to_bu(context)
        gap = s.tray_gap * k

        def bounds(o):
            pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
            return (Vector([min(p[i] for p in pts) for i in range(3)]),
                    Vector([max(p[i] for p in pts) for i in range(3)]))

        lo0, _hi0 = bounds(master)
        cols = max(1, math.ceil(math.sqrt(len(objs))))
        x, y, row_h = lo0.x, lo0.y, 0.0
        for i, o in enumerate(objs):
            if i and i % cols == 0:
                x, y, row_h = lo0.x, y + row_h + gap, 0.0
            lo, hi = bounds(o)
            o.location += Vector((x - lo.x, y - lo.y, lo0.z - lo.z))
            x += (hi.x - lo.x) + gap
            row_h = max(row_h, hi.y - lo.y)
        self.report({'INFO'}, "%d masters spaced %.0f mm apart" % (len(objs), s.tray_gap))
        return {'FINISHED'}


class DOTSBENCH_OT_mold_build_box(_MasterOp, bpy.types.Operator):
    """Make the printed pieces of a box to pour silicone into round the
    master: walls, base and, for two parts, the parting board, pour spout and
    vents"""
    bl_idname = "dots_bench.mold_build_box"
    bl_label = "Build Box"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import preflight
        s = settings(context)
        master = get_master(context)
        problems = [p for p in preflight(context, master) if "watertight" in p]
        if problems:
            self.report({'ERROR'}, "The master isn't watertight: Clean Up or Rebuild Solid "
                        "first")
            return {'CANCELLED'}
        if s.box_type == 'TWO_PART' and s.direction[-1] != 'Z':
            self.report({'WARNING'}, "Two-part boxes part across Z (up and down): turn the "
                        "master if it pulls apart another way")
        masters = tray_masters(context, master)
        if len(masters) > 1 and s.box_type != 'OPEN':
            self.report({'ERROR'}, "Only One Piece boxes take several masters: select one")
            return {'CANCELLED'}
        for other in masters[1:]:
            if any("watertight" in p for p in preflight(context, other)):
                self.report({'ERROR'}, "%s isn't watertight" % other.name)
                return {'CANCELLED'}
        shape = joined_shape(context, masters) if len(masters) > 1 else None
        try:
            result = build_box(context, master, s, shape=shape,
                               label="Tray" if shape else "Box")
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        finally:
            if shape is not None:
                _remove(shape)
        if shape is not None:
            result.notes.insert(0, "Tray for %d masters" % len(masters))
        to_mm3 = bu_to_mm(context) ** 3
        s.box_silicone = result.silicone * to_mm3
        s.box_first = result.first_half * to_mm3 if result.first_half >= 0 else -1.0
        s.box_for = master.name
        for o in context.selected_objects:
            o.select_set(False)
        for o in result.pieces:
            o.select_set(True)
        need = calc.mold_needs(s, s.box_silicone)
        msg = "%d pieces. Silicone: %.0f ml (%.0f g)" % (len(result.pieces), need['ml'],
                                                          need['g'])
        if result.notes:
            msg += ". " + ". ".join(result.notes)
        self.report({'WARNING'} if any("by hand" in n or "Room for" in n
                                       for n in result.notes) else {'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_box(_MasterOp, bpy.types.Operator):
    """Remove the box pieces"""
    bl_idname = "dots_bench.mold_clear_box"
    bl_label = "Clear Box"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import remove_plan_objects
        master = get_master(context)
        remove_plan_objects(master, 'BOX_PIECE')
        settings(context).box_for = ""
        return {'FINISHED'}


class DOTSBENCH_OT_mold_hollow_master(_MasterOp, bpy.types.Operator):
    """Make the master a closed shell, so it prints with less material.
    No drain hole: silicone would get in. Resin prints need one for the
    uncured resin: hollow in your slicer and plug the hole before pouring"""
    bl_idname = "dots_bench.mold_hollow_master"
    bl_label = "Hollow Master"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        master = get_master(context)
        wall = context.scene.dots_bench.hollow_wall * mm_to_bu(context)
        mod = master.modifiers.new("Hollow", 'SOLIDIFY')
        mod.thickness = wall / max(max(master.scale), 1e-9)
        mod.offset = -1.0
        mod.use_even_offset = True
        mod.use_quality_normals = True
        try:
            with context.temp_override(object=master, active_object=master):
                bpy.ops.object.modifier_apply(modifier=mod.name)
        except RuntimeError as e:
            master.modifiers.remove(mod)
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        self.report({'INFO'}, "%s is a shell with %.1f mm walls" % (
            master.name, context.scene.dots_bench.hollow_wall))
        return {'FINISHED'}


def box_pieces(master):
    from .ops import plan_objects
    return plan_objects(master, 'BOX_PIECE')


classes = (DOTSBENCH_OT_mold_build_box, DOTSBENCH_OT_mold_clear_box,
           DOTSBENCH_OT_mold_hollow_master, DOTSBENCH_OT_mold_space_masters)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
