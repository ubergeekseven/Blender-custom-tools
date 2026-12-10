"""Mold settings (``scene.dots_bench_mold``), material presets and printer
profiles.

All lengths are millimetres, converted with ``core.units`` where they meet
the scene. Material numbers are typical values to start from: check the data
sheet of the product you use and type its numbers in.
"""

import bpy
from ..userlib import store
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)

# Mold materials: what the mold itself is made of, when it isn't printed.
# key: (label, density g/ml, part A, part B, mix by, name of A, name of B, note)
def _so(name, density, a, b, pot, cure, shore):
    """A Smooth-On silicone, numbers from its technical data page."""
    return (name, density, a, b, 'WEIGHT', "Part A", "Part B",
            "Smooth-On data: %s by weight, %s g/cc, pot life %s, cure %s, Shore %s"
            % ("1A:1B" if a == b else "%gA:%gB" % (a, b), density, pot, cure, shore))


MOLD_MATERIALS = {
    'DS10_FAST': _so("Dragon Skin 10 Fast", 1.07, 1.0, 1.0, "8 min", "75 min", "10A"),
    'DS10_MEDIUM': _so("Dragon Skin 10 Medium", 1.07, 1.0, 1.0, "20 min", "5 h", "10A"),
    'DS20': _so("Dragon Skin 20", 1.08, 1.0, 1.0, "25 min", "4 h", "20A"),
    'DS30': _so("Dragon Skin 30", 1.08, 1.0, 1.0, "45 min", "16 h", "30A"),
    'SC18': _so("Sorta-Clear 18", 1.08, 100.0, 10.0, "60 min", "24 h", "18A"),
    'SC37': _so("Sorta-Clear 37", 1.08, 1.0, 1.0, "25 min", "4 h", "37A"),
    'SC40': _so("Sorta-Clear 40", 1.08, 100.0, 10.0, "60 min", "16 h", "40A"),
    'MS15S': _so("Mold Star 15 Slow", 1.18, 1.0, 1.0, "50 min", "4 h", "15A"),
    'MS30': _so("Mold Star 30", 1.12, 100.0, 96.0, "45 min", "6 h", "30A"),
    'REBOUND25': _so("Rebound 25 (brush-on)", 1.14, 1.0, 1.0, "20 min", "6 h", "25A"),
    'ECOFLEX30': _so("Ecoflex 00-30", 1.07, 1.0, 1.0, "45 min", "4 h", "00-30"),
    'OOMOO30': _so("OOMOO 30 (tin)", 1.34, 100.0, 130.0, "30 min", "6 h", "30A"),
    'PLATINUM': ("Other platinum silicone", 1.08, 1.0, 1.0, 'WEIGHT', "Part A", "Part B",
                 "Addition cure, 1:1 by weight (like Mold Star or Dragon Skin)"),
    'TIN': ("Other tin silicone", 1.12, 10.0, 1.0, 'WEIGHT', "Base", "Catalyst",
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
    'BRONZE': ("Bronze", 8.8, 1.0, 0.0, 'WEIGHT', "Bronze", "", 0.0,
               "Silicon bronze; about 10x the wax weight"),
    'SILVER': ("Sterling silver", 10.36, 1.0, 0.0, 'WEIGHT', "Silver", "", 0.0,
               "Sterling silver; about 10.5x the wax weight"),
    'BRASS': ("Brass", 8.5, 1.0, 0.0, 'WEIGHT', "Brass", "", 0.0, "Yellow brass"),
    'ALUMINIUM': ("Aluminium", 2.7, 1.0, 0.0, 'WEIGHT', "Aluminium", "", 0.0,
                  "Casting aluminium"),
    'PEWTER': ("Pewter", 7.3, 1.0, 0.0, 'WEIGHT', "Pewter", "", 0.0, "Lead-free pewter"),
    'CRYSTAL_CLEAR_200': ("Crystal Clear 200", 1.036, 100.0, 90.0, 'WEIGHT', "Part A",
                          "Part B", 0.1, "Smooth-On clear urethane: 100A:90B by weight "
                          "only, pot life 20 min, demold 16 h, full strength 7 days"),
}


def material_info(kind, key):
    """The preset tuple of a 'MOLD' or 'CAST' material, built in or from your
    library, in the same shape as MOLD_MATERIALS / CAST_MATERIALS. A choice
    no longer there gives a stand-in called "(not in your library)"."""
    table = MOLD_MATERIALS if kind == 'MOLD' else CAST_MATERIALS
    if key in table:
        return table[key]
    for m in store.materials(kind.lower()):
        if store.user_key(m["name"]) == key:
            note = m["note"] or "From your library"
            base = (m["name"], m["density"], m["part_a"], m["part_b"], m["mix_by"],
                    m["name_a"], m["name_b"])
            return base + ((m["shrink"], note) if kind == 'CAST' else (note,))
    gone = ("(not in your library)", 1.0, 1.0, 0.0, 'WEIGHT', "Part A", "Part B")
    return gone + ((0.0, "") if kind == 'CAST' else ("",))


_enum_items = {'MOLD': [], 'CAST': []}  # Blender needs the strings kept alive


def _material_enum(kind):
    table = MOLD_MATERIALS if kind == 'MOLD' else CAST_MATERIALS
    note = 7 if kind == 'MOLD' else 8

    def items(_self, _context):
        out = [(k, v[0], v[note], 'NONE', i) for i, (k, v) in enumerate(table.items())]
        mine = store.materials(kind.lower())
        if mine:
            out.append(None)
            out += [(store.user_key(m["name"]), m["name"], m["note"] or "From your library",
                     'USER', store.user_number(m["name"])) for m in mine]
        _enum_items[kind][:] = out
        return out
    return items


def _apply_mold_material(self, _context):
    if not self.mold_material:
        return
    m = material_info('MOLD', self.mold_material)
    (_label, self.mold_density, self.mold_mix_a, self.mold_mix_b, self.mold_mix_by,
     self.mold_part_a, self.mold_part_b, _note) = m


def _apply_cast_material(self, _context):
    if not self.cast_material:
        return
    m = material_info('CAST', self.cast_material)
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
        items=_material_enum('MOLD'), default=list(MOLD_MATERIALS).index('DS20'),
        update=_apply_mold_material,
        description="What the mold is made of. Your own, saved with +, are at the end")
    mold_density: FloatProperty(name="Density (g/ml)", default=1.08, min=0.0, precision=3)
    mold_mix_a: FloatProperty(name="Part A", default=1.0, min=0.0)
    mold_mix_b: FloatProperty(name="Part B", default=1.0, min=0.0)
    mold_mix_by: EnumProperty(name="Mix By", items=_MIX_BY, default='WEIGHT')
    mold_part_a: StringProperty(name="Name of A", default="Part A")
    mold_part_b: StringProperty(name="Name of B", default="Part B")
    mold_price: FloatProperty(name="Price per kg", default=0.0, min=0.0, precision=2)

    cast_material: EnumProperty(
        name="Cast Material",
        items=_material_enum('CAST'), default=list(CAST_MATERIALS).index('CONCRETE'),
        update=_apply_cast_material,
        description="What is poured into the mold. Your own, saved with +, are at the end")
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

    # Poured silicone box.
    box_type: EnumProperty(
        name="Box",
        items=[('OPEN', "One Piece", "Open-backed mold: the master's flat back sits on the "
                "floor and the cast is poured into the open back"),
               ('TWO_PART', "Two Part", "Closed mold in two halves: the first is poured "
                "against a printed parting board, the second against the first"),
               ('BLOCK', "Block", "One solid block, cut open once cured: the master hangs "
                "inside from a printed bar across the walls")],
        default='OPEN')
    hang_d: FloatProperty(
        name="Hanger Rod", default=5.0, min=1.0, soft_max=30.0, precision=1,
        description="Diameter of the rod the master hangs from (mm); its hole in the "
        "block is where the cast is poured")
    tray_gap: FloatProperty(
        name="Gap", default=15.0, min=1.0, soft_max=100.0, precision=0,
        description="Space between masters in a tray (mm): at least the silicone's "
        "thickness so each cavity has a wall")
    label_text: StringProperty(
        name="Label", default="",
        description="Text engraved on each piece, before its number. Empty: the "
        "master's name")
    label_size: FloatProperty(name="Text Height", default=6.0, min=1.0, soft_max=30.0,
                              precision=1, description="mm")
    label_depth: FloatProperty(name="Depth", default=0.6, min=0.1, soft_max=3.0,
                               precision=2, description="How deep the label is cut (mm)")
    box_shape: EnumProperty(
        name="Walls",
        items=[('FOLLOW', "Follow Shape", "Walls follow the master's outline at the "
                "silicone thickness: less silicone"),
               ('RECT', "Square", "A plain rectangular box: simpler, more silicone")],
        default='FOLLOW')
    box_shell: FloatProperty(
        name="Printed Wall", default=3.0, min=0.8, soft_max=10.0, precision=1,
        description="Thickness of the printed walls and base (mm)")
    seal_depth: FloatProperty(
        name="Seal", default=0.6, min=0.0, soft_max=3.0, precision=1,
        description="How far the master sits down into a recess in the base, so silicone "
        "can't creep under it (mm). The cast comes out this much shorter. 0: no recess")
    key_count: IntProperty(
        name="Keys", default=4, min=0, max=12,
        description="Round keys in the parting board that line the two halves up")
    key_size: FloatProperty(
        name="Key Size", default=6.0, min=1.0, soft_max=20.0, precision=1,
        description="Diameter of the keys (mm). Keep it under about half the silicone")
    add_spout: BoolProperty(
        name="Pour Spout & Vents", default=True,
        description="Print a pour spout for your pour point (or the highest air trap) and a vent for each "
        "other one above the parting, to glue on the master before pouring")
    spout_d: FloatProperty(
        name="Spout", default=12.0, min=2.0, soft_max=40.0, precision=1,
        description="Diameter of the pour spout at the top (mm); it narrows to half at "
        "the master")
    vent_d: FloatProperty(
        name="Vent", default=3.0, min=1.0, soft_max=10.0, precision=1,
        description="Diameter of the vents (mm)")
    show_box_steps: BoolProperty(name="How to Pour", default=False)

    # Skin and hard shell (mother mold).
    skin_method: EnumProperty(
        name="Skin",
        items=[('POURED', "Poured", "The shell closes round the master, which hangs from a "
                "printed stem; silicone is poured into the gap"),
               ('BRUSHED', "Brushed", "Brush the skin on the master, then press the shell "
                "halves on over the last, thickened coat")],
        default='POURED')
    flange_w: FloatProperty(
        name="Flange", default=14.0, min=4.0, soft_max=40.0, precision=1,
        description="How far the flanges reach out from the shell, for the bolts (mm)")
    flange_t: FloatProperty(
        name="Flange Thickness", default=4.0, min=1.0, soft_max=15.0, precision=1,
        description="Thickness of each half's flange (mm); at least the nut plus 1.5 mm")
    bolt_size: EnumProperty(
        name="Bolts", items=[(b, b, "%s bolts and nuts" % b) for b in ('M3', 'M4', 'M5', 'M6')],
        default='M4')
    bolt_count: IntProperty(name="Bolts", default=6, min=0, max=24,
                            description="Bolts through the flanges")
    lug_count: IntProperty(
        name="Lugs", default=6, min=0, max=30,
        description="Round pockets inside the shell; the silicone fills them and the "
        "skin's lugs lock it into the shell")
    lug_size: FloatProperty(name="Lug Size", default=8.0, min=2.0, soft_max=30.0, precision=1,
                            description="Diameter of the lugs (mm)")
    rib_height: FloatProperty(
        name="Ribs", default=5.0, min=0.0, soft_max=20.0, precision=1,
        description="How far the stiffening ribs stand out of the shell (mm). 0: no ribs")
    rib_spacing: FloatProperty(name="Rib Spacing", default=40.0, min=5.0, soft_max=200.0,
                               precision=0, description="Distance between ribs (mm)")
    skin_pour_d: FloatProperty(
        name="Pour Hole", default=10.0, min=3.0, soft_max=30.0, precision=1,
        description="Diameter of the hole the skin's silicone is poured in through (mm)")
    show_shell_steps: BoolProperty(name="How to Make It", default=False)

    # Printed mold for concrete and plaster.
    pm_pour: EnumProperty(
        name="Pour",
        items=[('OPEN_TOP', "Open Top", "The master's top is the face you pour into: "
                "stepping stones, tiles, planters"),
               ('FUNNEL', "Funnel", "A closed mold, filled through a funnel at the highest "
                "point, with vents at the other air traps")],
        default='OPEN_TOP')
    sprue_d: FloatProperty(name="Sprue", default=20.0, min=4.0, soft_max=60.0, precision=1,
                           description="Diameter of the channel from the funnel (mm)")
    funnel_d: FloatProperty(name="Funnel", default=50.0, min=10.0, soft_max=150.0,
                            precision=1, description="Diameter of the funnel's mouth (mm)")
    core_mode: EnumProperty(
        name="Core",
        items=[('NONE', "None", "A solid cast"),
               ('AUTO', "From Opening", "Fill the inside of a hollow master (a planter, a "
                "vase) from its opening at the top"),
               ('PICK', "Pick Object", "Use an object you modelled as the core")],
        default='NONE')
    core_object: PointerProperty(name="Core Object", type=bpy.types.Object,
                                 description="The object to use as the core")
    core_arms: IntProperty(
        name="Arms", default=3, min=0, max=8,
        description="Arms from the core that bolt to a flange round the top, so it can't "
        "move or float up in the wet mix")
    show_printed_steps: BoolProperty(name="How to Pour", default=False)

    # Pouring suggestions.
    fill_from: EnumProperty(
        name="Fill From",
        items=[('TOP', "Top", "Pour in from above: at the open top's middle, or the "
                "highest point with a clear way up"),
               ('BOTTOM', "Bottom", "Fill from the bottom, at a low, thick section, so the "
                "liquid pushes the air up ahead of it (good for resin and silicone)")],
        default='TOP')
    fill_res: IntProperty(
        name="Detail", default=48, min=16, max=160,
        description="Fill preview cells along the master's longest side: more finds "
        "smaller pockets but takes longer")

    # Plaster mold for slip casting.
    slip_type: EnumProperty(
        name="Plaster Mold",
        items=[('DROP_OUT', "Drop-Out", "One piece, for cups, bowls and tapered pots: "
                "poured upside down with the spare on the base"),
               ('TWO_PART', "Two Part", "Split at a level parting with a board and "
                "natches; the spare comes up through the top half")],
        default='DROP_OUT')
    plaster_wall: FloatProperty(
        name="Plaster", default=30.0, min=5.0, soft_max=80.0, precision=0,
        description="Plaster round the master (mm). Thick plaster soaks up more water: "
        "25-40 mm is usual")
    spare_h: FloatProperty(
        name="Spare Height", default=25.0, min=2.0, soft_max=100.0, precision=1,
        description="Height of the spare, the reservoir of slip above the piece (mm)")
    spare_taper: FloatProperty(
        name="Spare Taper", default=0.0873, min=0.0, max=0.7, subtype='ANGLE',
        description="How much the spare widens as it rises")
    spare_ledge: FloatProperty(
        name="Trim Ledge", default=1.5, min=0.0, soft_max=5.0, precision=1,
        description="How far the spare stands out past the master's top (mm): a step "
        "that marks where to trim the cast")
    natch_size: FloatProperty(
        name="Natches", default=16.0, min=4.0, soft_max=40.0, precision=0,
        description="Diameter of the round natches (keys) between plaster parts (mm)")
    show_slip_steps: BoolProperty(name="How to Make It", default=False)

    # Lost-wax sprue tree.
    wax_feed_ratio: FloatProperty(
        name="Runner / Thickness", default=1.0, min=0.3, max=3.0, precision=2,
        description="Runner diameter for each pattern as a share of its thickest part")
    wax_min_feed: FloatProperty(name="Smallest Runner", default=3.0, min=0.5,
                                soft_max=20.0, precision=1, description="mm")
    wax_max_feed: FloatProperty(name="Biggest Runner", default=12.0, min=1.0,
                                soft_max=60.0, precision=1, description="mm")
    wax_trunk_d: FloatProperty(name="Trunk", default=8.0, min=1.0, soft_max=60.0,
                               precision=1, description="Smallest trunk diameter (mm); "
                               "it's always at least a quarter wider than the runners")
    wax_cup_d: FloatProperty(name="Pour Cup", default=30.0, min=4.0, soft_max=150.0,
                             precision=1, description="Diameter of the pour cup (mm)")
    wax_vent_d: FloatProperty(name="Vents", default=1.5, min=0.3, soft_max=10.0,
                              precision=1, description="Diameter of the vents (mm)")
    wax_angle: FloatProperty(
        name="Runner Angle", default=0.785398, min=0.1, max=1.4, subtype='ANGLE',
        description="How steeply the runners rise to the trunk, so metal runs downhill")
    wax_flask_gap: FloatProperty(
        name="Flask Gap", default=6.0, min=1.0, soft_max=50.0, precision=1,
        description="Investment between the tree and the flask's wall and bottom (mm)")
    show_wax_steps: BoolProperty(name="How to Make It", default=False)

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

    # Results of the last Work Out Amounts (mm3), -1 when not worked out.
    cast_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    box_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    skin_volume: FloatProperty(default=-1.0, options={'HIDDEN'})
    amounts_for: StringProperty(default="", options={'HIDDEN'})
    # Results of the last Build Box (mm3).
    box_silicone: FloatProperty(default=-1.0, options={'HIDDEN'})
    box_first: FloatProperty(default=-1.0, options={'HIDDEN'})
    box_for: StringProperty(default="", options={'HIDDEN'})
    shell_skin: FloatProperty(default=-1.0, options={'HIDDEN'})
    shell_for: StringProperty(default="", options={'HIDDEN'})
    printed_for: StringProperty(default="", options={'HIDDEN'})
    printed_cast: FloatProperty(default=-1.0, options={'HIDDEN'})
    printed_problems: StringProperty(default="", options={'HIDDEN'})
    slip_for: StringProperty(default="", options={'HIDDEN'})
    slip_plaster: FloatProperty(default=-1.0, options={'HIDDEN'})
    slip_first: FloatProperty(default=-1.0, options={'HIDDEN'})
    wax_for: StringProperty(default="", options={'HIDDEN'})
    wax_flask_d: FloatProperty(default=0.0, options={'HIDDEN'})
    wax_flask_h: FloatProperty(default=0.0, options={'HIDDEN'})
    wax_volume: FloatProperty(default=0.0, options={'HIDDEN'})
    wax_investment: FloatProperty(default=0.0, options={'HIDDEN'})
    wax_feeds: StringProperty(default="", options={'HIDDEN'})
    ways_up: StringProperty(default="", options={'HIDDEN'})
    ways_up_for: StringProperty(default="", options={'HIDDEN'})
    fill_for: StringProperty(default="", options={'HIDDEN'})
    fill_used: StringProperty(default="", options={'HIDDEN'})
    fill_trapped: FloatProperty(default=0.0, options={'HIDDEN'})
    fill_cavity: FloatProperty(default=0.0, options={'HIDDEN'})
    fill_pockets: IntProperty(default=0, options={'HIDDEN'})


def settings(context):
    return context.scene.dots_bench_mold


def get_master(context):
    s = settings(context)
    obj = s.master or context.active_object
    if obj is not None and _master_ok(None, obj):
        return obj
    return None


def printer(s):
    """(fit, min wall, bed) of the chosen printer, in mm. The bed is the one
    shared with Split and Scale & Fit."""
    b = s.id_data.dots_bench
    bed = (b.bed_x, b.bed_y, b.bed_z)
    if s.printer == 'RESIN':
        return s.resin_fit, s.resin_wall, bed
    return s.fdm_fit, s.fdm_wall, bed


classes = (MoldSettings,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.dots_bench_mold = PointerProperty(type=MoldSettings)


def unregister():
    del bpy.types.Scene.dots_bench_mold
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
