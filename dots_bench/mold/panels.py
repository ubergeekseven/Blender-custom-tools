"""Mold Making sidebar panels, in the order the work goes: master, direction,
pouring and air, parting, silicone box, skin and shell, printed mold, amounts, printer and export."""

import bpy

from . import build, calc
from .ops import plan_objects, preflight, master_size_mm
from .settings import get_master, material_info, printer, settings
from ..core.panel import BenchPanel, draw_bed


class DOTSBENCH_PT_mold(BenchPanel, bpy.types.Panel):
    bl_label = "Mold Making"
    bench_area = 'MOLD'

    def draw(self, context):
        s = settings(context)
        layout = self.layout
        layout.prop(s, "master")
        master = get_master(context)
        if master is None:
            layout.label(text="Select the master to make a mold of", icon='INFO')
            return
        if s.master is None:
            layout.label(text="Master: %s" % master.name, icon='INFO')
        x, y, z = master_size_mm(context, master)
        layout.label(text="%.1f × %.1f × %.1f mm" % (x, y, z))
        problems = preflight(context, master)
        col = layout.column(align=True)
        if problems:
            sub = col.column(align=True)
            sub.alert = True
            for p in problems:
                sub.label(text=p, icon='ERROR')
        else:
            col.label(text="Watertight, ready", icon='CHECKMARK')
        row = col.row(align=True)
        row.operator("dots_bench.mold_repair", text="Clean Up").mode = 'CLEAN'
        row.operator("dots_bench.mold_repair", text="Rebuild Solid").mode = 'REBUILD'
        if any("Scale" in p for p in problems):
            col.operator("dots_bench.mold_apply_scale")


class _Sub(BenchPanel):
    bl_parent_id = "DOTSBENCH_PT_mold"
    bench_area = 'MOLD'

    @classmethod
    def poll(cls, context):
        return super().poll(context) and get_master(context) is not None


class DOTSBENCH_PT_mold_direction(_Sub, bpy.types.Panel):
    bl_label = "How It Comes Out"

    def draw(self, context):
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        layout.prop(s, "opens", expand=True)
        col = layout.column(align=True)
        col.label(text="Comes out:" if s.opens == 'ONE' else "Pulls apart along:")
        col.prop(s, "direction", text="")
        col.prop(s, "min_draft")
        row = layout.row(align=True)
        row.operator("dots_bench.mold_check_draft", icon='SHADING_SOLID')
        row.operator("dots_bench.mold_best_direction", text="Best", icon='ORIENTATION_GIMBAL')
        if plan_objects(master, 'DRAFT_MAP'):
            col = layout.column(align=True)
            col.label(text="Green releases, yellow drags,")
            col.label(text="red locks the mold.")
            col.operator("dots_bench.mold_clear_map", icon='X')


