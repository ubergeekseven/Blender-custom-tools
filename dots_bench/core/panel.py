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


class BenchPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY
    bench_area = None  # 'FIT', 'SPLIT', 'STAMP'… for top-level panels

    @classmethod
    def poll(cls, context):
        return cls.bench_area is None or area_shown(context, cls.bench_area)
