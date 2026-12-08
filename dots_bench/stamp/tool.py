"""Stamp: place exact-size cutter shapes on a model and cut them out (or add
them on) with one live boolean.

Placed stamps are ordinary objects parented to the model, kept in a
collection per model and operation. One Boolean modifier per operation uses
that collection, so the cut shows live and each stamp can still be moved or
deleted. **Apply Stamps** bakes the result into the mesh.

A stamp's local +Z points out of the surface; the shape is centred on its
local origin, which sits on the surface.
"""

import bisect
import math
import random

import bmesh
import bpy
import numpy as np
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty)
from bpy_extras import view3d_utils
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from ..core.panel import BenchPanel
from ..popout import draw_stamp_settings, is_hotkey
from ..core.units import mm_to_bu

STAMP_KEY = "ps_stamp"
GHOST_KEY = "ps_stamp_ghost"
MESH_KEY = "ps_stamp_key"
COLL_KEYS = {'CUT': "ps_stamps_cut", 'ADD': "ps_stamps_add"}
MOD_NAMES = {'CUT': "PS Stamp Cuts", 'ADD': "PS Stamp Adds"}
PARENT_COLL = "Stamps"
GHOST_NAME = "Stamp Preview"
MAX_FILL = 5000


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

def _not_stamp(_self, obj):
    return obj.type == 'MESH' and not obj.get(STAMP_KEY) and not obj.get(GHOST_KEY)


def _target_ok(self, obj):
    return _not_stamp(self, obj) and obj is not self.custom_shape


def _brush_ok(self, obj):
    return _not_stamp(self, obj) and obj is not self.target


# Sides of a custom shape, as it sits in the viewport, that can go into the
# model: the direction out of that side.
LEAD_SIDES = {
    'BOTTOM': ("Bottom", (0.0, 0.0, -1.0)),
    'TOP': ("Top", (0.0, 0.0, 1.0)),
    'FRONT': ("Front", (0.0, -1.0, 0.0)),
    'BACK': ("Back", (0.0, 1.0, 0.0)),
    'LEFT': ("Left", (-1.0, 0.0, 0.0)),
    'RIGHT': ("Right", (1.0, 0.0, 0.0)),
}


def _update_live(self, context):
    for obj in context.scene.objects:
        for name in MOD_NAMES.values():
            mod = obj.modifiers.get(name)
            if mod is not None:
                mod.show_viewport = self.live


def _update_solver(self, context):
    for obj in context.scene.objects:
        for name in MOD_NAMES.values():
            if obj.modifiers.get(name) is not None:
                obj.modifiers[name].solver = pick_solver(obj, self.solver)


class StampSettings(bpy.types.PropertyGroup):
    target: PointerProperty(
        name="Stamp Onto", type=bpy.types.Object, poll=_target_ok,
        description="Model that gets cut or added to. Empty: the active object")
    operation: EnumProperty(
        name="Operation",
        items=[('CUT', "Cut", "Remove the shape from the model"),
               ('ADD', "Add", "Join the shape onto the model")],
        default='CUT')
    shape: EnumProperty(
        name="Shape",
        items=[('ROUND', "Round", "Circle; Size is the diameter"),
               ('BOX', "Rectangle", "Size is the width, Length the height"),
               ('SLOT', "Slot", "Rounded slot; Size is the width, Length end to end"),
               ('HEX', "Hexagon", "Size is across the flats"),
               ('CUSTOM', "Custom", "Any mesh object, at its real size")],
        default='ROUND')
    size: FloatProperty(name="Size", description="Diameter, width or across flats (mm)",
                        default=10.0, min=0.05, soft_max=500.0, precision=2)
    length: FloatProperty(name="Length", description="Rectangle height or slot length (mm)",
                          default=20.0, min=0.05, soft_max=500.0, precision=2)
    depth: FloatProperty(
        name="Depth", description="How far the shape goes into the surface (Cut) or "
        "stands out of it (Add), in mm. Make it more than the wall for a hole through",
        default=10.0, min=0.01, soft_max=500.0, precision=2)
    standoff: FloatProperty(
        name="Overlap", description="How far the shape also reaches past the surface "
        "the other way (mm), so the boolean is clean on curved surfaces",
        default=1.0, min=0.0, soft_max=50.0, precision=2)
    spin: FloatProperty(name="Turn", description="Rotation about the surface normal",
                        default=0.0, subtype='ANGLE', step=500)
    segments: IntProperty(name="Segments", description="Sides of round shapes",
                          default=48, min=6, max=256)
    custom_shape: PointerProperty(
        name="Brush Shape", type=bpy.types.Object, poll=_brush_ok,
        description="Mesh to stamp, at its real size and as it sits in the scene. "
        "Into Surface picks which side of it goes into the model")
    custom_scale: FloatProperty(name="Scale", description="Scale of the custom shape",
                                default=100.0, min=0.1, soft_max=1000.0, subtype='PERCENTAGE')
    custom_lead: EnumProperty(
        name="Into Surface",
        description="Side of the brush shape that goes into the model, as the "
        "shape sits in the viewport. F while stamping steps through them",
        items=[(k, label, "The shape's %s side goes into the model" % label.lower())
               for k, (label, _v) in LEAD_SIDES.items()] +
              [('FACE', "Picked Face", "The face you picked on the shape goes into the model")],
        default='BOTTOM')
    custom_face_normal: FloatVectorProperty(
        name="Picked Face", size=3, default=(0.0, 0.0, -1.0), options={'HIDDEN'},
        description="Outward normal of the picked face, in the shape's own axes")
    align: EnumProperty(
        name="Facing",
        items=[('NORMAL', "Surface", "Point the shape along the surface normal"),
               ('VIEW', "View", "Point the shape straight at you")],
        default='NORMAL')
    live: BoolProperty(name="Live Result", default=True, update=_update_live,
                       description="Show the cut while you work. Turn off on very "
                       "heavy models if the viewport gets slow")
    solver: EnumProperty(
        name="Solver",
        items=[('AUTO', "Auto", "Manifold when the model is watertight, else Exact"),
               ('MANIFOLD', "Manifold", "Fast; the model must be watertight"),
               ('EXACT', "Exact", "Slower; copes with more mesh problems")],
        default='AUTO', update=_update_solver)

    fill_pattern: EnumProperty(
        name="Pattern",
        items=[('SCATTER', "Even Spread", "Spread stamps evenly over the area, any shape"),
               ('RINGS', "Rings", "Rows going round the model's Z axis, like holes "
                "round a vase")],
        default='RINGS')
    spacing: FloatProperty(name="Spacing", description="Centre to centre (mm)",
                           default=20.0, min=0.1, soft_max=500.0, precision=2)
    row_spacing: FloatProperty(name="Row Spacing", description="Between rings (mm)",
                               default=20.0, min=0.1, soft_max=500.0, precision=2)
    stagger: BoolProperty(name="Stagger Rows", default=True,
                          description="Shift every other ring by half a step")
    seed: IntProperty(name="Seed", default=0, min=0,
                      description="Change for a different even spread")


