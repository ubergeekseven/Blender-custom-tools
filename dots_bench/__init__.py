"""Dot's Bench: tools for making real things in Blender.

* Scale & Fit: size models against people, objects or known distances.
* Split for Printing: cut models into pieces with connectors, export.
* Stamp & Cut: click exact-size shapes onto a model and cut them out.
* Mold Making: check a master, lay out the parting, work out amounts.
* My Library: your printers, materials, defaults and stamps in a folder
  you choose, so synced computers share one setup.
* Shift+Alt+D in the 3D Viewport: pie menu that pops any of them out at the
  mouse.

Each area is a sub-package with its own ``register``; shared code is in
``core``. Settings shared by Fit and Split are in ``props``.
"""

# Read by Blender 4.1 and older; 4.2+ uses blender_manifest.toml.
bl_info = {
    "name": "Dot's Bench",
    "author": "ubergeekseven",
    "version": (0, 5, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > Dot's Bench",
    "description": "Size, split and stamp models at real size for making things",
    "category": "Mesh",
}

if "bpy" in locals():
    # Reload Scripts: reload every submodule, dependencies first.
    import importlib
    import sys
    _order = ("userlib.store", "core.units", "core.geometry", "core.sizing", "core.panel", "prefs",
              "fit.head", "fit.body", "fit.library", "props", "split.connectors",
              "split.ops_split", "fit.ops_fit", "fit.landmarks", "fit.measure", "fit.eyes",
              "fit.references", "fit.panels", "split.autosplit", "split.export",
              "split.panels", "popout", "stamp.tool", "mold.settings", "mold.analysis",
              "mold.parting", "mold.build", "mold.calc", "mold.ops", "mold.flow", "mold.box", "mold.shell", "mold.pmold", "mold.slip", "mold.wax", "mold.labels",
              "mold.panels", "tutorial.live_link", "tutorial.overlay", "tutorial.runner",
              "tutorial.scripts", "tutorial.panels",
              "userlib.ops", "core", "fit", "split", "stamp", "mold", "userlib", "tutorial")
    for _name in _order:
        _m = sys.modules.get(__name__ + "." + _name)
        if _m is not None:
            importlib.reload(_m)

import bpy  # noqa: E402,F401

from . import core, fit, mold, popout, prefs, props, split, stamp, tutorial, userlib  # noqa: E402,E501

# Registration order is also the order of the sidebar panels.
_modules = (prefs, props, core, fit, split, stamp, mold, userlib, tutorial, popout)


def register():
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