class DOTSBENCH_PT_mold_pouring(_Sub, bpy.types.Panel):
    bl_label = "Pouring & Air"

    def draw(self, context):
        from .flow import POUR_KEY, name_up, ways_up
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        col = layout.column(align=True)
        col.operator("dots_bench.mold_ways_up", icon='ORIENTATION_GIMBAL')
        if s.ways_up and s.ways_up_for == master.name:
            box = layout.box().column(align=True)
            for i, (up, lock, _drag, traps) in enumerate(ways_up(s)):
                row = box.row(align=True)
                row.label(text="%s: locks %.1f%%, %d trap%s" % (
                    name_up(up), lock * 100, traps, "" if traps == 1 else "s"))
                if up.z < 0.999:
                    row.operator("dots_bench.mold_turn_up", text="Turn").index = i
        layout.separator()
        layout.label(text="Poured as the master stands:")
        layout.prop(s, "fill_from", expand=True)
        col = layout.column(align=True)
        col.prop(s, "trap_radius")
        row = col.row(align=True)
        row.operator("dots_bench.mold_air_traps", icon='MOD_FLUIDSIM')
        marks = plan_objects(master, 'AIR_TRAP')
        if marks:
            row.operator("dots_bench.mold_clear_markers", text="", icon='X')
            vents = sum(1 for o in marks if not o.get(POUR_KEY))
            pour = len(marks) - vents
            col.label(text="%s%d vent%s: move or delete them" % (
                "Pour point and " if pour else "", vents, "" if vents == 1 else "s"))
        col = layout.column(align=True)
        col.prop(s, "fill_res")
        row = col.row(align=True)
        row.operator("dots_bench.mold_fill_preview", icon='MOD_OCEAN')
        shown = plan_objects(master, 'FILL_PREVIEW') or plan_objects(master, 'POCKET')
        if shown:
            row.operator("dots_bench.mold_clear_fill", text="", icon='X')
        if s.fill_for == master.name:
            box = layout.box().column(align=True)
            box.label(text="Filling from %s" % s.fill_used.split(" (")[0])
            if s.fill_pockets:
                box.alert = True
                box.label(text="%d air pocket%s (red), %.0f mm³" % (
                    s.fill_pockets, "" if s.fill_pockets == 1 else "s", s.fill_trapped),
                    icon='ERROR')
                box.alert = False
                box.operator("dots_bench.mold_vent_pockets", icon='ADD')
            else:
                box.label(text="No air trapped", icon='CHECKMARK')


class DOTSBENCH_PT_mold_parting(_Sub, bpy.types.Panel):
    bl_label = "Parting"

    def draw(self, context):
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        if s.opens == 'ONE':
            layout.label(text="One-way molds need no parting.")
            layout.label(text="Add planes for more pieces:")
        col = layout.column(align=True)
        col.operator("dots_bench.mold_suggest_parting", icon='MOD_MIRROR')
        col.operator_menu_enum("dots_bench.mold_add_plane", "axis", icon='ADD')
        col.operator("dots_bench.mold_curved_parting", icon='MOD_WAVE')
        planes = len(plan_objects(master, 'PARTING_PLANE'))
        curved = len(plan_objects(master, 'PARTING_SURFACE'))
        if planes or curved:
            layout.label(text="%d flat plane%s%s" % (
                planes, "" if planes == 1 else "s", ", 1 curved surface" if curved else ""))


OPEN_STEPS = (
    "1. Glue the master into the base's",
    "   recess, flat back down.",
    "2. Sit the walls in the groove; seal",
    "   the seam with clay or hot glue.",
    "3. Spray release; pour slowly into a",
    "   corner, not over the master.",
    "4. Once cured, lift off the walls and",
    "   peel out the master.",
)

BLOCK_STEPS = (
    "1. Glue the hanger's rod on the master;",
    "   rest the bar across the walls so",
    "   the master hangs clear of them.",
    "2. Sit the walls in the base's groove;",
    "   seal the seam with clay or hot glue.",
    "3. Pour silicone into a corner until",
    "   it covers the master; let it cure.",
    "4. Take off the walls and the bar.",
    "   Cut the block open with a wavy cut",
    "   (it lines itself up) and take the",
    "   master out. The rod's hole is where",
    "   the cast is poured.",
)

TWO_STEPS = (
    "1. Glue the spout and vents on the",
    "   master; set it in the board.",
    "2. Board into the walls, walls into",
    "   the base's groove; seal the seam.",
    "3. Spray release; pour the first half.",
    "4. Turn it over, take off the base",
    "   and push the board out.",
    "5. Brush release on the silicone (it",
    "   sticks to itself!), pour the second.",
    "6. Part the halves, pull the spout and",
    "   vents: their holes are the channels.",
)


