"""Split for Printing: cut with planes, add connectors, hollow, export."""

from . import autosplit, export, ops_split, panels

modules = (ops_split, autosplit, export, panels)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
