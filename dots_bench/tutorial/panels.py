"""Help Videos panel: Live Link, and recording the help videos."""

import os

import bpy
from bpy.props import BoolProperty, StringProperty

from . import live_link, runner, scripts
from ..core.panel import BenchPanel, prefs


def video_folder(context):
    p = prefs(context)
    path = bpy.path.abspath(p.video_path) if p is not None and p.video_path else ""
    return os.path.normpath(path) if path else os.path.join(
        os.path.expanduser("~"), "Videos", "Dot's Bench Help")


class DOTSBENCH_OT_help_video(bpy.types.Operator):
    """Play a help video in this window and record it to the video folder
    (as an MP4 and a .vtt subtitle file). It works in a scene of its own and
    puts the window back afterwards. Stop Video ends it early"""
    bl_idname = "dots_bench.help_video"
    bl_label = "Record Help Video"

    name: StringProperty(options={'HIDDEN'})
    record: BoolProperty(name="Record", default=True)
    fullscreen: BoolProperty(name="Full Screen", default=True)

    @classmethod
    def poll(cls, context):
        return runner.current() is None and context.mode == 'OBJECT'

    def execute(self, context):
        if self.name not in scripts.SCRIPTS:
            self.report({'ERROR'}, "No help video called %s" % self.name)
            return {'CANCELLED'}
        _label, script, steps = scripts.SCRIPTS[self.name]
        try:
            runner.play(self.name, script, video_folder(context), self.record,
                        self.fullscreen, steps)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        return {'FINISHED'}


class DOTSBENCH_OT_help_video_stop(bpy.types.Operator):
    """Stop the help video that's playing (nothing is saved)"""
    bl_idname = "dots_bench.help_video_stop"
    bl_label = "Stop Video"

    @classmethod
    def poll(cls, context):
        return runner.current() is not None

    def execute(self, context):
        runner.current().stop()
        return {'FINISHED'}


class DOTSBENCH_OT_help_video_folder(bpy.types.Operator):
    """Open the folder the help videos are saved in"""
    bl_idname = "dots_bench.help_video_folder"
    bl_label = "Open Video Folder"

    def execute(self, context):
        path = video_folder(context)
        os.makedirs(path, exist_ok=True)
        bpy.ops.wm.path_open(filepath=path)
        return {'FINISHED'}


class DOTSBENCH_PT_help(BenchPanel, bpy.types.Panel):
    bl_label = "Help Videos"
    bl_options = {'DEFAULT_CLOSED'}
    bench_area = 'HELP'

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        on = live_link.is_on()
        row = col.row(align=True)
        row.alert = on
        row.operator("dots_bench.live_link", text="Live Link: On" if on else "Live Link: Off",
                     icon='LINKED' if on else 'UNLINKED', depress=on)
        if on:
            col.label(text="A helper on this computer can run")
            col.label(text="scripts here. Turn it off when done.")
        layout.separator()
        playing = runner.current()
        if playing is not None:
            layout.label(text="Playing: %s" % playing.name, icon='REC')
            layout.operator("dots_bench.help_video_stop", icon='CANCEL')
        col = layout.column(align=True)
        for key, (label, _script, _n) in scripts.SCRIPTS.items():
            col.operator("dots_bench.help_video", text=label, icon='FILE_MOVIE').name = key
        p = prefs(context)
        if p is not None:
            layout.prop(p, "video_path", text="")
        layout.operator("dots_bench.help_video_folder", icon='FILE_FOLDER')


classes = (DOTSBENCH_OT_help_video, DOTSBENCH_OT_help_video_stop,
           DOTSBENCH_OT_help_video_folder, DOTSBENCH_PT_help)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    if runner.current() is not None:
        runner.current().stop()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
