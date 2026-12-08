"""Stamp & Cut: click exact-size shapes onto a model and cut or add them."""

from . import tool

modules = (tool,)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