def settings(context):
    return context.scene.dots_bench_stamp


def get_target(context):
    s = settings(context)
    obj = s.target or context.active_object
    if obj is not None and _not_stamp(None, obj) and not is_brush(context, obj):
        return obj
    return None


def is_brush(context, obj):
    """True if ``obj`` is the custom brush shape, which can't be stamped onto."""
    s = settings(context)
    return s.shape == 'CUSTOM' and obj is not None and obj is s.custom_shape


def lead_matrix(s):
    """Rotation and scale for the custom shape, from its own axes to the
    stamp's, so the chosen side points down (-Z, into the model)."""
    src = s.custom_shape
    m = src.matrix_world.to_3x3() * (s.custom_scale / 100.0)
    if s.custom_lead == 'FACE':
        n = Vector(s.custom_face_normal)
        # Normals transform by the inverse transpose.
        try:
            lead = m.inverted().transposed() @ n
        except ValueError:
            lead = n
    else:
        lead = Vector(LEAD_SIDES[s.custom_lead][1])
    if lead.length < 1e-9:
        lead = Vector((0.0, 0.0, -1.0))
    rot = lead.normalized().rotation_difference(Vector((0.0, 0.0, -1.0))).to_matrix()
    return rot @ m


# --------------------------------------------------------------------------
# Shapes
# --------------------------------------------------------------------------

def outline_mm(s):
    """2D outline of a built-in shape in millimetres, counter-clockwise."""
    n = s.segments
    if s.shape == 'ROUND':
        # Circumscribed, so a hole is never smaller than the size shown.
        r = s.size * 0.5 / math.cos(math.pi / n)
        return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n))
                for i in range(n)]
    if s.shape == 'BOX':
        w, h = s.size * 0.5, s.length * 0.5
        return [(-w, -h), (w, -h), (w, h), (-w, h)]
    if s.shape == 'HEX':
        r = s.size / math.sqrt(3.0)
        return [(r * math.cos(math.radians(60 * i)), r * math.sin(math.radians(60 * i)))
                for i in range(6)]
    # SLOT: length along X, round ends.
    r = s.size * 0.5
    half = max(s.length * 0.5 - r, 0.0)
    rc = r / math.cos(math.pi / n)
    k = max(n // 2, 3)
    pts = []
    for i in range(k + 1):
        a = -math.pi / 2 + math.pi * i / k
        pts.append((half + rc * math.cos(a), rc * math.sin(a)))
    for i in range(k + 1):
        a = math.pi / 2 + math.pi * i / k
        pts.append((-half + rc * math.cos(a), rc * math.sin(a)))
    return pts


def prism_bmesh(pts, z0, z1):
    """Closed prism over a CCW 2D outline, from z0 up to z1."""
    bm = bmesh.new()
    bottom = [bm.verts.new((x, y, z0)) for x, y in pts]
    top = [bm.verts.new((x, y, z1)) for x, y in pts]
    bm.faces.new(list(reversed(bottom)))
    bm.faces.new(top)
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bottom[i], bottom[j], top[j], top[i]))
    bm.normal_update()
    return bm


def _z_range(s, k):
    """Local Z span of the shape in Blender units."""
    if s.operation == 'CUT':
        return -s.depth * k, s.standoff * k
    return -s.standoff * k, s.depth * k


def shape_key(context, s):
    k = mm_to_bu(context)
    z0, z1 = _z_range(s, k)
    if s.shape == 'CUSTOM':
        src = s.custom_shape
        if src is None or src.type != 'MESH':
            return None
        m = lead_matrix(s)
        return "CUSTOM|%s|%d|%s|%s|%.5g" % (
            src.data.name, len(src.data.vertices),
            ",".join("%.5g" % v for row in m for v in row), s.operation, s.standoff * k)
    return "%s|%.5g|%.5g|%d|%.5g|%.5g" % (
        s.shape, s.size * k, s.length * k if s.shape in ('BOX', 'SLOT') else 0.0,
        s.segments if s.shape in ('ROUND', 'SLOT') else 0, z0, z1)


