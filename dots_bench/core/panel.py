"""Base for Dot's Bench sidebar panels."""

import bpy

ROOT = __package__.rsplit(".", 1)[0]  # the add-on's own package name
CATEGORY = "Dot's Bench"


def prefs(context=None):
    """The add-on's preferences, or None when it is loaded without being
    installed (tests, scripts)."""
    addon = (context or bpy.context).preferences.addons.get(ROOT)
    return addon.preferences if addon is not None else None


def area_shown(context, area):
    p = prefs(context)
    return p is None or getattr(p, "show_" + area.lower(), True)


def draw_bed(layout, context, fill=False):
    """Printer choice and bed size, the same everywhere they appear."""
    s = context.scene.dots_bench
    col = layout.column(align=True)
    row = col.row(align=True)
    row.prop(s, "printer_model", text="")
    row.operator("dots_bench.library_save_printer", text="", icon='ADD')
    sub = row.row(align=True)
    sub.enabled = s.printer_model.startswith("USER_")
    sub.operator("dots_bench.library_remove_printer", text="", icon='REMOVE')
    row = col.row(align=True)
    row.label(text="Bed (mm)")
    row.prop(s, "bed_x", text="")
    row.prop(s, "bed_y", text="")
    row.prop(s, "bed_z", text="")
    if fill:
        col.prop(s, "bed_fill")
    return col


# While a help video plays: the names of the only panels to show.
FOCUS = None


class BenchPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY
    bench_area = None  # 'FIT', 'SPLIT', 'STAMP'… for top-level panels

    @classmethod
    def poll(cls, context):
        if FOCUS is not None and cls.__name__ not in FOCUS:
            return False
        return cls.bench_area is None or area_shown(context, cls.bench_area)