class DOTSBENCH_PT_mold_box(_Sub, bpy.types.Panel):
    bl_label = "Silicone Box"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        from .box import box_pieces
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        layout.prop(s, "box_type", expand=True)
        layout.prop(s, "box_shape", expand=True)
        col = layout.column(align=True)
        col.prop(s, "box_wall", text="Silicone")
        col.prop(s, "box_shell")
        two = s.box_type == 'TWO_PART'
        if s.box_type == 'BLOCK':
            layout.prop(s, "hang_d")
        if two:
            col = layout.column(align=True)
            row = col.row(align=True)
            row.prop(s, "key_count")
            row.prop(s, "key_size", text="Size")
            col.prop(s, "add_spout")
            if s.add_spout:
                row = col.row(align=True)
                row.prop(s, "spout_d")
                row.prop(s, "vent_d")
            if s.direction[-1] != 'Z':
                layout.label(text="Two parts split up and down (Z)", icon='INFO')
        elif s.box_type == 'OPEN':
            layout.prop(s, "seal_depth")
            from .box import tray_masters
            n = len(tray_masters(context, master))
            col = layout.column(align=True)
            if n > 1:
                col.label(text="A tray for the %d selected masters" % n, icon='INFO')
            else:
                col.label(text="Select more masters for a tray")
            row = col.row(align=True)
            row.prop(s, "tray_gap")
            row.operator("dots_bench.mold_space_masters", text="Space Out")
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("dots_bench.mold_build_box", icon='MOD_BUILD')
        pieces = box_pieces(master)
        if pieces:
            row.operator("dots_bench.mold_clear_box", text="", icon='X')
        if pieces and s.box_for == master.name and s.box_silicone >= 0:
            name = material_info('MOLD', s.mold_material)[0]
            if two and s.box_first >= 0:
                _draw_needs(layout, "First half (%s)" % name,
                            calc.mold_needs(s, s.box_first), s.mold_part_a, s.mold_part_b)
                _draw_needs(layout, "Second half",
                            calc.mold_needs(s, s.box_silicone - s.box_first),
                            s.mold_part_a, s.mold_part_b)
            else:
                _draw_needs(layout, "Silicone (%s)" % name,
                            calc.mold_needs(s, s.box_silicone), s.mold_part_a, s.mold_part_b)
            layout.label(text="%d pieces to print: select, then" % len(pieces))
            layout.label(text="Printer & Export.")
        layout.prop(s, "show_box_steps", icon='HELP')
        if s.show_box_steps:
            col = layout.box().column(align=True)
            col.scale_y = 0.8
            for line in {'TWO_PART': TWO_STEPS, 'BLOCK': BLOCK_STEPS}.get(s.box_type,
                                                                          OPEN_STEPS):
                col.label(text=line)
        col = layout.column(align=True)
        col.label(text="Print the master with less material:")
        row = col.row(align=True)
        row.prop(context.scene.dots_bench, "hollow_wall", text="Wall")
        row.operator("dots_bench.mold_hollow_master", text="Hollow")


POURED_STEPS = (
    "1. Glue the stem on the master. Put",
    "   the stem through the top half's",
    "   hole; the master hangs inside.",
    "2. Close the halves; bolt the flanges",
    "   (nuts sit in the pockets under).",
    "3. Pour silicone into the pour hole",
    "   until it comes up every vent.",
    "4. Unbolt, lift the top half, cut the",
    "   skin along the seam line, take the",
    "   master out by its stem.",
    "5. Skin back in the shell: the stem's",
    "   hole is where the cast is poured.",
)

BRUSHED_STEPS = (
    "1. Brush the skin on the master,",
    "   coat by coat, to the thickness.",
    "2. Thicken the last coat (Thi-Vex),",
    "   fill the shell's lug pockets and",
    "   press both halves on while wet.",
    "3. Bolt the flanges; let it cure.",
    "4. Unbolt, cut the skin along the",
    "   seam, take the master out.",
)