def _build_shape(context, s):
    k = mm_to_bu(context)
    if s.shape != 'CUSTOM':
        pts = [(x * k, y * k) for x, y in outline_mm(s)]
        z0, z1 = _z_range(s, k)
        return prism_bmesh(pts, z0, z1)
    src = s.custom_shape
    bm = bmesh.new()
    bm.from_mesh(src.data)
    m = lead_matrix(s)
    bm.transform(m.to_4x4())
    if m.determinant() < 0.0:  # mirrored: keep the faces pointing out
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    if bm.verts:
        co = np.array([v.co[:] for v in bm.verts])
        lo, hi = co.min(0), co.max(0)
        cx, cy = (lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5
        if s.operation == 'CUT':
            dz = s.standoff * k - hi[2]  # top just above the surface
        else:
            dz = -s.standoff * k - lo[2]  # bottom just under it
        bm.transform(Matrix.Translation((-cx, -cy, dz)))
    bm.normal_update()
    return bm


def shape_mesh(context, s):
    """Mesh for the current shape settings, shared by every stamp that uses
    the same settings."""
    key = shape_key(context, s)
    if key is None:
        return None
    for me in bpy.data.meshes:
        if me.get(MESH_KEY) == key:
            return me
    bm = _build_shape(context, s)
    me = bpy.data.meshes.new("Stamp Shape")
    bm.to_mesh(me)
    bm.free()
    me[MESH_KEY] = key
    return me


LEAD_ORDER = ('BOTTOM', 'TOP', 'FRONT', 'BACK', 'LEFT', 'RIGHT')


def lead_label(s):
    return "Picked face" if s.custom_lead == 'FACE' else LEAD_SIDES[s.custom_lead][0]


def next_lead(s, steps=1):
    """Step Into Surface through the six sides (and the picked face, once
    one has been picked)."""
    order = list(LEAD_ORDER) + (['FACE'] if s.get("custom_face_normal") is not None else [])
    i = order.index(s.custom_lead) if s.custom_lead in order else 0
    s.custom_lead = order[(i + steps) % len(order)]


def describe(s):
    if s.shape == 'ROUND':
        size = "Ø%.2f" % s.size
    elif s.shape == 'HEX':
        size = "hex %.2f" % s.size
    elif s.shape in ('BOX', 'SLOT'):
        size = "%.2f × %.2f" % (s.size, s.length)
    else:
        return "%s %s at %.0f%%, %s into the surface, turned %.0f°" % (
            "Cut" if s.operation == 'CUT' else "Add",
            s.custom_shape.name if s.custom_shape else "no shape", s.custom_scale,
            lead_label(s).lower(), math.degrees(s.spin))
    return "%s %s mm, %.2f %s, turned %.0f°" % (
        "Cut" if s.operation == 'CUT' else "Add", size, s.depth,
        "deep" if s.operation == 'CUT' else "high", math.degrees(s.spin))


# --------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------

def up_axis(target):
    return (target.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()


def stamp_matrix(point, normal, spin=0.0, up=Vector((0.0, 0.0, 1.0))):
    """World matrix for a stamp at ``point``: +Z along ``normal``, +Y towards
    ``up`` as far as the surface allows, then turned ``spin`` about Z."""
    z = Vector(normal).normalized()
    y = Vector(up) - z * Vector(up).dot(z)
    if y.length < 1e-6:
        alt = Vector((1.0, 0.0, 0.0))
        if abs(alt.dot(z)) > 0.9:
            alt = Vector((0.0, 1.0, 0.0))
        y = alt - z * alt.dot(z)
    y.normalize()
    x = y.cross(z)
    rot = Matrix((x, y, z)).transposed() @ Matrix.Rotation(spin, 3, 'Z')
    return Matrix.Translation(point) @ rot.to_4x4()


def stamp_collection(target, op, create=True):
    key = COLL_KEYS[op]
    coll = target.get(key)
    if isinstance(coll, bpy.types.Collection):
        return coll
    if not create:
        return None
    parent = bpy.data.collections.get(PARENT_COLL)
    if parent is None:
        parent = bpy.data.collections.new(PARENT_COLL)
    scene_root = bpy.context.scene.collection
    if parent.name not in scene_root.children:
        scene_root.children.link(parent)
    coll = bpy.data.collections.new("%s %s" % (target.name, "Cuts" if op == 'CUT' else "Adds"))
    coll.hide_render = True
    parent.children.link(coll)
    target[key] = coll
    return coll


def stamps_of(target, op=None):
    out = []
    for o in ([op] if op else ('CUT', 'ADD')):
        coll = stamp_collection(target, o, create=False)
        if coll is not None:
            out.extend(ob for ob in coll.objects if ob.get(STAMP_KEY))
    return out


# Watertight results by mesh: kept here, not on the mesh, because the panel
# asks while it draws and Blender forbids changing data then.
_watertight = {}


def is_watertight(obj):
    """Every edge has exactly two faces. Remembered per mesh until its
    vertex, edge or face count changes."""
    me = obj.data
    sig = (len(me.vertices), len(me.edges), len(me.polygons))
    key = me.as_pointer()
    cached = _watertight.get(key)
    if cached is not None and cached[0] == sig:
        return cached[1]
    if not me.edges:
        result = False
    else:
        edge_of_loop = np.empty(len(me.loops), dtype=np.int64)
        me.loops.foreach_get("edge_index", edge_of_loop)
        uses = np.bincount(edge_of_loop, minlength=len(me.edges))
        result = bool(np.all(uses == 2))
    if len(_watertight) > 256:
        _watertight.clear()
    _watertight[key] = (sig, result)
    return result


def pick_solver(target, choice):
    if choice != 'AUTO':
        return choice
    return 'MANIFOLD' if is_watertight(target) else 'EXACT'


def ensure_modifier(context, target, op):
    s = settings(context)
    name = MOD_NAMES[op]
    mod = target.modifiers.get(name)
    if mod is None:
        mod = target.modifiers.new(name=name, type='BOOLEAN')
    mod.operand_type = 'COLLECTION'
    mod.collection = stamp_collection(target, op)
    mod.operation = 'DIFFERENCE' if op == 'CUT' else 'UNION'
    mod.solver = pick_solver(target, s.solver)
    mod.show_viewport = s.live
    return mod


def add_stamp(context, target, matrix, mesh=None):
    """Place one stamp with the current settings at world ``matrix``."""
    s = settings(context)
    me = mesh or shape_mesh(context, s)
    if me is None:
        return None
    coll = stamp_collection(target, s.operation)
    ob = bpy.data.objects.new("Stamp", me)
    ob[STAMP_KEY] = s.operation
    ob.display_type = 'WIRE'
    ob.hide_render = True
    coll.objects.link(ob)
    # The parent inverse makes the stamp's world matrix exactly ``matrix``
    # whatever the model's scale, and it still follows the model if moved.
    ob.parent = target
    ob.matrix_parent_inverse = target.matrix_world.inverted()
    ob.matrix_basis = matrix
    ensure_modifier(context, target, s.operation)
    return ob


# --------------------------------------------------------------------------
# Surface queries
# --------------------------------------------------------------------------

class Surface:
    """World-space copy of the model, without its stamp booleans, for ray
    casts and fills."""

    def __init__(self, context, target):
        saved = []
        for name in MOD_NAMES.values():
            mod = target.modifiers.get(name)
            if mod is not None:
                saved.append((mod, mod.show_viewport))
                mod.show_viewport = False
        try:
            depsgraph = context.evaluated_depsgraph_get()
            depsgraph.update()
            bm = bmesh.new()
            bm.from_object(target.evaluated_get(depsgraph), depsgraph)
        finally:
            for mod, shown in saved:
                mod.show_viewport = shown
        bm.transform(target.matrix_world)
        bm.normal_update()
        bm.faces.ensure_lookup_table()
        self.bm = bm
        self.bvh = BVHTree.FromBMesh(bm)
        # Face selection is only meaningful if modifiers kept the faces.
        polys = target.data.polygons
        self.selection_usable = len(polys) == len(bm.faces)
        if self.selection_usable:
            sel = np.zeros(len(polys), dtype=bool)
            polys.foreach_get("select", sel)
            self.selected = sel
        else:
            self.selected = np.zeros(len(bm.faces), dtype=bool)

    def free(self):
        self.bm.free()

    def has_selection(self):
        return bool(self.selected.any())

    def ray(self, origin, direction):
        """First hit along a ray: (point, normal facing the ray, face index)."""
        loc, normal, index, _dist = self.bvh.ray_cast(origin, direction)
        if loc is None:
            return None
        if normal.dot(direction) > 0.0:
            normal = -normal
        return loc, normal, index


def scatter_points(surface, spacing, seed=0, selected_only=True):
    """Points spread over the (selected) faces, no two closer than
    ``spacing``: (point, normal) pairs."""
    faces = [f for f in surface.bm.faces
             if not selected_only or surface.selected[f.index]]
    if not faces or spacing <= 0.0:
        return []
    tris = []
    for f in faces:
        vs = [v.co for v in f.verts]
        for i in range(1, len(vs) - 1):
            area = ((vs[i] - vs[0]).cross(vs[i + 1] - vs[0])).length * 0.5
            if area > 0.0:
                tris.append((vs[0], vs[i], vs[i + 1], f.normal))
    if not tris:
        return []
    cum, total = [], 0.0
    for a, b, c, _n in tris:
        total += ((b - a).cross(c - a)).length * 0.5
        cum.append(total)
    rng = random.Random(seed)
    tries = int(min(400000, max(200, 30.0 * total / (spacing * spacing))))
    cell = spacing
    grid = {}
    out = []
    sq = spacing * spacing
    for _ in range(tries):
        a, b, c, n = tris[min(bisect.bisect_left(cum, rng.random() * total), len(tris) - 1)]
        u, v = rng.random(), rng.random()
        if u + v > 1.0:
            u, v = 1.0 - u, 1.0 - v
        p = a + (b - a) * u + (c - a) * v
        key = (int(math.floor(p.x / cell)), int(math.floor(p.y / cell)),
               int(math.floor(p.z / cell)))
        near = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for q in grid.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        if (q - p).length_squared < sq:
                            near = True
                            break
                    if near:
                        break
                if near:
                    break
            if near:
                break
        if near:
            continue
        grid.setdefault(key, []).append(p)
        out.append((p, n.copy()))
        if len(out) >= MAX_FILL:
            break
    return out


def ring_points(surface, target, spacing, row_spacing, stagger=True, selected_only=True):
    """Rows of points round the model's own Z axis: (point, normal) pairs.

    Each ring is cast from outside towards the axis, so it lands on the
    outside wall. The number round each ring follows its circumference."""
    mw = target.matrix_world
    axis = up_axis(target)
    xdir = (mw.to_3x3() @ Vector((1.0, 0.0, 0.0)))
    xdir = (xdir - axis * xdir.dot(axis)).normalized()
    ydir = axis.cross(xdir)
    verts = [v.co for v in surface.bm.verts]
    if not verts:
        return []
    centre = sum(verts, Vector()) / len(verts)
    heights = [(v - centre).dot(axis) for v in verts]
    reach = max((v - centre).length for v in verts) * 2.0 + 1.0
    use_sel = selected_only and surface.has_selection()
    if use_sel:
        hs = [(v.co - centre).dot(axis) for f in surface.bm.faces
              if surface.selected[f.index] for v in f.verts]
        lo, hi = min(hs), max(hs)
    else:
        lo, hi = min(heights) + row_spacing * 0.5, max(heights) - row_spacing * 0.5
    if hi < lo:
        lo = hi = (lo + hi) * 0.5
    rows = int(math.floor((hi - lo) / row_spacing + 1e-9)) + 1
    first = (lo + hi) * 0.5 - (rows - 1) * row_spacing * 0.5

    def cast(h, angle):
        d = xdir * math.cos(angle) + ydir * math.sin(angle)
        origin = centre + axis * h + d * reach
        hit = surface.ray(origin, -d)
        if hit is None:
            return None
        loc, normal, index = hit
        if use_sel and not surface.selected[index]:
            return None
        return loc, normal

    out = []
    for r in range(rows):
        h = first + r * row_spacing
        radii = []
        for k in range(8):
            hit = cast(h, 2.0 * math.pi * k / 8)
            if hit is not None:
                p = hit[0] - centre
                radii.append((p - axis * p.dot(axis)).length)
        if not radii:
            continue
        circ = 2.0 * math.pi * (sum(radii) / len(radii))
        n = max(1, int(round(circ / spacing)))
        shift = 0.5 if (stagger and r % 2) else 0.0
        for i in range(n):
            hit = cast(h, 2.0 * math.pi * (i + shift) / n)
            if hit is not None:
                out.append(hit)
            if len(out) >= MAX_FILL:
                return out
    return out


# --------------------------------------------------------------------------
# Interactive session (the modal operator drives this)
# --------------------------------------------------------------------------

class StampSession:
    """Hover, place and undo stamps on one model. Kept apart from the modal
    operator so it can be tested without a window."""

    def __init__(self, context, target):
        self.context = context
        self.target = target
        self.surface = Surface(context, target)
        self.placed = []
        self.hit = None  # (point, normal)
        self.view_dir = None
        me = shape_mesh(context, settings(context))
        self.ghost = bpy.data.objects.new(GHOST_NAME, me)
        self.ghost[GHOST_KEY] = True
        self.ghost.display_type = 'WIRE'
        self.ghost.show_in_front = True
        self.ghost.hide_render = True
        context.scene.collection.objects.link(self.ghost)
        self._linked = None
        self.preview = True
        self.sync()

    def matrix(self):
        if self.hit is None:
            return None
        s = settings(self.context)
        point, normal = self.hit
        if s.align == 'VIEW' and self.view_dir is not None:
            normal = -self.view_dir
        return stamp_matrix(point, normal, s.spin, up_axis(self.target))

    def hover(self, origin, direction, preview=True):
        """Move the preview to where a ray hits the model. With ``preview``
        off it is only drawn, not cut, which keeps moving it fast on heavy
        models."""
        self.view_dir = Vector(direction).normalized()
        hit = self.surface.ray(Vector(origin), self.view_dir)
        self.hit = None if hit is None else (hit[0], hit[1])
        self.preview = preview
        self.sync()
        return self.hit is not None

    def sync(self):
        """Match the preview to the settings and the last hover."""
        s = settings(self.context)
        me = shape_mesh(self.context, s)
        if me is not None and self.ghost.data is not me:
            self.ghost.data = me
        m = self.matrix()
        want = None
        if m is not None and me is not None:
            self.ghost.matrix_world = m
            if s.live and self.preview:
                want = stamp_collection(self.target, s.operation)
                ensure_modifier(self.context, self.target, s.operation)
        self.ghost.hide_viewport = m is None or me is None
        if want is not self._linked:
            if self._linked is not None and self.ghost.name in self._linked.objects:
                self._linked.objects.unlink(self.ghost)
            if want is not None:
                want.objects.link(self.ghost)
            self._linked = want

    def place(self):
        m = self.matrix()
        if m is None:
            return None
        ob = add_stamp(self.context, self.target, m)
        if ob is not None:
            self.placed.append(ob)
        return ob

    def undo_last(self):
        if not self.placed:
            return False
        ob = self.placed.pop()
        bpy.data.objects.remove(ob)
        return True

    def adjust(self, what, steps):
        s = settings(self.context)
        if what == 'SIZE':
            f = 1.05 ** steps
            if s.shape == 'CUSTOM':
                s.custom_scale = max(0.1, s.custom_scale * f)
            else:
                s.size = max(0.05, s.size * f)
                s.length = max(0.05, s.length * f)
        elif what == 'TURN':
            s.spin = (s.spin + math.radians(15.0) * steps) % (2.0 * math.pi)
        elif what == 'DEPTH':
            s.depth = max(0.1, s.depth + 0.5 * steps)
        self.sync()

    def finish(self):
        if self._linked is not None and self.ghost.name in self._linked.objects:
            self._linked.objects.unlink(self.ghost)
        self._linked = None
        bpy.data.objects.remove(self.ghost)
        self.ghost = None
        self.surface.free()
        return len(self.placed)


# --------------------------------------------------------------------------
# Operators
# --------------------------------------------------------------------------

NAV_EVENTS = {'MIDDLEMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEROTATE', 'MOUSESMARTZOOM',
              'NUMPAD_0', 'NUMPAD_1', 'NUMPAD_2', 'NUMPAD_3', 'NUMPAD_4', 'NUMPAD_5',
              'NUMPAD_6', 'NUMPAD_7', 'NUMPAD_8', 'NUMPAD_9', 'NUMPAD_PERIOD',
              'NUMPAD_PLUS', 'NUMPAD_MINUS', 'HOME', 'TIMER', 'TIMER_REPORT'}


def _over_ui(area, event):
    """True if the mouse is over a panel, header or toolbar of ``area``, or
    outside it: let those events through so the sidebar stays usable."""
    x, y = event.mouse_x, event.mouse_y
    if not (area.x <= x < area.x + area.width and area.y <= y < area.y + area.height):
        return True
    for r in area.regions:
        if r.type != 'WINDOW' and r.width > 1 and r.height > 1 and \
                r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
            return True
    return False


def _mouse_ray(region, rv3d, x, y):
    """World (origin, direction) under window coordinates x, y."""
    co = (x - region.x, y - region.y)
    return (view3d_utils.region_2d_to_origin_3d(region, rv3d, co),
            view3d_utils.region_2d_to_vector_3d(region, rv3d, co))


HELP = ("Click: place  •  Ctrl+Wheel: size  •  Shift+Wheel: turn  •  Alt+Wheel: depth  •  "
        "F: brush side in  •  E: pick brush face  •  Shift+Alt+D: settings  •  "
        "Tab: cut/add  •  Backspace: remove last  •  Esc / Right-click / Enter: done")


class DOTSBENCH_OT_stamp(bpy.types.Operator):
    """Click on the model to place the shape; the cut shows as you go"""
    bl_idname = "dots_bench.stamp"
    bl_label = "Stamp"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.area is None or context.area.type != 'VIEW_3D' or context.mode != 'OBJECT':
            return False
        if get_target(context) is None:
            s = settings(context)
            if is_brush(context, s.target or context.active_object):
                cls.poll_message_set("The selected object is the brush shape: set "
                                     "Stamp Onto to the model")
            else:
                cls.poll_message_set("Select the model, or set Stamp Onto")
            return False
        return True

    def invoke(self, context, event):
        target = get_target(context)
        s = settings(context)
        if s.shape == 'CUSTOM' and (s.custom_shape is None or s.custom_shape.type != 'MESH'):
            self.report({'ERROR'}, "Choose a Brush Shape for the custom shape")
            return {'CANCELLED'}
        self.area = context.area
        self.region = next((r for r in context.area.regions if r.type == 'WINDOW'), None)
        self.rv3d = context.space_data.region_3d
        if self.region is None:
            return {'CANCELLED'}
        self.session = StampSession(context, target)
        self.timer = context.window_manager.event_timer_add(0.1, window=context.window)
        self.mouse = None
        self.still = 0  # timer ticks since the mouse last moved
        self.picking = False  # E: the next click picks a face of the brush
        self._status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _status(self, context):
        s = settings(context)
        if self.picking:
            self.area.header_text_set("Click the face of %s that goes into the model  •  "
                                      "Esc: back to stamping" % s.custom_shape.name)
        else:
            self.area.header_text_set("Stamp on %s: %s" % (self.session.target.name,
                                                           describe(s)))
        context.workspace.status_text_set(HELP)

    def _hover(self, context, preview):
        if self.mouse is None:
            return
        origin, direction = _mouse_ray(self.region, self.rv3d, *self.mouse)
        self.session.hover(origin, direction, preview)

    def _end(self, context):
        context.window_manager.event_timer_remove(self.timer)
        self.area.header_text_set(None)
        context.workspace.status_text_set(None)
        n = self.session.finish()
        self.area.tag_redraw()
        self.report({'INFO'}, "Placed %d stamp%s" % (n, "" if n == 1 else "s"))

    def modal(self, context, event):
        self.area.tag_redraw()
        if event.type == 'TIMER':
            # Settings may have changed in the sidebar, or the view moved
            # (SpaceMouse): follow both. Cut the preview once the mouse has
            # rested for a moment.
            self.still += 1
            self._hover(context, self.still >= 2)
            self._status(context)
            return {'PASS_THROUGH'}
        if event.type.startswith('NDOF') or event.type in NAV_EVENTS:
            return {'PASS_THROUGH'}
        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            self.mouse = (event.mouse_x, event.mouse_y)
            self.still = 0
            if _over_ui(self.area, event):
                return {'PASS_THROUGH'}
            self._hover(context, False)
            return {'RUNNING_MODAL'}
        if _over_ui(self.area, event):
            return {'PASS_THROUGH'}
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            step = 1 if event.type == 'WHEELUPMOUSE' else -1
            if event.ctrl:
                self.session.adjust('SIZE', step)
            elif event.shift:
                self.session.adjust('TURN', step)
            elif event.alt:
                self.session.adjust('DEPTH', step)
            else:
                return {'PASS_THROUGH'}  # zoom
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if self.picking:
            if event.type == 'LEFTMOUSE':
                ray = _mouse_ray(self.region, self.rv3d, event.mouse_x, event.mouse_y)
                if pick_face(context, *ray):
                    self.picking = False
                    self.session.sync()
                    self.report({'INFO'}, "That face now goes into the model")
                else:
                    self.report({'WARNING'}, "Not over %s: click a face of the brush shape"
                                % settings(context).custom_shape.name)
            elif event.type in {'ESC', 'RIGHTMOUSE', 'E'}:
                self.picking = False
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type == 'E' and not (event.ctrl or event.alt or event.shift or event.oskey):
            if settings(context).shape == 'CUSTOM':
                self.picking = True
                self._status(context)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            if self.session.place() is None:
                self.report({'WARNING'}, "Not over %s: stamps go on that model (pick "
                            "another in the Stamp Onto field)" % self.session.target.name)
            return {'RUNNING_MODAL'}
        if is_hotkey(event):
            # Pause: a pop-up can't share the mouse with this tool, so end
            # the session (stamps stay) and open the settings dialog; its
            # Stamp button carries on.
            self._end(context)
            _open_later(context.window, self.area, self.region)
            return {'FINISHED'}
        if event.type == 'F' and not (event.ctrl or event.alt or event.oskey):
            s = settings(context)
            if s.shape == 'CUSTOM':
                next_lead(s, -1 if event.shift else 1)
                self.session.sync()
                self._status(context)
            return {'RUNNING_MODAL'}
        if event.type == 'TAB':
            s = settings(context)
            s.operation = 'ADD' if s.operation == 'CUT' else 'CUT'
            self.session.sync()
            self._status(context)
            return {'RUNNING_MODAL'}
        if event.type in {'BACK_SPACE', 'DEL'} or (event.type == 'Z' and event.ctrl):
            self.session.undo_last()
            return {'RUNNING_MODAL'}
        if event.type in {'ESC', 'RIGHTMOUSE', 'RET', 'NUMPAD_ENTER', 'SPACE'}:
            self._end(context)
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


def _open_later(window, area, region):
    """Open the stamp settings dialog once the current operator has finished."""
    def go():
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                bpy.ops.dots_bench.stamp_settings('INVOKE_DEFAULT')
        except (ReferenceError, RuntimeError, TypeError):
            pass  # the window or area went away
        return None
    bpy.app.timers.register(go, first_interval=0.01)


def pick_face(context, origin, direction):
    """Point Into Surface at the face of the brush shape under a world ray.
    Returns True on a hit."""
    s = settings(context)
    src = s.custom_shape
    if src is None or src.type != 'MESH':
        return False
    inv = src.matrix_world.inverted_safe()
    o = inv @ Vector(origin)
    d = (inv.to_3x3() @ Vector(direction)).normalized()
    hit, _loc, normal, _index = src.ray_cast(o, d)
    if not hit:
        return False
    s.custom_face_normal = normal.normalized()
    s.custom_lead = 'FACE'
    return True


class DOTSBENCH_OT_stamp_pick_face(bpy.types.Operator):
    """Click the face of the brush shape that should go into the model"""
    bl_idname = "dots_bench.stamp_pick_face"
    bl_label = "Pick Face"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        s = settings(context)
        if s.custom_shape is None:
            cls.poll_message_set("Choose a Brush Shape first")
            return False
        return context.mode == 'OBJECT'

    def invoke(self, context, event):
        area, region = None, None
        if context.area is not None and context.area.type == 'VIEW_3D':
            area = context.area
        else:
            area = next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None)
        if area is not None:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        if region is None:
            self.report({'ERROR'}, "Needs a 3D Viewport")
            return {'CANCELLED'}
        self.area, self.region = area, region
        self.rv3d = area.spaces.active.region_3d
        src = settings(context).custom_shape
        area.header_text_set("Click the face of %s that goes into the model  •  "
                             "Esc: cancel" % src.name)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _done(self, context):
        self.area.header_text_set(None)
        self.area.tag_redraw()

    def modal(self, context, event):
        if event.type.startswith('NDOF') or event.type in NAV_EVENTS or \
                event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'WHEELUPMOUSE',
                               'WHEELDOWNMOUSE'} or _over_ui(self.area, event):
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            if not pick_face(context, *_mouse_ray(self.region, self.rv3d, event.mouse_x,
                                                  event.mouse_y)):
                self.report({'WARNING'}, "Not over %s: click a face of the brush shape"
                            % settings(context).custom_shape.name)
                return {'RUNNING_MODAL'}
            self.report({'INFO'}, "That face now goes into the model")
            self._done(context)
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'}:
            self._done(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


def _leave_edit_mode(context, target):
    if context.mode != 'OBJECT':
        target.update_from_editmode()
        bpy.ops.object.mode_set(mode='OBJECT')


class DOTSBENCH_OT_stamp_fill(bpy.types.Operator):
    """Fill the selected faces (or the whole model) with stamps"""
    bl_idname = "dots_bench.stamp_fill"
    bl_label = "Fill With Stamps"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return get_target(context) is not None

    def execute(self, context):
        s = settings(context)
        target = get_target(context)
        if s.shape == 'CUSTOM' and (s.custom_shape is None or s.custom_shape.type != 'MESH'):
            self.report({'ERROR'}, "Choose a Brush Shape for the custom shape")
            return {'CANCELLED'}
        _leave_edit_mode(context, target)
        k = mm_to_bu(context)
        surface = Surface(context, target)
        try:
            use_sel = surface.has_selection()
            if not surface.selection_usable and target.data.polygons and \
                    any(p.select for p in target.data.polygons):
                self.report({'WARNING'}, "Modifiers change the faces, so the selection "
                            "can't be used: filling the whole model")
            if s.fill_pattern == 'SCATTER':
                pts = scatter_points(surface, s.spacing * k, s.seed, use_sel)
            else:
                pts = ring_points(surface, target, s.spacing * k, s.row_spacing * k,
                                  s.stagger, use_sel)
        finally:
            surface.free()
        if not pts:
            self.report({'WARNING'}, "No room for stamps there")
            return {'CANCELLED'}
        me = shape_mesh(context, s)
        up = up_axis(target)
        for p, n in pts:
            add_stamp(context, target, stamp_matrix(p, n, s.spin, up), me)
        msg = "Placed %d stamps" % len(pts)
        if len(pts) >= MAX_FILL:
            msg += " (the most at once; raise the spacing)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_stamp_apply(bpy.types.Operator):
    """Make the stamps part of the mesh. The stamps are kept, hidden, in their
    collection"""
    bl_idname = "dots_bench.stamp_apply"
    bl_label = "Apply Stamps"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        t = get_target(context)
        return t is not None and any(t.modifiers.get(n) for n in MOD_NAMES.values())

    def execute(self, context):
        target = get_target(context)
        _leave_edit_mode(context, target)
        before = len(target.data.polygons)
        applied = 0
        for op, name in MOD_NAMES.items():
            mod = target.modifiers.get(name)
            if mod is None:
                continue
            mod.show_viewport = True
            with context.temp_override(object=target, active_object=target,
                                       selected_objects=[target]):
                bpy.ops.object.modifier_apply(modifier=name)
            applied += 1
            coll = stamp_collection(target, op, create=False)
            if coll is not None:
                coll.name = coll.name + " (applied)"
                coll.hide_viewport = True
                del target[COLL_KEYS[op]]
        if applied and len(target.data.polygons) == 0 and before:
            self.report({'ERROR'}, "The boolean emptied the model. Undo, then try the "
                        "Exact solver or make the model watertight")
            return {'FINISHED'}
        self.report({'INFO'}, "Stamps applied to %s" % target.name)
        return {'FINISHED'}


class DOTSBENCH_OT_stamp_clear(bpy.types.Operator):
    """Delete every stamp on the model and its stamp booleans"""
    bl_idname = "dots_bench.stamp_clear"
    bl_label = "Clear Stamps"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return get_target(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        target = get_target(context)
        n = 0
        for op, name in MOD_NAMES.items():
            mod = target.modifiers.get(name)
            if mod is not None:
                target.modifiers.remove(mod)
            coll = stamp_collection(target, op, create=False)
            if coll is not None:
                for ob in list(coll.objects):
                    if ob.get(STAMP_KEY):
                        bpy.data.objects.remove(ob)
                        n += 1
                bpy.data.collections.remove(coll)
                del target[COLL_KEYS[op]]
        self.report({'INFO'}, "Removed %d stamps" % n)
        return {'FINISHED'}


class DOTSBENCH_OT_stamp_select(bpy.types.Operator):
    """Select the model's stamps, to move or delete some"""
    bl_idname = "dots_bench.stamp_select"
    bl_label = "Select Stamps"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return get_target(context) is not None and context.mode == 'OBJECT'

    def execute(self, context):
        target = get_target(context)
        stamps = stamps_of(target)
        for o in context.selected_objects:
            o.select_set(False)
        for ob in stamps:
            if ob.visible_get():
                ob.select_set(True)
        if stamps:
            context.view_layer.objects.active = stamps[-1]
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Panel
# --------------------------------------------------------------------------

class DOTSBENCH_PT_stamp(BenchPanel, bpy.types.Panel):
    bl_label = "Stamp & Cut"
    bench_area = 'STAMP'

    def draw(self, context):
        s = settings(context)
        layout = self.layout
        col = layout.column(align=True)
        col.prop(s, "target")
        target = get_target(context)
        if s.target is None:
            if target is None and is_brush(context, context.active_object):
                sub = col.column(align=True)
                sub.alert = True
                sub.label(text="Selected object is the brush shape:", icon='ERROR')
                sub.label(text="set Stamp Onto to the model.")
            else:
                col.label(text="Stamp onto: %s" % (target.name if target else
                                                   "nothing selected"), icon='INFO')

        draw_stamp_settings(layout, context)

        col = layout.column(align=True)
        col.scale_y = 1.4
        col.operator("dots_bench.stamp", icon='BRUSH_DATA')
        col = layout.column(align=True)
        col.label(text="Click to place, Esc when done.")
        col.label(text="Ctrl / Shift / Alt + Wheel: size, turn, depth.")
        if s.shape == 'CUSTOM':
            col.label(text="F: next brush side into the surface.")
            col.label(text="E, then click the brush: that face goes in.")
        col.label(text="Shift + Alt + D: pause, settings at the mouse.")
        col.label(text="Stamps are exact size: scale the model first.")

        row = layout.row(align=True)
        row.prop(s, "live")
        row.prop(s, "solver", text="")

        if target is not None:
            cuts, adds = len(stamps_of(target, 'CUT')), len(stamps_of(target, 'ADD'))
            box = layout.box()
            box.label(text="%s: %d cut%s, %d add%s" % (
                target.name, cuts, "" if cuts == 1 else "s", adds, "" if adds == 1 else "s"))
            if s.solver == 'AUTO' and target.type == 'MESH' and                     pick_solver(target, 'AUTO') == 'EXACT':
                col = box.column(align=True)
                col.alert = True
                col.label(text="Not watertight: using the slow", icon='ERROR')
                col.label(text="Exact solver. Remesh the model,")
                col.label(text="or turn Live Result off.")
            row = box.row(align=True)
            row.operator("dots_bench.stamp_select", text="Select", icon='RESTRICT_SELECT_OFF')
            row.operator("dots_bench.stamp_clear", text="Clear", icon='X')
            box.operator("dots_bench.stamp_apply", icon='CHECKMARK')


class DOTSBENCH_PT_stamp_fill(BenchPanel, bpy.types.Panel):
    bl_label = "Fill an Area"
    bl_parent_id = "DOTSBENCH_PT_stamp"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        draw_fill(self.layout, context)


def draw_fill(layout, context):
    """Fill settings and button, shared by the sidebar and the pop-out."""
    s = settings(context)
    col = layout.column(align=True)
    col.label(text="Select faces in Edit Mode to fill")
    col.label(text="just them; otherwise the whole model.")
    layout.prop(s, "fill_pattern", expand=True)
    col = layout.column(align=True)
    col.prop(s, "spacing")
    if s.fill_pattern == 'RINGS':
        col.prop(s, "row_spacing")
        col.prop(s, "stagger")
        col.label(text="Rings go round the model's Z axis.")
    else:
        col.prop(s, "seed")
    layout.operator("dots_bench.stamp_fill", icon='STICKY_UVS_DISABLE')


classes = (
    StampSettings,
    DOTSBENCH_OT_stamp,
    DOTSBENCH_OT_stamp_fill,
    DOTSBENCH_OT_stamp_apply,
    DOTSBENCH_OT_stamp_clear,
    DOTSBENCH_OT_stamp_select,
    DOTSBENCH_OT_stamp_pick_face,
    DOTSBENCH_PT_stamp,
    DOTSBENCH_PT_stamp_fill,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.dots_bench_stamp = PointerProperty(type=StampSettings)


def unregister():
    del bpy.types.Scene.dots_bench_stamp
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
