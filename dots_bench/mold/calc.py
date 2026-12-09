# SPDX-License-Identifier: GPL-3.0-or-later
# The mixing sums follow EasyMold's silicone_needs / cast_needs
# (https://github.com/M1STERS/EasyMold, GPL-3.0-or-later,
# copyright 2026 Eddy Moncada Garcia).

"""How much to mix: volumes of the cast and of the mold material, turned into
millilitres, grams and the two parts of the mix."""

import bmesh
import numpy as np


def needs(volume_mm3, density, mix_a, mix_b, mix_by, extra_pct=0.0, price_kg=0.0):
    """What to mix for ``volume_mm3`` of material.

    Returns {'ml', 'g', 'a', 'b', 'unit', 'cost'}: ``a`` and ``b`` in ``unit``
    (g by weight, ml by volume). For plaster the parts are plaster and water:
    the density is the mixed slurry's, so the parts add up to the batch."""
    ml = volume_mm3 / 1000.0 * (1.0 + extra_pct / 100.0)
    grams = ml * density
    parts = mix_a + mix_b
    total, unit = (grams, "g") if mix_by == 'WEIGHT' else (ml, "ml")
    share = (mix_a / parts, mix_b / parts) if parts > 0 else (1.0, 0.0)
    return {'ml': ml, 'g': grams, 'a': total * share[0], 'b': total * share[1],
            'unit': unit, 'cost': grams / 1000.0 * price_kg}


def mold_needs(s, volume_mm3):
    return needs(volume_mm3, s.mold_density, s.mold_mix_a, s.mold_mix_b, s.mold_mix_by,
                 s.waste, s.mold_price)


def cast_needs(s, volume_mm3):
    return needs(volume_mm3, s.cast_density, s.cast_mix_a, s.cast_mix_b, s.cast_mix_by,
                 s.waste, s.cast_price)


def shrink_scale(shrink_pct):
    """Scale for the master so the cast comes out at size after shrinking."""
    return 1.0 / (1.0 - shrink_pct / 100.0) if shrink_pct < 100.0 else 1.0


def world_volume(context, obj):
    """Volume of the evaluated object in world units cubed (0 if not closed
    enough to mean anything)."""
    depsgraph = context.evaluated_depsgraph_get()
    bm = bmesh.new()
    bm.from_object(obj.evaluated_get(depsgraph), depsgraph)
    bm.transform(obj.matrix_world)
    vol = abs(bm.calc_volume(signed=True))
    bm.free()
    return vol


def mesh_volume(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    vol = abs(bm.calc_volume(signed=True))
    bm.free()
    return vol


def box_volume(lo, hi, wall, floor=0.0):
    """Inside of a box ``wall`` past the master on the sides and top, from
    ``floor`` below its bottom (all in world units)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    size = hi - lo + np.array([2 * wall, 2 * wall, wall + floor])
    return float(np.prod(size))