class DOTSBENCH_PT_mold_shell(_Sub, bpy.types.Panel):
    bl_label = "Skin & Shell"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        from .shell import shell_pieces
        from .build import can_offset
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        if not can_offset():
            layout.label(text="Needs Blender 5.1 or newer", icon='ERROR')
            return
        layout.prop(s, "skin_method", expand=True)
        col = layout.column(align=True)
        col.prop(s, "skin")
        col.prop(s, "box_shell")
        col = layout.column(align=True)
        col.prop(s, "flange_w")
        col.prop(s, "flange_t")
        row = col.row(align=True)
        row.prop(s, "bolt_count")
        row.prop(s, "bolt_size", text="")
        col = layout.column(align=True)
        row = col.row(align=True)
        row.prop(s, "lug_count")
        row.prop(s, "lug_size", text="Size")
        row = col.row(align=True)
        row.prop(s, "rib_height")
        row.prop(s, "rib_spacing", text="Every")
        if s.skin_method == 'POURED':
            col = layout.column(align=True)
            col.prop(s, "spout_d", text="Stem")
            row = col.row(align=True)
            row.prop(s, "skin_pour_d", text="Pour")
            row.prop(s, "vent_d")
        if s.direction[-1] != 'Z':
            layout.label(text="The shell parts up and down (Z)", icon='INFO')
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("dots_bench.mold_build_shell", icon='MOD_SOLIDIFY')
        pieces = shell_pieces(master)
        if pieces:
            row.operator("dots_bench.mold_clear_shell", text="", icon='X')
        if pieces and s.shell_for == master.name and s.shell_skin >= 0:
            _draw_needs(layout, "Skin (%s)" % material_info('MOLD', s.mold_material)[0],
                        calc.mold_needs(s, s.shell_skin), s.mold_part_a, s.mold_part_b)
            layout.label(text="%d pieces to print: select, then" % len(pieces))
            layout.label(text="Printer & Export.")
        layout.prop(s, "show_shell_steps", icon='HELP')
        if s.show_shell_steps:
            col = layout.box().column(align=True)
            col.scale_y = 0.8
            for line in (POURED_STEPS if s.skin_method == 'POURED' else BRUSHED_STEPS):
                col.label(text=line)


PRINTED_STEPS = (
    "1. Bolt the pieces together; nuts go",
    "   in the pockets under each flange.",
    "2. Coat the inside with release (oil,",
    "   wax or form release).",
    "3. Core: set it in, bolt its arms to",
    "   the top flange so it can't float.",
    "4. Pour in layers, tapping the sides",
    "   to bring the air out.",
    "5. Once set, unbolt; pull the core",
    "   up and each piece off its way.",
)


class DOTSBENCH_PT_mold_printed(_Sub, bpy.types.Panel):
    bl_label = "Printed Mold (Concrete, Plaster)"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        from .build import can_offset
        from .pmold import printed_pieces
        from .ops import plan_objects
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        if not can_offset():
            layout.label(text="Needs Blender 5.1 or newer", icon='ERROR')
            return
        planes = len(plan_objects(master, 'PARTING_PLANE'))
        curved = len(plan_objects(master, 'PARTING_SURFACE'))
        col = layout.column(align=True)
        col.label(text="Splits at %d plane%s%s" % (planes, "" if planes == 1 else "s",
                                                   " and the curved parting" if curved else ""))
        col.operator("dots_bench.mold_fit_bed", icon='MOD_ARRAY')
        layout.prop(s, "pm_pour", expand=True)
        if s.pm_pour == 'FUNNEL':
            row = layout.row(align=True)
            row.prop(s, "sprue_d")
            row.prop(s, "funnel_d")
            layout.prop(s, "vent_d")
        else:
            layout.prop(s, "core_mode")
            if s.core_mode == 'PICK':
                layout.prop(s, "core_object", text="")
            if s.core_mode != 'NONE':
                layout.prop(s, "core_arms")
        col = layout.column(align=True)
        col.prop(s, "box_shell")
        row = col.row(align=True)
        row.prop(s, "rib_height")
        row.prop(s, "rib_spacing", text="Every")
        col = layout.column(align=True)
        col.prop(s, "flange_w")
        col.prop(s, "flange_t")
        row = col.row(align=True)
        row.prop(s, "bolt_count")
        row.prop(s, "bolt_size", text="")
        layout.prop(s, "min_draft")
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("dots_bench.mold_build_printed", icon='MOD_BUILD')
        pieces = printed_pieces(master)
        if pieces:
            row.operator("dots_bench.mold_clear_printed", text="", icon='X')
        if pieces and s.printed_for == master.name:
            if s.printed_problems:
                col = layout.column(align=True)
                col.alert = True
                for p in s.printed_problems.split("; "):
                    col.label(text=p, icon='ERROR')
            else:
                layout.label(text="Every piece comes off cleanly", icon='CHECKMARK')
            if s.printed_cast >= 0:
                _draw_needs(layout, "One cast (%s)" % material_info(
                    'CAST', s.cast_material)[0].lower(), calc.cast_needs(s, s.printed_cast),
                    s.cast_part_a, s.cast_part_b)
            layout.label(text="%d pieces to print: select, then" % len(pieces))
            layout.label(text="Printer & Export.")
        layout.prop(s, "show_printed_steps", icon='HELP')
        if s.show_printed_steps:
            col = layout.box().column(align=True)
            col.scale_y = 0.8
            for line in PRINTED_STEPS:
                col.label(text=line)


