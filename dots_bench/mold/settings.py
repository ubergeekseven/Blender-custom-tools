"""Mold settings (``scene.dots_bench_mold``), material presets and printer
profiles.

All lengths are millimetres, converted with ``core.units`` where they meet
the scene. Material numbers are typical values to start from: check the data
sheet of the product you use and type its numbers in.
"""

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       PointerProperty, StringProperty)

# Mold materials: what the mold itself is made of, when it isn't printed.
# key: (label, density g/ml, part A, part B, mix by, name of A, name of B, note)
MOLD_MATERIALS = {
    'PLATINUM': ("Platinum silicone", 1.08, 1.0, 1.0, 'WEIGHT', "Part A", "Part B",
                 "Addition cure, 1:1 by weight (like Mold Star or Dragon Skin)"),
    'TIN': ("Tin silicone", 1.12, 10.0, 1.0, 'WEIGHT', "Base", "Catalyst",
            "Condensation cure, 10:1 by weight (like OOMOO or Smooth-Sil)"),
    'PLASTER': ("Pottery plaster", 1.65, 100.0, 70.0, 'WEIGHT', "Plaster", "Water",
                "Plaster mold for slip casting: 100 plaster to 70 water"),
    'PRINTED': ("Printed (no pour)", 0.0, 1.0, 0.0, 'WEIGHT', "", "",
                "The printed mold is the mold: nothing to mix for it"),
}

# Cast materials: what goes into the finished mold.
# key: (label, density g/ml, part A, part B, mix by, name of A, name of B,
#       shrinkage %, note)
CAST_MATERIALS = {
    'CONCRETE': ("Concrete", 2.3, 1.0, 0.0, 'WEIGHT', "Mixed concrete", "", 0.0,
                 "Weight of mixed (wet) concrete; check your mix's data sheet"),
    'PLASTER': ("Casting plaster", 1.65, 100.0, 70.0, 'WEIGHT', "Plaster", "Water", 0.0,
                "Like Plaster of Paris: 100 plaster to 70 water by weight"),
    'GYPSUM': ("Hard gypsum", 1.9, 100.0, 38.0, 'WEIGHT', "Gypsum", "Water", 0.0,
               "Like Hydrocal or Ultracal: about 100 to 38"),
    'SLIP': ("Casting slip", 1.75, 1.0, 0.0, 'WEIGHT', "Slip", "", 12.0,
             "Ceramic slip; clay shrinks about 10-15% when fired"),
    'WAX': ("Wax", 0.9, 1.0, 0.0, 'WEIGHT', "Wax", "", 0.0,
            "Melted wax shrinks as it cools: top up the pour"),
    'RESIN': ("Casting resin", 1.1, 1.0, 1.0, 'WEIGHT', "Part A", "Part B", 0.0,
              "1:1 polyurethane or epoxy; check your resin"),
    'SILICONE': ("Silicone", 1.08, 1.0, 1.0, 'WEIGHT', "Part A", "Part B", 0.0,
                 "Silicone parts or skins"),
}

# Printer profiles: key fit is the gap added to holes for keys and pins.
PRINTERS = {
    'FDM': {"fit": 0.25, "wall": 1.6, "bed": (256.0, 256.0, 256.0)},
    'RESIN': {"fit": 0.1, "wall": 1.2, "bed": (218.0, 123.0, 220.0)},
}


def _apply_mold_material(self, _context):
    m = MOLD_MATERIALS.get(self.mold_material)
    if m is None:
        return
    (_label, self.mold_density, self.mold_mix_a, self.mold_mix_b, self.mold_mix_by,
     self.mold_part_a, self.mold_part_b, _note) = m


def _apply_cast_material(self, _context):
    m = CAST_MATERIALS.get(self.cast_material)
    if m is None:
        return
    (_label, self.cast_density, self.cast_mix_a, self.cast_mix_b, self.cast_mix_by,
     self.cast_part_a, self.cast_part_b, self.cast_shrink, _note) = m


def _master_ok(_self, obj):
    return obj.type == 'MESH' and not any(
        obj.get(k) for k in ("dots_bench_mold_role", "ps_cut_plane", "ps_pin_marker",
                             "ps_stamp", "ps_stamp_ghost"))


_MIX_BY = [('WEIGHT', "Weight", "Weigh the parts out"),
           ('VOLUME', "Volume", "Measure the parts out by volume")]

DIRECTIONS = [('POS_Z', "Up (+Z)", ""), ('NEG_Z', "Down (-Z)", ""),
              ('POS_Y', "Back (+Y)", ""), ('NEG_Y', "Front (-Y)", ""),
              ('POS_X', "Right (+X)", ""), ('NEG_X', "Left (-X)", "")]

DIRECTION_VECTORS = {'POS_Z': (0, 0, 1), 'NEG_Z': (0, 0, -1), 'POS_Y': (0, 1, 0),
                     'NEG_Y': (0, -1, 0), 'POS_X': (1, 0, 0), 'NEG_X': (-1, 0, 0)}


