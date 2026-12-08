"""Scale & Fit: size models against heads, body parts, real-world objects,
known distances or the print bed."""

from . import eyes, landmarks, measure, ops_fit, panels, references

modules = (ops_fit, landmarks, measure, eyes, references, panels)


def register():
    for m in modules:
        m.register()


def unregister():
    for m in reversed(modules):
        m.unregister()