SLIP_STEPS = (
    "1. Glue the spare on the master's top.",
    "2. Drop-Out: stand it spare down on the",
    "   base. Two Part: the board round the",
    "   lower half. Seal joins with clay.",
    "3. Coat with mold soap; mix plaster",
    "   into the water, pour, let it set.",
    "4. Two Part: take out the board, soap",
    "   the plaster, pour the second half.",
    "5. Dry the mold for days before use.",
    "6. Fill with slip, top it up as the",
    "   level drops, pour out at the wall",
    "   thickness you want.",
    "7. Trim the cast at the ledge line.",
)

WAX_STEPS = (
    "1. Print the tree in castable resin or",
    "   wax, or print it and make it in wax.",
    "2. Weld each pattern to its runner, the",
    "   cup on the flask's base.",
    "3. Weigh the tree: metal is about this",
    "   weight times the metal's density.",
    "4. Invest, burn out, cast as usual.",
)


class DOTSBENCH_PT_mold_slip(_Sub, bpy.types.Panel):
    bl_label = "Plaster Mold (Slip Casting)"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        from .slip import slip_pieces, plaster_needs
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        if master is None:
            layout.label(text="Select the master first", icon='INFO')
            return
        layout.prop(s, "slip_type", expand=True)
        layout.prop(s, "plaster_wall")
        col = layout.column(align=True)
        col.prop(s, "spare_h")
        col.prop(s, "spare_taper")
        col.prop(s, "spare_ledge")
        if s.slip_type == 'TWO_PART':
            layout.prop(s, "natch_size")
            layout.label(text="Splits at your level plane, or")
            layout.label(text="the widest outline.")
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("dots_bench.mold_build_slip", icon='MOD_BUILD')
        pieces = slip_pieces(master)
        if pieces:
            row.operator("dots_bench.mold_clear_slip", text="", icon='X')
        if pieces and s.slip_for == master.name and s.slip_plaster >= 0:
            need = plaster_needs(s, s.slip_plaster)
            box = layout.box().column(align=True)
            box.label(text="Plaster for the mold")
            box.label(text="Plaster %.0f g + water %.0f g" % (need['a'], need['b']))
            if s.slip_first >= 0:
                first = plaster_needs(s, s.slip_first)
                box.label(text="First half: %.0f g + %.0f g" % (first['a'], first['b']))
        layout.prop(s, "show_slip_steps", icon='HELP')
        if s.show_slip_steps:
            col = layout.box().column(align=True)
            col.scale_y = 0.8
            for line in SLIP_STEPS:
                col.label(text=line)