class MoldSettings(bpy.types.PropertyGroup):
    master: PointerProperty(
        name="Master", type=bpy.types.Object, poll=_master_ok,
        description="The model to make a mold of. Empty: the active object")

    # How the mold comes off.
    opens: EnumProperty(
        name="Mold Opens",
        items=[('TWO', "In Two Halves", "The mold splits in two along the parting; each "
                "half pulls away its own way"),
               ('ONE', "One Way", "A one-piece mold with an open top: the cast comes out "
                "towards Comes Out")],
        default='TWO')
    direction: EnumProperty(
        name="Comes Out", items=DIRECTIONS, default='POS_Z',
        description="One Way: the side the cast leaves the mold from. In Two Halves: the "
        "halves pull apart along this axis")
    min_draft: FloatProperty(
        name="Min Draft", default=0.0349, min=0.0, max=0.5, subtype='ANGLE',
        description="Faces steeper than this towards the pull are flagged: they drag. "
        "Silicone forgives a lot; rigid molds need 1-3°")
    trap_radius: FloatProperty(
        name="Trap Spacing", default=5.0, min=0.1, soft_max=100.0, precision=1,
        description="Air traps closer than this (mm, sideways) count as one")

    # Amounts.
    mold_material: EnumProperty(
        name="Mold Material",
        items=[(k, v[0], v[7]) for k, v in MOLD_MATERIALS.items()],
        default='PLATINUM', update=_apply_mold_material)
    mold_density: FloatProperty(name="Density (g/ml)", default=1.08, min=0.0, precision=3)
    mold_mix_a: FloatProperty(name="Part A", default=1.0, min=0.0)
    mold_mix_b: FloatProperty(name="Part B", default=1.0, min=0.0)
    mold_mix_by: EnumProperty(name="Mix By", items=_MIX_BY, default='WEIGHT')
    mold_part_a: StringProperty(name="Name of A", default="Part A")
    mold_part_b: StringProperty(name="Name of B", default="Part B")
    mold_price: FloatProperty(name="Price per kg", default=0.0, min=0.0, precision=2)

    cast_material: EnumProperty(
        name="Cast Material",
        items=[(k, v[0], v[8]) for k, v in CAST_MATERIALS.items()],
        default='CONCRETE', update=_apply_cast_material)
    cast_density: FloatProperty(name="Density (g/ml)", default=2.3, min=0.0, precision=3)
    cast_mix_a: FloatProperty(name="Part A", default=1.0, min=0.0)
    cast_mix_b: FloatProperty(name="Part B", default=0.0, min=0.0)
    cast_mix_by: EnumProperty(name="Mix By", items=_MIX_BY, default='WEIGHT')
    cast_part_a: StringProperty(name="Name of A", default="Mixed concrete")
    cast_part_b: StringProperty(name="Name of B", default="")
    cast_shrink: FloatProperty(
        name="Shrinkage %", default=0.0, min=0.0, max=50.0, precision=1,
        description="How much the cast shrinks; the master should be scaled up to match")
    cast_price: FloatProperty(name="Price per kg", default=0.0, min=0.0, precision=2)

    waste: FloatProperty(name="Extra %", default=10.0, min=0.0, max=100.0, precision=0,
                         description="Extra to mix for what sticks to the cup and stirrer")
    box_wall: FloatProperty(
        name="Box Wall", default=10.0, min=0.5, soft_max=100.0, precision=1,
        description="Silicone around the master in a poured box: sides and top (mm)")
    skin: FloatProperty(
        name="Skin", default=5.0, min=0.5, soft_max=50.0, precision=1,
        description="Silicone thickness for a skin under a hard shell (mm)")
    show_mix: BoolProperty(name="Edit Mix Numbers", default=False)

    # Printer.
    printer: EnumProperty(
        name="Printer",
        items=[('FDM', "FDM", "Filament printer"), ('RESIN', "Resin", "SLA / MSLA printer")],
        default='FDM')
    fdm_fit: FloatProperty(name="Key Fit", default=0.25, min=0.0, soft_max=1.0, precision=2,
                           description="Gap added to holes so keys and pins fit (mm)")
    resin_fit: FloatProperty(name="Key Fit", default=0.1, min=0.0, soft_max=1.0, precision=2,
                             description="Gap added to holes so keys and pins fit (mm)")
    fdm_wall: FloatProperty(name="Min Wall", default=1.6, min=0.2, soft_max=10.0, precision=2,
                            description="Thinnest wall that prints solid (mm)")
    resin_wall: FloatProperty(name="Min Wall", default=1.2, min=0.2, soft_max=10.0,
                              precision=2, description="Thinnest wall that prints solid (mm)")
    fdm_bed: FloatVectorProperty(name="Bed (mm)", size=3, default=PRINTERS['FDM']["bed"],
                                 min=10.0, soft_max=1000.0, precision=0)
    resin_bed: FloatVectorProperty(name="Bed (mm)", size=3, default=PRINTERS['RESIN']["bed"],
                                   min=10.0, soft_max=1000.0, precision=0)

    # Results of the last Work Out Amounts (mm3), -1 when not worked out.
    cast_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    box_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    skin_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    amounts_for: StringProperty(default="", options={'HIDDEN'})


def settings(context):
    return context.scene.dots_bench_mold


def get_master(context):
    s = settings(context)
    obj = s.master or context.active_object
    if obj is not None and _master_ok(None, obj):
        return obj
    return None


def printer(s):
    """(fit, min wall, bed) of the chosen printer, in mm."""
    if s.printer == 'RESIN':
        return s.resin_fit, s.resin_wall, tuple(s.resin_bed)
    return s.fdm_fit, s.fdm_wall, tuple(s.fdm_bed)


classes = (MoldSettings,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.dots_bench_mold = PointerProperty(type=MoldSettings)


def unregister():
    del bpy.types.Scene.dots_bench_mold
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
