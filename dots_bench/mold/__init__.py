"""Mold Making: check a master, find how it comes out of the mold, lay out the
parting, work out material amounts and export the printed pieces.

Mold types (poured silicone boxes, skins with hard shells, printed molds for
concrete and plaster, slip and wax) are built on top of these, phase by
phase. Parts are adapted from EasyMold (GPL-3.0-or-later); see the file
headers.
"""

from . import box, flow, labels, ops, panels, pmold, settings, shell, slip, wax

modules = (settings, ops, flow, box, shell, pmold, slip, wax, labels, panels)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