class DOTSBENCH_PT_mold_wax(_Sub, bpy.types.Panel):
    bl_label = "Lost Wax (Sprue Tree)"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        from .wax import investment_needs
        s = settings(context)
        layout = self.layout
        layout.label(text="Uses the selected patterns, or the master")
        col = layout.column(align=True)
        col.prop(s, "wax_feed_ratio")
        row = col.row(align=True)
        row.prop(s, "wax_min_feed", text="Min")
        row.prop(s, "wax_max_feed", text="Max")
        col = layout.column(align=True)
        col.prop(s, "wax_angle")
        col.prop(s, "wax_trunk_d")
        col.prop(s, "wax_cup_d")
        col.prop(s, "wax_vent_d")
        col.prop(s, "wax_flask_gap")
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("dots_bench.mold_wax_tree", icon='MOD_BUILD')
        trees = [o for o in context.scene.objects
                 if o.get("dots_bench_mold_role") == 'WAX_TREE']
        if trees:
            row.operator("dots_bench.mold_clear_tree", text="", icon='X')
        if trees and s.wax_for:
            col = layout.box().column(align=True)
            for f in s.wax_feeds.split("; "):
                col.label(text=f)
            col.label(text="Flask at least %.0f mm across, %.0f mm tall" % (
                s.wax_flask_d, s.wax_flask_h))
            inv = investment_needs(s, s.wax_investment)
            col.label(text="Investment %.0f g + water %.0f g" % (inv['a'], inv['b']))
            metal = calc.cast_needs(s, s.wax_volume)
            col.label(text="%s for one pour: %.0f g" % (
                material_info('CAST', s.cast_material)[0], metal['g']))
            col.label(text="(the cast material in Materials)")
        layout.prop(s, "show_wax_steps", icon='HELP')
        if s.show_wax_steps:
            col = layout.box().column(align=True)
            col.scale_y = 0.8
            for line in WAX_STEPS:
                col.label(text=line)


def _draw_note(layout, note):
    """A material's note, broken into short lines for the sidebar."""
    if note.startswith("Smooth-On data: "):
        parts = note[len("Smooth-On data: "):].split(", ")
        col = layout.column(align=True)
        col.scale_y = 0.8
        col.label(text=", ".join(parts[:2]))
        col.label(text=", ".join(parts[2:]))
    elif "Smooth-On" in note:
        col = layout.column(align=True)
        col.scale_y = 0.8
        for line in note.split(": ", 1)[-1].split(", "):
            col.label(text=line)


def _draw_needs(layout, title, need, part_a, part_b):
    box = layout.box()
    col = box.column(align=True)
    col.label(text=title)
    col.label(text="%.0f ml, %.0f g" % (need['ml'], need['g']))
    if need['b'] > 0:
        col.label(text="%s %.0f %s + %s %.0f %s" % (
            part_a or "A", need['a'], need['unit'], part_b or "B", need['b'], need['unit']))
    if need['cost'] > 0:
        col.label(text="Costs about %.2f" % need['cost'])


def _material_row(layout, s, kind):
    """Material list with + (save to your library) and - (remove yours)."""
    from ..userlib.ops import draw_add_remove
    attr = "mold_material" if kind == 'MOLD' else "cast_material"
    row = layout.row(align=True)
    row.prop(s, attr, text="Mold" if kind == 'MOLD' else "Cast")
    draw_add_remove(row, "dots_bench.library_save_material",
                    "dots_bench.library_remove_material",
                    getattr(s, attr).startswith("USER_"), kind=kind)


