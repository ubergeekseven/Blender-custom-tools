"""My Library: your printers, materials, defaults and stamps, kept in a
folder you choose (a synced folder keeps every computer the same)."""

from . import ops, store  # noqa: F401

modules = (ops,)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
