"""Add-on preferences: which areas the sidebar shows."""

import bpy
from bpy.props import BoolProperty

AREAS = (
    ('FIT', "Scale & Fit", "Size models against people, objects or known distances"),
    ('SPLIT', "Split for Printing", "Cut models into pieces with connectors, export"),
    ('STAMP', "Stamp & Cut", "Click exact-size shapes onto models"),
    ('MOLD', "Mold Making", "Check masters, lay out partings, work out amounts"),
)


class DotsBenchPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    show_fit: BoolProperty(name="Scale & Fit", default=True, description=AREAS[0][2])
    show_split: BoolProperty(name="Split for Printing", default=True,
                             description=AREAS[1][2])
    show_stamp: BoolProperty(name="Stamp & Cut", default=True, description=AREAS[2][2])
    show_mold: BoolProperty(name="Mold Making", default=True, description=AREAS[3][2])

    def draw(self, context):
        layout = self.layout
        layout.label(text="Show in the sidebar:")
        row = layout.row()
        for key, _name, _desc in AREAS:
            row.prop(self, "show_" + key.lower())
        layout.separator()
        layout.label(text="Pie menu (pops panels out at the mouse; also opens the")
        layout.label(text="stamp settings while stamping):")
        from . import popout
        popout.draw_hotkey(layout.box())


classes = (DotsBenchPreferences,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
