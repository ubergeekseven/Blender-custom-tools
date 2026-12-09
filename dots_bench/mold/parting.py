# SPDX-License-Identifier: GPL-3.0-or-later
# PartingSurface and the outline tracing are adapted from EasyMold
# (https://github.com/M1STERS/EasyMold, GPL-3.0-or-later,
# copyright 2026 Eddy Moncada Garcia).

"""Parting surfaces: where a mold comes apart.

A curved parting follows the master's widest outline as seen along an axis.
It is a grid whose height along the axis is a smooth function of the other
two coordinates: inside the outline, halfway between where a ray along the
axis enters the master first and leaves it last; around it, smoothed out to
flat at the rim. It is made as an ordinary mesh object, so it can be moved or
sculpted before the mold is built.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

GRID_KEY = "dots_bench_parting_grid"  # [axis, u0, v0, cell, nu, nv]


class PartingSurface:
    """Height along ``axis`` (0-2) sampled on a regular grid over the other
    two axes (in X, Y, Z order), bilinear in between."""

    def __init__(self, axis, origin, cell, values):
        self.axis = axis
        self.u_axis, self.v_axis = [i for i in range(3) if i != axis]
        self.origin = (float(origin[0]), float(origin[1]))
        self.cell = float(cell)
        self.values = np.asarray(values, dtype=np.float64)

    def at_many(self, us, vs):
        nu, nv = self.values.shape
        fu = np.clip((np.asarray(us, np.float64) - self.origin[0]) / self.cell, 0, nu - 1)
        fv = np.clip((np.asarray(vs, np.float64) - self.origin[1]) / self.cell, 0, nv - 1)
        iu = np.minimum(fu.astype(int), nu - 2)
        iv = np.minimum(fv.astype(int), nv - 2)
        tu, tv = fu - iu, fv - iv
        h = self.values
        return ((h[iu, iv] * (1 - tu) + h[iu + 1, iv] * tu) * (1 - tv)
                + (h[iu, iv + 1] * (1 - tu) + h[iu + 1, iv + 1] * tu) * tv)

    def at(self, pt):
        return float(self.at_many([pt[self.u_axis]], [pt[self.v_axis]])[0])

    def _node(self, iu, iv, value):
        co = Vector()
        co[self.u_axis] = self.origin[0] + iu * self.cell
        co[self.v_axis] = self.origin[1] + iv * self.cell
        co[self.axis] = value
        return co

    def _grid(self, bm):
        nu, nv = self.values.shape
        verts = [[bm.verts.new(self._node(iu, iv, self.values[iu, iv])) for iv in range(nv)]
                 for iu in range(nu)]
        for iu in range(nu - 1):
            for iv in range(nv - 1):
                # Fixed diagonals, so both sides of a split share one surface.
                a, b = verts[iu][iv], verts[iu + 1][iv]
                c, d = verts[iu + 1][iv + 1], verts[iu][iv + 1]
                bm.faces.new((a, b, c))
                bm.faces.new((a, c, d))
        return verts

    def surface_mesh(self, name):
        bm = bmesh.new()
        self._grid(bm)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        return me

    def solid_mesh(self, name, far):
        """Closed solid between the surface and the plane axis = ``far``."""
        bm = bmesh.new()
        verts = self._grid(bm)
        nu, nv = self.values.shape
        ring = ([(iu, 0) for iu in range(nu)] + [(nu - 1, iv) for iv in range(1, nv)]
                + [(iu, nv - 1) for iu in range(nu - 2, -1, -1)]
                + [(0, iv) for iv in range(nv - 2, 0, -1)])
        top = [verts[iu][iv] for iu, iv in ring]
        cap = [bm.verts.new(self._node(iu, iv, far)) for iu, iv in ring]
        for i in range(len(ring)):
            j = (i + 1) % len(ring)
            bm.faces.new((top[i], top[j], cap[j], cap[i]))
        bm.faces.new(cap)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        return me

    def grid_info(self):
        nu, nv = self.values.shape
        return [self.axis, self.origin[0], self.origin[1], self.cell, nu, nv]


def harmonic_fill(values, fixed, iterations):
    """Smooth the free nodes: each the average of its four neighbours."""
    h = values.copy()
    for _ in range(iterations):
        p = np.pad(h, 1, mode='edge')
        h = np.where(fixed, h, (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4)
    return h


def trace(master, axis, margin, cell=None, flat=None):
    """Curved parting of a ``analysis.Master`` along world ``axis`` (0-2).

    ``margin``: how far the flat rim reaches past the master. ``flat``: the
    rim's height (default the middle of the master along the axis)."""
    a = axis
    j, k = [i for i in range(3) if i != a]
    lo, hi = master.lo, master.hi
    if flat is None:
        flat = float(lo[a] + hi[a]) * 0.5
    span = (float(lo[a]), float(hi[a]))
    inner_lo, inner_hi = (lo[j], lo[k]), (hi[j], hi[k])
    outer_lo = (lo[j] - margin, lo[k] - margin)
    outer_hi = (hi[j] + margin, hi[k] + margin)
    if cell is None:
        cell = max(max(outer_hi[0] - outer_lo[0], outer_hi[1] - outer_lo[1]) / 120.0,
                   master.size * 1e-4, 1e-4)
    nu = int(math.ceil((outer_hi[0] - outer_lo[0]) / cell)) + 1
    nv = int(math.ceil((outer_hi[1] - outer_lo[1]) / cell)) + 1
    values = np.full((nu, nv), flat)
    fixed = np.ones((nu, nv), dtype=bool)
    way = Vector()
    way[a] = 1.0
    step = master.size * 1e-6 + 1e-7
    for iu in range(nu):
        u = outer_lo[0] + iu * cell
        for iv in range(nv):
            v = outer_lo[1] + iv * cell
            if not (inner_lo[0] - cell < u < inner_hi[0] + cell and
                    inner_lo[1] - cell < v < inner_hi[1] + cell):
                continue  # the flat rim
            origin = Vector()
            origin[a], origin[j], origin[k] = lo[a] - 1.0, u, v
            hits = []
            for _ in range(64):
                hit = master.bvh.ray_cast(origin, way)[0]
                if hit is None:
                    break
                hits.append(hit[a])
                origin = hit + way * step
            if hits:
                values[iu, iv] = min(max((hits[0] + hits[-1]) / 2, span[0]), span[1])
            else:
                fixed[iu, iv] = False
    values = harmonic_fill(values, fixed, min(6000, max(400, (max(nu, nv) ** 2) // 6)))
    return PartingSurface(a, outer_lo, cell, values)


def from_object(obj):
    """The parting surface of an edited parting object, sampled again on its
    grid by rays along its axis."""
    info = obj.get(GRID_KEY)
    if info is None:
        return None
    a, u0, v0, cell, nu, nv = list(info)
    a, nu, nv = int(a), int(nu), int(nv)
    j, k = [i for i in range(3) if i != a]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    me.transform(obj.matrix_world)
    co = [v.co.copy() for v in me.vertices]
    bvh = BVHTree.FromPolygons(co, [tuple(f.vertices) for f in me.polygons])
    bpy.data.meshes.remove(me)
    if not co:
        return None
    low = min(c[a] for c in co) - 10.0
    high = max(c[a] for c in co) + 10.0
    values = np.zeros((nu, nv))
    fixed = np.zeros((nu, nv), dtype=bool)
    for iu in range(nu):
        for iv in range(nv):
            for start, sign in ((low, 1.0), (high, -1.0)):
                origin, way = Vector(), Vector()
                origin[a], origin[j], origin[k] = start, u0 + iu * cell, v0 + iv * cell
                way[a] = sign
                hit = bvh.ray_cast(origin, way)[0]
                if hit is not None:
                    values[iu, iv], fixed[iu, iv] = hit[a], True
                    break
    if not fixed.any():
        return None
    values[~fixed] = values[fixed].mean()
    values = harmonic_fill(values, fixed, min(6000, max(400, (max(nu, nv) ** 2) // 6)))
    return PartingSurface(a, (u0, v0), cell, values)
