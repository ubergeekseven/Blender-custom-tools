"""Sidebar panels for splitting and exporting."""

import bpy

from ..core import sizing
from ..core.panel import BenchPanel as _Panel
from ..core.units import bu_to_mm
from .ops_split import get_target, pin_markers


class DOTSBENCH_PT_split(_Panel, bpy.types.Panel):
    bl_label = "Split for Printing"
    bench_area = 'SPLIT'

    def draw(self, context):
        s = context.scene.dots_bench
        layout = self.layout

        col = layout.column(align=True)
        col.prop(s, "target")
        target = get_target(context)
        if s.target is None:
            col.label(text="Using: %s" % (target.name if target else "nothing selected"),
                      icon='INFO')

        _draw_resized_warning(layout, context)
        if target is not None:
            _draw_size_step(layout, context, target)
        row = col.row(align=True)
        row.prop(s, "cut_plane")
        row.operator("dots_bench.add_cut_plane", text="", icon='ADD')

        col = layout.column(align=True)
        col.prop(s, "method")
        if s.method == 'BOOLEAN':
            col.prop(s, "hole_tolerant")
        col.prop(s, "separate")

        layout.prop(s, "units")


def _draw_size_step(layout, context, target):
    box = layout.box()
    status = sizing.size_status(target)
    d = sizing.dims(target) * bu_to_mm(context)
    if status == 'OK':
        box.label(text="1. Size is final", icon='CHECKMARK')
        box.label(text="%.1f × %.1f × %.1f mm" % (d.x, d.y, d.z))
        return
    box.alert = True
    box.label(text="1. Scale before you cut!", icon='ERROR')
    col = box.column(align=True)
    col.label(text="Now %.1f × %.1f × %.1f mm" % (d.x, d.y, d.z))
    if status == 'CHANGED':
        col.label(text="Size changed since you marked it final")
    col.label(text="Pins and holes are made at real")
    col.label(text="size; scaling later breaks the fit.")
    col.label(text="Check it with Head Fit below.")
    box.alert = False
    box.operator("dots_bench.confirm_size", icon='LOCKED')


def _draw_resized_warning(layout, context):
    resized = sizing.resized_after_cut(context.scene.objects)
    if not resized:
        return
    box = layout.box()
    box.alert = True
    box.label(text="Scaled after cutting: pins won't fit", icon='ERROR')
    col = box.column(align=True)
    for obj, ratio in resized[:6]:
        if sizing.HOLE_MM_KEY in obj:
            extra = ", holes now Ø%.2f mm" % (obj[sizing.HOLE_MM_KEY] * ratio)
        elif sizing.PIN_MM_KEY in obj:
            extra = ", pin now %.2f mm" % (obj[sizing.PIN_MM_KEY] * ratio)
        else:
            extra = ""
        col.label(text="%s at %.0f%%%s" % (obj.name, ratio * 100.0, extra))
    if len(resized) > 6:
        col.label(text="…and %d more" % (len(resized) - 6))
    box.alert = False
    box.operator("dots_bench.restore_cut_size", icon='LOOP_BACK')


class DOTSBENCH_PT_pins(_Panel, bpy.types.Panel):
    bl_label = "Connectors"
    bl_parent_id = "DOTSBENCH_PT_split"

    def draw_header(self, context):
        self.layout.prop(context.scene.dots_bench, "use_pins", text="")

    def draw(self, context):
        s = context.scene.dots_bench
        layout = self.layout
        layout.active = s.use_pins
        layout.prop(s, "connector", expand=True)

        col = layout.column(align=True)
        if s.connector == 'PINS':
            col.prop(s, "pin_diameter")
            col.prop(s, "pin_length")
            col.prop(s, "hole_clearance")
            col.prop(s, "hole_extra_depth")
            col.prop(s, "pin_chamfer")
            hole = s.pin_diameter + s.hole_clearance
            col.label(text="Hole Ø %.2f, %.2f deep each side" %
                      (hole, s.pin_length * 0.5 + s.hole_extra_depth))
            col.label(text="Pin across flats %.2f" % (s.pin_diameter * 0.8660254))
        elif s.connector == 'MAGNETS':
            col.prop(s, "magnet_diameter")
            col.prop(s, "magnet_thickness")
            col.prop(s, "magnet_clearance")
            col.prop(s, "magnet_depth_extra")
            col.label(text="Pocket Ø %.2f, %.2f deep each side" % (
                s.magnet_diameter + s.magnet_clearance,
                s.magnet_thickness + s.magnet_depth_extra))
            col.label(text="Check polarity before gluing magnets in")
        else:
            row = col.row(align=True)
            row.prop(s, "screw_size", text="")
            row.prop(s, "screw_anchor", text="")
            col.prop(s, "screw_clearance")
            col.prop(s, "screw_head_d")
            col.prop(s, "screw_anchor_d")
            col.prop(s, "screw_anchor_depth")
            col.prop(s, "screw_floor")
            col.prop(s, "screw_from_b")

        col = layout.column(align=True)
        col.prop(s, "pin_count", text="Count")
        col.prop(s, "min_wall")
        col.operator("dots_bench.auto_place_pins", text="Auto Place",
                     icon='SNAP_FACE_CENTER')
        row = col.row(align=True)
        row.operator("dots_bench.add_pin", text="Add at Cursor", icon='PIVOT_CURSOR')
        row.operator("dots_bench.clear_pins", text="Clear", icon='X')
        col.label(text="%d on this plane" % len(pin_markers(s.cut_plane)))

        col = layout.column(align=True)
        if s.connector == 'PINS':
            col.prop(s, "pin_layout")
        col.prop(s, "hole_segments")


class DOTSBENCH_PT_auto(_Panel, bpy.types.Panel):
    bl_label = "Auto Split & Hollow"
    bl_parent_id = "DOTSBENCH_PT_split"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = context.scene.dots_bench
        layout = self.layout
        col = layout.column(align=True)
        row = col.row(align=True)
        row.label(text="Bed (mm)")
        row.prop(s, "bed_x", text="")
        row.prop(s, "bed_y", text="")
        row.prop(s, "bed_z", text="")
        col.prop(s, "bed_fill")
        col.operator("dots_bench.suggest_cuts", icon='MOD_EXPLODE')
        col.prop(s, "auto_connectors")
        col.operator("dots_bench.split_all", icon='MOD_BOOLEAN')
        col = layout.column(align=True)
        col.label(text="Hollow (after splitting)")
        col.prop(s, "hollow_wall")
        col.prop(s, "hollow_drain")
        col.operator("dots_bench.hollow", icon='MOD_SOLIDIFY')


class DOTSBENCH_PT_do_split(_Panel, bpy.types.Panel):
    bl_label = "Cut"
    bl_parent_id = "DOTSBENCH_PT_split"
    bl_options = {'HIDE_HEADER'}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.scale_y = 1.4
        col.operator("dots_bench.split", icon='MOD_BOOLEAN')
        self.layout.operator("dots_bench.cut_face_down", icon='TRIA_DOWN_BAR')
        s = context.scene.dots_bench
        col = self.layout.column(align=True)
        row = col.row(align=True)
        row.label(text="Bed (mm)")
        row.prop(s, "bed_x", text="")
        row.prop(s, "bed_y", text="")
        row.prop(s, "bed_z", text="")
        col.operator("dots_bench.export", icon='EXPORT')


# Labels for the reference and the item in each sizing flow.


classes = (
    DOTSBENCH_PT_split,
    DOTSBENCH_PT_pins,
    DOTSBENCH_PT_do_split,
    DOTSBENCH_PT_auto,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
