"""Help Videos: record how-to videos of Dot's Bench's tools inside Blender,
with captions and callouts, and Live Link, which lets a helper on this
computer drive this Blender session."""

from . import live_link, overlay, panels, runner, scripts  # noqa: F401

_modules = (live_link, overlay, panels)


def register():
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
