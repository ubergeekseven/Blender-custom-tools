"""Sprue trees for lost-wax casting.

Each wax pattern (the selected objects, or the master) is fed at its
thickest part: metal shrinks as it cools, and the thickest part must be the
last to freeze, fed from the runner. The runner is at least as thick as that
section (within the limits you set), leaves the pattern straight out, then
rises to the trunk at the angle you set, so metal runs downhill into the
pattern. The trunk rises to the pour cup. Vents run straight up from every
other high point of a pattern, where air would be trapped.

The tree is one object, cut to fit flush against the patterns. The panel
gives the flask the tree needs, the investment to mix for it and the metal
for one pour.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import analysis, box, calc
from .settings import get_master, material_info, settings
from ..core.units import bu_to_mm, mm_to_bu

ROLE_NAME = 'WAX_TREE'
Z = Vector((0.0, 0.0, 1.0))
# Investment: powder to water by weight, and the mixed slurry's density.
INVESTMENT = (1.6, 100.0, 38.0)


def _feed_directions():
    """Directions a runner may leave a pattern in: sideways or upwards, so
    metal from the trunk above never has to climb into the pattern."""
    out = []
    for el in (0.0, 0.5, 1.0):
        ring = 1 if el == 1.0 else 8
        for a in range(ring):
            ang = a * 2.0 * math.pi / ring
            c = math.cos(el)
            out.append(Vector((c * math.cos(ang), c * math.sin(ang), math.sin(el)))
                       if el < 1.0 else Z.copy())
    out[-1] = Z.copy()
    return out


def thickest_point(m, samples=2000):
    """(point, outward normal, thickness) where the pattern's thickest
    section reaches the surface sideways or upwards. The thickest section is
    the biggest ball that fits inside, found at the middle of straight-in
    rays."""
    co = np.concatenate([m.co, m.centers])
    nrm = np.concatenate([m.vertex_normals, m.normals])
    idx = np.arange(len(co))
    if len(idx) > samples:
        idx = idx[np.linspace(0, len(idx) - 1, samples).astype(int)]
    eps = m.size * 1e-4 + 1e-7
    best_mid, best_r = None, -1.0
    for i in idx:
        n = Vector(nrm[i])
        if n.length == 0:
            continue
        p = Vector(co[i])
        hit = m.bvh.ray_cast(p - n * eps, -n)
        if hit[0] is None or hit[3] < eps:
            continue
        mid = (p + hit[0]) * 0.5
        near = m.bvh.find_nearest(mid)
        if near[0] is not None and near[3] > best_r:
            best_mid, best_r = mid, near[3]
    if best_mid is None:
        raise ValueError("Couldn't measure the pattern's thickness: is it closed?")
    # Climb to the middle of the biggest ball: step away from the nearest
    # surface while that gets further from it.
    step = best_r * 0.5
    for _ in range(40):
        near = m.bvh.find_nearest(best_mid)
        away = best_mid - near[0]
        if away.length < 1e-12:
            break
        cand = best_mid + away.normalized() * step
        got = m.bvh.find_nearest(cand)
        inside = m.bvh.ray_cast(cand, Z)[0] is not None
        if got[0] is not None and inside and got[3] > best_r:
            best_mid, best_r = cand, got[3]
        else:
            step *= 0.5
            if step < m.size * 1e-4:
                break
    best = None
    for d in _feed_directions():
        hit = m.bvh.ray_cast(best_mid, d)
        if hit[0] is not None and (best is None or hit[3] < best[2]):
            n = Vector(hit[1])
            best = (Vector(hit[0]), n if n.dot(d) > 0 else -n, hit[3])
    if best is None:
        raise ValueError("Couldn't find where to feed the pattern: is it closed?")
    return best[0], best[1], 2.0 * best_r


def patterns(context):
    """The wax patterns: the selected meshes that aren't plan objects, or
    the master."""
    from .ops import ROLE
    out = [o for o in context.selected_objects if o.type == 'MESH' and not o.get(ROLE)
           and not any(o.get(k) for k in ("ps_cut_plane", "ps_pin_marker", "ps_stamp"))]
    if not out:
        master = get_master(context)
        out = [master] if master is not None else []
    return out


def _rod(bm, a, b, r, segments=16):
    """Cylinder from ``a`` to ``b`` of radius ``r`` into ``bm``."""
    a, b = Vector(a), Vector(b)
    d = b - a
    if d.length < 1e-9:
        return
    rot = Z.rotation_difference(d.normalized()).to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=r, radius2=r,
                          depth=d.length, matrix=Matrix.Translation((a + b) * 0.5) @ rot)


class TreeResult:
    def __init__(self):
        self.tree = None
        self.feeds = []          # (pattern name, runner diameter mm, thickness mm)
        self.vents = 0
        self.skipped = 0
        self.flask = (0.0, 0.0)  # diameter, height (world units)
        self.wax = 0.0           # patterns and tree, world units cubed
        self.investment = 0.0


def build_tree(context, master, objs, s):
    from .ops import ROLE, plan_collection, remove_plan_objects
    k = mm_to_bu(context)
    remove_plan_objects(master, ROLE_NAME)
    result = TreeResult()
    temp = []

    def tool(name, bm):
        obj = box._object(context, name, bm)
        obj.hide_viewport = obj.hide_render = True
        temp.append(obj)
        return obj

    try:
        feeds = []
        masters = []
        for obj in objs:
            m = analysis.Master(context, obj)
            if not len(m.tris):
                raise ValueError("%s has no faces" % obj.name)
            p, n, t = thickest_point(m)
            d = min(max(t * s.wax_feed_ratio, s.wax_min_feed * k), s.wax_max_feed * k)
            feeds.append((obj, m, p, n, d))
            masters.append(m)
            result.feeds.append((obj.name, d / k, t / k))
        r_max = max(d for *_x, d in feeds) * 0.5
        trunk_r = max(s.wax_trunk_d * 0.5 * k, r_max * 1.25)
        # Runners leave each pattern straight out, then rise to the trunk.
        stubs = [p + n * (d * 1.5) for _o, _m, p, n, d in feeds]
        if len(feeds) == 1:
            axis = Vector((stubs[0].x, stubs[0].y, 0.0))
        else:
            axis = Vector((sum(q.x for q in stubs) / len(stubs),
                           sum(q.y for q in stubs) / len(stubs), 0.0))
        slope = math.tan(s.wax_angle)
        joins = []
        for q in stubs:
            run = (Vector((q.x, q.y, 0.0)) - axis).length
            joins.append(Vector((axis.x, axis.y, q.z + max(run - trunk_r, 0.0) * slope)))
        hi = max(float(m.hi[2]) for m in masters)
        z_cup = max(max(j.z for j in joins) + trunk_r * 2.0, hi + trunk_r)
        z_low = min(j.z for j in joins) - trunk_r
        cup_r = max(s.wax_cup_d * 0.5 * k, trunk_r * 1.5)
        cup_h = max((cup_r - trunk_r) * 1.2, 5.0 * k)

        # Trunk and cup are separate solids, joined below with the rest.
        tb = bmesh.new()
        _rod(tb, (axis.x, axis.y, z_low), (axis.x, axis.y, z_cup + cup_h * 0.2), trunk_r, 32)
        cup = bmesh.new()
        bmesh.ops.create_cone(cup, cap_ends=True, segments=48, radius1=trunk_r, radius2=cup_r,
                              depth=cup_h,
                              matrix=Matrix.Translation((axis.x, axis.y, z_cup + cup_h * 0.5)))
        parts = [tool("cup", cup)]
        for (obj, m, p, n, d), q, j in zip(feeds, stubs, joins):
            r = d * 0.5
            a = bmesh.new()
            _rod(a, p - n * min(r, 1.0 * k), q, r)
            parts.append(tool("stub", a))
            if (j - q).length > 1e-6:
                b = bmesh.new()
                _rod(b, q, j, r)
                parts.append(tool("runner", b))
            ball = bmesh.new()
            bmesh.ops.create_uvsphere(ball, u_segments=16, v_segments=8, radius=r,
                                      matrix=Matrix.Translation(q))
            parts.append(tool("elbow", ball))
        # Vents from the other high points.
        vent_r = s.wax_vent_d * 0.5 * k
        for (obj, m, p, n, d) in feeds:
            for v in analysis.air_traps(m, (0.0, 0.0, 1.0), max(d, s.trap_radius * k)):
                v = Vector(v)
                if (v - p).length < d * 2.0:
                    continue   # the feed is here
                blocked = any(mm.bvh.ray_cast(v + Z * (mm.size * 1e-4 + 1e-6), Z)[0]
                              is not None for mm in masters)
                if blocked:
                    result.skipped += 1
                    continue
                vb = bmesh.new()
                _rod(vb, v - Z * min(vent_r, 0.5 * k), (v.x, v.y, z_cup + cup_h), vent_r, 12)
                parts.append(tool("vent", vb))
                result.vents += 1
        tree = box._object(context, "%s Sprue Tree" % master.name, tb, plan_collection(master))
        result.tree = tree
        box._cut(context, tree, [('UNION', o) for o in parts] +
                 [('DIFFERENCE', o) for o in objs], 'MANIFOLD')
        tree[ROLE] = ROLE_NAME
        tree[box.PART] = 'TREE'
        # Flask, investment and wax.
        pts = [np.array([v.co[:] for v in tree.data.vertices])] + [m.co for m in masters]
        pts = np.concatenate(pts)
        gap = s.wax_flask_gap * k
        radius = float(np.hypot(pts[:, 0] - axis.x, pts[:, 1] - axis.y).max()) + gap
        top = z_cup + cup_h
        height = top - float(pts[:, 2].min()) + gap
        result.flask = (2 * radius, height)
        result.wax = calc.mesh_volume(tree.data) + sum(
            calc.world_volume(context, o) for o in objs)
        result.investment = max(math.pi * radius ** 2 * height - result.wax, 0.0)
    except Exception:
        if result.tree is not None:
            box._remove(result.tree)
        raise
    finally:
        for obj in temp:
            box._remove(obj)
    return result


def investment_needs(s, volume_mm3):
    density, a, b = INVESTMENT
    return calc.needs(volume_mm3, density, a, b, 'WEIGHT', s.waste)


class DOTSBENCH_OT_mold_wax_tree(bpy.types.Operator):
    """Make a sprue tree for lost-wax casting: a runner to the thickest part
    of each selected pattern, a trunk, a pour cup and vents"""
    bl_idname = "dots_bench.mold_wax_tree"
    bl_label = "Build Sprue Tree"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            return False
        if not patterns(context):
            cls.poll_message_set("Select the wax patterns")
            return False
        return True

    def execute(self, context):
        s = settings(context)
        objs = patterns(context)
        master = get_master(context) or objs[0]
        if master not in objs:
            master = objs[0]
        try:
            result = build_tree(context, master, objs, s)
        except (ValueError, RuntimeError) as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        mm = bu_to_mm(context)
        s.wax_for = master.name
        s.wax_flask_d, s.wax_flask_h = result.flask[0] * mm, result.flask[1] * mm
        s.wax_volume = result.wax * mm ** 3
        s.wax_investment = result.investment * mm ** 3
        s.wax_feeds = "; ".join("%s: %.1f mm runner (%.1f mm thick)" % f for f in result.feeds)
        for o in context.selected_objects:
            o.select_set(False)
        result.tree.select_set(True)
        context.view_layer.objects.active = result.tree
        msg = "Tree for %d pattern%s, %d vent%s. Flask at least %.0f x %.0f mm" % (
            len(result.feeds), "" if len(result.feeds) == 1 else "s",
            result.vents, "" if result.vents == 1 else "s", s.wax_flask_d, s.wax_flask_h)
        if result.skipped:
            msg += ". %d high point%s covered: vent by hand" % (
                result.skipped, "" if result.skipped == 1 else "s")
        self.report({'WARNING'} if result.skipped else {'INFO'}, msg)
        return {'FINISHED'}


class DOTSBENCH_OT_mold_clear_tree(bpy.types.Operator):
    """Remove the sprue tree"""
    bl_idname = "dots_bench.mold_clear_tree"
    bl_label = "Clear Sprue Tree"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .ops import plan_objects
        for obj in [o for o in bpy.data.objects if o.get("dots_bench_mold_role") == ROLE_NAME]:
            box._remove(obj)
        settings(context).wax_for = ""
        return {'FINISHED'}


classes = (DOTSBENCH_OT_mold_wax_tree, DOTSBENCH_OT_mold_clear_tree)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
