# SPDX-License-Identifier: GPL-3.0-or-later
# The undercut, air-trap and through-hole checks are adapted from EasyMold
# (https://github.com/M1STERS/EasyMold, GPL-3.0-or-later,
# copyright 2026 Eddy Moncada Garcia).

"""Checks on a master before making its mold: which faces release, where air
gets trapped, which holes go right through. No scene changes; everything is
in world space."""

from collections import deque

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OK, NO_DRAFT, UNDERCUT = 0, 1, 2


class Master:
    """World-space triangles of a master (modifiers applied), with a BVH."""

    def __init__(self, context, obj):
        depsgraph = context.evaluated_depsgraph_get()
        ob_eval = obj.evaluated_get(depsgraph)
        me = ob_eval.to_mesh()
        try:
            me.calc_loop_triangles()
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            tris = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
            me.loop_triangles.foreach_get("vertices", tris)
            tris = tris.reshape(-1, 3)
            edges = np.empty(len(me.edges) * 2, dtype=np.int64)
            me.edges.foreach_get("vertices", edges)
            edges = edges.reshape(-1, 2)
        finally:
            ob_eval.to_mesh_clear()
        m = np.array(obj.matrix_world)
        co = co @ m[:3, :3].T + m[:3, 3]
        self.co, self.tris, self.edges = co, tris, edges
        a, b, c = co[tris[:, 0]], co[tris[:, 1]], co[tris[:, 2]]
        cross = np.cross(b - a, c - a)
        length = np.linalg.norm(cross, axis=1)
        self.areas = length * 0.5
        safe = np.where(length > 0, length, 1.0)
        self.normals = cross / safe[:, None]
        if np.linalg.det(m[:3, :3]) < 0:  # mirrored object: faces point in
            self.normals = -self.normals
        self.centers = (a + b + c) / 3.0
        # Vertex normals: area-weighted face normals.
        vn = np.zeros_like(co)
        for k in range(3):
            np.add.at(vn, tris[:, k], cross)
        norm = np.linalg.norm(vn, axis=1)
        self.vertex_normals = vn / np.where(norm > 0, norm, 1.0)[:, None]
        self.bvh = BVHTree.FromPolygons([Vector(p) for p in co], tris.tolist())
        self.lo, self.hi = co.min(0), co.max(0)
        self.size = float(np.linalg.norm(self.hi - self.lo))


def classify(master, opens, direction, min_draft):
    """OK / NO_DRAFT / UNDERCUT per triangle of ``master``.

    ``direction`` is a unit vector. ``opens`` 'ONE': the cast leaves the mold
    towards ``direction`` through an open top; 'TWO': the mold comes apart in
    two along ``direction``, each half pulling its own way.

    A face releases when the mold touching it can move straight away from it
    with at least ``min_draft`` and nothing of the master is in the way.
    """
    d = np.asarray(direction, dtype=np.float64)
    d /= np.linalg.norm(d)
    sin_draft = float(np.sin(min_draft))
    n, c = master.normals, master.centers
    best = np.full(len(c), UNDERCUT, dtype=np.int8)
    # Direction the mold moves relative to the master, per option.
    options = [-d] if opens == 'ONE' else [d, -d]
    eps = master.size * 1e-6 + 1e-6
    for m in options:
        facing = n @ m
        flat = (facing > -sin_draft) & (facing < sin_draft)
        best[flat] = np.minimum(best[flat], NO_DRAFT)
        for i in np.nonzero((facing >= sin_draft) & (best > OK))[0]:
            origin = Vector(c[i] + n[i] * eps)
            if master.bvh.ray_cast(origin, Vector(m))[0] is None:
                best[i] = OK
    if opens == 'ONE':
        # The open top: faces looking out of it, level with the top.
        h = c @ d
        top = master.co @ d
        level = top.max() - max(master.size * 0.002, 1e-4)
        best[((n @ d) >= 1.0 - 1e-3) & (h >= level)] = OK
    return best


def undercut_report(master, classes):
    """Share of the surface area (0-1) that drags and that locks."""
    total = float(master.areas.sum()) or 1.0
    return (float(master.areas[classes == NO_DRAFT].sum()) / total,
            float(master.areas[classes == UNDERCUT].sum()) / total)


def best_direction(master, opens, min_draft, candidates):
    """The candidate (key, vector) with the least locked area, then least
    dragging area. Returns (key, locked share, dragging share)."""
    best = None
    for key, vec in candidates:
        if opens == 'TWO' and key.startswith('NEG'):
            continue  # same axis as POS for two halves
        drag, lock = undercut_report(master, classify(master, opens, vec, min_draft))
        score = (round(lock, 4), round(drag, 4))
        if best is None or score < best[0]:
            best = (score, key, lock, drag)
    return best[1], best[2], best[3]


