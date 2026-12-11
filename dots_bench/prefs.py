"""Add-on preferences: which areas the sidebar shows, and where your
library folder is. Everything else you want on every computer goes in the
library folder, not here: these preferences stay on one computer."""

import os

import bpy
from bpy.props import BoolProperty, StringProperty

AREAS = (
    ('FIT', "Scale & Fit", "Size models against people, objects or known distances"),
    ('SPLIT', "Split for Printing", "Cut models into pieces with connectors, export"),
    ('STAMP', "Stamp & Cut", "Click exact-size shapes onto models"),
    ('MOLD', "Mold Making", "Check masters, lay out partings, work out amounts"),
    ('LIBRARY', "My Library", "Your printers, materials, defaults and stamps"),
    ('HELP', "Help Videos", "Record help videos of the tools; Live Link"),
)


def _library_changed(self, _context):
    from .userlib import store
    store.set_root(None)  # drop cached files
    path = bpy.path.abspath(self.library_path) if self.library_path else ""
    if path:
        try:
            store.ensure(os.path.normpath(path))
        except OSError as e:
            print("Dot's Bench: can't set up the library folder:", e)


class DotsBenchPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    show_fit: BoolProperty(name="Scale & Fit", default=True, description=AREAS[0][2])
    show_split: BoolProperty(name="Split for Printing", default=True,
                             description=AREAS[1][2])
    show_stamp: BoolProperty(name="Stamp & Cut", default=True, description=AREAS[2][2])
    show_mold: BoolProperty(name="Mold Making", default=True, description=AREAS[3][2])
    show_library: BoolProperty(name="My Library", default=True, description=AREAS[4][2])
    show_help: BoolProperty(name="Help Videos", default=True, description=AREAS[5][2])
    video_path: StringProperty(
        name="Video Folder", subtype='DIR_PATH', default="",
        description="Where help videos are saved. Empty: Videos\\Dot's Bench Help in "
        "your home folder")
    library_path: StringProperty(
        name="Library Folder", subtype='DIR_PATH', update=_library_changed,
        description="Folder for your printers, materials, defaults and stamps. Choose a "
        "synced folder (NextCloud, Dropbox…) to share them between computers; its "
        "subfolders and files are made when missing")

    def draw(self, context):
        layout = self.layout
        layout.label(text="Show in the sidebar:")
        row = layout.row()
        for key, _name, _desc in AREAS:
            row.prop(self, "show_" + key.lower())
        layout.separator()
        layout.label(text="Library folder (printers, materials, defaults, stamps):")
        from .userlib import ops
        box = layout.box()
        if ops.draw_folder(box, context):
            row = box.row(align=True)
            row.operator("dots_bench.library_open", icon='FILE_FOLDER')
            row.operator("dots_bench.library_asset_browser", icon='ASSET_MANAGER')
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