class DOTSBENCH_PT_mold_amounts(_Sub, bpy.types.Panel):
    bl_label = "Materials & Amounts"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = settings(context)
        master = get_master(context)
        layout = self.layout
        col = layout.column(align=True)
        _material_row(col, s, 'MOLD')
        _draw_note(col, material_info('MOLD', s.mold_material)[7])
        _material_row(col, s, 'CAST')
        _draw_note(col, material_info('CAST', s.cast_material)[8])
        col.prop(s, "waste")
        layout.prop(s, "show_mix", icon='PREFERENCES')
        if s.show_mix:
            box = layout.box()
            box.label(text=material_info('MOLD', s.mold_material)[0])
            c = box.column(align=True)
            c.prop(s, "mold_density")
            row = c.row(align=True)
            row.prop(s, "mold_mix_a", text=s.mold_part_a or "A")
            row.prop(s, "mold_mix_b", text=s.mold_part_b or "B")
            c.prop(s, "mold_mix_by")
            c.prop(s, "mold_price")
            box = layout.box()
            box.label(text=material_info('CAST', s.cast_material)[0])
            c = box.column(align=True)
            c.prop(s, "cast_density")
            row = c.row(align=True)
            row.prop(s, "cast_mix_a", text=s.cast_part_a or "A")
            row.prop(s, "cast_mix_b", text=s.cast_part_b or "B")
            c.prop(s, "cast_mix_by")
            c.prop(s, "cast_shrink")
            c.prop(s, "cast_price")
            box.label(text="Presets: Smooth-On's data, or typical", icon='INFO')
            box.label(text="numbers for the others. Check yours.")
            box.label(text="+ beside a material saves your numbers.")
        col = layout.column(align=True)
        col.prop(s, "box_wall")
        col.prop(s, "skin")
        layout.operator("dots_bench.mold_amounts", icon='MOD_FLUIDSIM')
        if s.amounts_for != master.name or s.cast_volume < 0:
            return
        _draw_needs(layout, "One cast (%s)" % material_info('CAST', s.cast_material)[0].lower(),
                    calc.cast_needs(s, s.cast_volume), s.cast_part_a, s.cast_part_b)
        if s.cast_shrink > 0:
            layout.label(text="Scale the master to %.1f%% for shrinkage"
                         % (calc.shrink_scale(s.cast_shrink) * 100), icon='INFO')
        if s.mold_material != 'PRINTED':
            name = material_info('MOLD', s.mold_material)[0].lower()
            _draw_needs(layout, "Poured box, %.0f mm walls (%s)" % (s.box_wall, name),
                        calc.mold_needs(s, s.box_volume), s.mold_part_a, s.mold_part_b)
            if s.skin_volume >= 0:
                _draw_needs(layout, "Skin, %.1f mm (%s)" % (s.skin, name),
                            calc.mold_needs(s, s.skin_volume), s.mold_part_a, s.mold_part_b)
            elif not build.can_offset():
                layout.label(text="Skin amount needs Blender 5.1+", icon='INFO')


class DOTSBENCH_PT_mold_printer(_Sub, bpy.types.Panel):
    bl_label = "Printer & Export"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = settings(context)
        layout = self.layout
        draw_bed(layout, context)
        layout.prop(s, "printer", expand=True)
        col = layout.column(align=True)
        key = "resin" if s.printer == 'RESIN' else "fdm"
        col.prop(s, key + "_fit")
        col.prop(s, key + "_wall")
        col = layout.column(align=True)
        col.prop(s, "label_text")
        row = col.row(align=True)
        row.prop(s, "label_size", text="Height")
        row.prop(s, "label_depth")
        col.operator("dots_bench.mold_label_pieces", icon='FONT_DATA')
        layout.operator("dots_bench.mold_export", icon='EXPORT')
        layout.label(text="Select the pieces first.")


classes = (DOTSBENCH_PT_mold, DOTSBENCH_PT_mold_direction, DOTSBENCH_PT_mold_pouring, DOTSBENCH_PT_mold_parting,
           DOTSBENCH_PT_mold_box,
           DOTSBENCH_PT_mold_shell,
           DOTSBENCH_PT_mold_printed,
           DOTSBENCH_PT_mold_slip, DOTSBENCH_PT_mold_wax, DOTSBENCH_PT_mold_amounts, DOTSBENCH_PT_mold_printer)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