def air_traps(master, up, radius):
    """Points where air is trapped when the mold fills from below, highest
    first: upward-facing local high points. Ones closer than ``radius``
    sideways merge into the highest."""
    up = np.asarray(up, dtype=np.float64)
    up /= np.linalg.norm(up)
    co, edges = master.co, master.edges
    z = co @ up
    eps = master.size * 1e-7 + 1e-9
    is_max = np.ones(len(co), dtype=bool)
    za, zb = z[edges[:, 0]], z[edges[:, 1]]
    is_max[edges[za < zb - eps, 0]] = False
    is_max[edges[zb < za - eps, 1]] = False
    candidates = np.nonzero(is_max & ((master.vertex_normals @ up) > 0.3))[0]
    # A flat top (a plateau of level points) is one trap, not one per point.
    parent = np.arange(len(co))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    level = is_max[edges[:, 0]] & is_max[edges[:, 1]] & (np.abs(za - zb) <= eps)
    for a, b in edges[level]:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    seen = set()
    single = []
    for i in candidates:
        r = root(i)
        if r not in seen:
            seen.add(r)
            single.append(i)
    candidates = np.array(single, dtype=np.int64)
    candidates = candidates[np.argsort(-z[candidates], kind="stable")]
    flat = co - np.outer(z, up)  # positions with the height taken out
    kept, out = [], []
    for i in candidates:
        if all(np.sum((flat[i] - q) ** 2) > radius * radius for q in kept):
            kept.append(flat[i])
            out.append(Vector(co[i]))
            if len(out) >= 200:
                break
    return out


def through_holes(master, axis, cell, min_cells=4):
    """Holes that go right through the master along world ``axis`` (0, 1, 2).
    Returns [(centre, number of grid cells)]: each would need a blocker wall
    or a core."""
    i = axis
    j, k = [n for n in range(3) if n != i]
    lo, hi = master.lo, master.hi
    nj = int((hi[j] - lo[j]) / cell) + 3
    nk = int((hi[k] - lo[k]) / cell) + 3
    oj, ok = lo[j] - cell, lo[k] - cell
    forward = Vector((0.0, 0.0, 0.0))
    forward[i] = 1.0
    solid = set()
    for a in range(nj):
        for b in range(nk):
            origin = Vector((0.0, 0.0, 0.0))
            origin[j] = oj + (a + 0.5) * cell
            origin[k] = ok + (b + 0.5) * cell
            origin[i] = lo[i] - 1.0
            if master.bvh.ray_cast(origin, forward)[0] is not None:
                solid.add((a, b))

    def around(cell_):
        a, b = cell_
        for na, nb in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
            if 0 <= na < nj and 0 <= nb < nk:
                yield na, nb

    # Empty cells reachable from the border are outside; the rest are holes.
    queue = deque(c for c in [(a, b) for a in range(nj) for b in (0, nk - 1)]
                  + [(a, b) for a in (0, nj - 1) for b in range(nk)] if c not in solid)
    outside = set(queue)
    while queue:
        for nb in around(queue.popleft()):
            if nb not in solid and nb not in outside:
                outside.add(nb)
                queue.append(nb)
    seen, holes = set(), []
    for a in range(nj):
        for b in range(nk):
            start = (a, b)
            if start in solid or start in outside or start in seen:
                continue
            group, queue = [start], deque([start])
            seen.add(start)
            while queue:
                for nb in around(queue.popleft()):
                    if nb not in solid and nb not in seen:
                        seen.add(nb)
                        group.append(nb)
                        queue.append(nb)
            if len(group) < min_cells:
                continue
            centre = Vector((0.0, 0.0, 0.0))
            centre[i] = (lo[i] + hi[i]) * 0.5
            centre[j] = oj + (sum(g[0] for g in group) / len(group) + 0.5) * cell
            centre[k] = ok + (sum(g[1] for g in group) / len(group) + 0.5) * cell
            holes.append((centre, len(group)))
    return holes


def parting_height(master, direction):
    """Where a flat parting across ``direction`` should go: the height of the
    master's widest outline, found from the faces that are side-on to the
    direction. Falls back to the middle."""
    d = np.asarray(direction, dtype=np.float64)
    d /= np.linalg.norm(d)
    side = np.abs(master.normals @ d) < 0.25
    h = master.centers @ d
    if not side.any():
        return float((master.co @ d).min() + (master.co @ d).max()) * 0.5
    hs, w = h[side], master.areas[side]
    order = np.argsort(hs)
    hs, cum = hs[order], np.cumsum(w[order])
    # Midway between the 30% and 70% points: robust, and centred on a
    # symmetric outline.
    lo = hs[min(np.searchsorted(cum, cum[-1] * 0.3), len(hs) - 1)]
    hi = hs[min(np.searchsorted(cum, cum[-1] * 0.7), len(hs) - 1)]
    return float(lo + hi) * 0.5
