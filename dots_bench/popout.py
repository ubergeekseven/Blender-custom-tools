"""Pop-out panels: a pie menu on a hotkey (Shift+Alt+D by default) that opens
any area's panel at the mouse, and a compact stamp settings box.

While stamping, the same hotkey pauses and opens the stamp settings dialog,
whose Stamp button carries on; see ``stamp.tool``.
"""

import bpy

HOTKEY = dict(type='D', value='PRESS', shift=True, alt=True)
PIE = "DOTSBENCH_MT_pie"

_keymaps = []


def is_hotkey(event):
    """True if ``event`` is the pie hotkey as currently bound."""
    for km, kmi in _keymaps:
        if kmi.active and event.type == kmi.type and event.value == 'PRESS' and \
                bool(event.shift) == bool(kmi.shift) and bool(event.ctrl) == bool(kmi.ctrl) \
                and bool(event.alt) == bool(kmi.alt) and bool(event.oskey) == bool(kmi.oskey):
            return True
    if not _keymaps:
        return event.type == HOTKEY['type'] and event.value == 'PRESS' and \
            event.shift and event.alt and not event.ctrl
    return False


class DOTSBENCH_OT_popout(bpy.types.Operator):
    """Open a Dot's Bench panel at the mouse"""
    bl_idname = "dots_bench.popout"
    bl_label = "Pop Out Panel"
    bl_options = {'INTERNAL'}

    panel: bpy.props.StringProperty()

    def execute(self, context):
        bpy.ops.wm.call_panel(name=self.panel, keep_open=True)
        return {'FINISHED'}


class DOTSBENCH_MT_pie(bpy.types.Menu):
    bl_label = "Dot's Bench"

    def draw(self, context):
        pie = self.layout.menu_pie()
        # Pie order: left, right, bottom, top, top-left, top-right,
        # bottom-left, bottom-right.
        pie.operator("dots_bench.popout", text="Scale & Fit",
                     icon='CON_SIZELIKE').panel = "DOTSBENCH_PT_fit"
        pie.operator("dots_bench.popout", text="Split for Printing",
                     icon='MOD_BOOLEAN').panel = "DOTSBENCH_PT_split"
        pie.operator("dots_bench.stamp_settings", text="Stamp Settings", icon='PREFERENCES')
        pie.operator("dots_bench.stamp", text="Stamp", icon='BRUSH_DATA')
        pie.operator("dots_bench.popout", text="Fill an Area",
                     icon='STICKY_UVS_DISABLE').panel = "DOTSBENCH_PT_stamp_fill_pop"
        pie.operator("dots_bench.stamp_apply", icon='CHECKMARK')
        pie.operator("dots_bench.export", text="Export for Printing", icon='EXPORT')
        pie.operator("dots_bench.popout", text="Mold Making",
                     icon='MOD_SOLIDIFY').panel = "DOTSBENCH_PT_mold"


def draw_stamp_settings(layout, context, compact=False):
    """The stamp's shape and size settings, shared by the sidebar and the
    pop-out box."""
    from .core.units import bu_to_mm
    s = context.scene.dots_bench_stamp
    if compact:
        layout.prop(s, "target")
    layout.prop(s, "operation", expand=True)
    col = layout.column(align=True)
    col.prop(s, "shape", text="")
    if s.shape == 'CUSTOM':
        col.prop(s, "custom_shape")
        col.prop(s, "custom_scale")
        if s.custom_shape is not None:
            d = s.custom_shape.dimensions * bu_to_mm(context) * s.custom_scale / 100.0
            col.label(text="%.2f × %.2f × %.2f mm" % (d.x, d.y, d.z))
            row = col.row(align=True)
            row.prop(s, "custom_lead", text="Into Surface")
            if compact:
                # A button here would leave this dialog open behind the
                # picker, so picking is E while stamping.
                col.label(text="E while stamping: click a face of %s" % s.custom_shape.name)
            else:
                row.operator("dots_bench.stamp_pick_face", text="", icon='EYEDROPPER')
    else:
        col.prop(s, "size")
        if s.shape in ('BOX', 'SLOT'):
            col.prop(s, "length")
        col.prop(s, "depth", text="Depth" if s.operation == 'CUT' else "Height")
    col.prop(s, "standoff")
    col.prop(s, "spin")
    if s.shape in ('ROUND', 'SLOT') and not compact:
        col.prop(s, "segments")
    layout.prop(s, "align", expand=True)
    if compact:
        layout.prop(s, "live")


def _view3d(context):
    """(area, region) of a 3D Viewport: the current one if possible."""
    areas = [context.area] if context.area is not None and context.area.type == 'VIEW_3D'         else [a for a in context.window.screen.areas if a.type == 'VIEW_3D']
    for area in areas:
        for region in area.regions:
            if region.type == 'WINDOW':
                return area, region
    return None, None


class DOTSBENCH_OT_stamp_settings(bpy.types.Operator):
    """Stamp settings at the mouse; Stamp starts stamping with them"""
    bl_idname = "dots_bench.stamp_settings"
    bl_label = "Stamp Settings"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        # A dialog closes itself on its button, so stamping can start with
        # the mouse free (a pop-up panel would keep catching the clicks).
        return context.window_manager.invoke_props_dialog(
            self, width=320, title="Stamp Settings", confirm_text="Stamp")

    def draw(self, context):
        draw_stamp_settings(self.layout, context, compact=True)

    def execute(self, context):
        area, region = _view3d(context)
        if area is None:
            self.report({'ERROR'}, "Needs a 3D Viewport")
            return {'CANCELLED'}
        with context.temp_override(area=area, region=region,
                                   space_data=area.spaces.active):
            bpy.ops.dots_bench.stamp('INVOKE_DEFAULT')
        return {'FINISHED'}


class DOTSBENCH_PT_stamp_fill_pop(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'HEADER'
    bl_label = "Fill an Area"
    bl_ui_units_x = 12

    def draw(self, context):
        from .stamp.tool import draw_fill
        self.layout.label(text="Fill an Area", icon='STICKY_UVS_DISABLE')
        draw_fill(self.layout, context)


def draw_hotkey(layout):
    """Show the pie hotkey in the preferences so it can be changed."""
    import rna_keymap_ui
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.user
    for km, kmi in _keymaps:
        km_user = kc.keymaps.get(km.name)
        if km_user is None:
            continue
        for item in km_user.keymap_items:
            if item.idname == kmi.idname and getattr(item.properties, "name", "") == PIE:
                layout.context_pointer_set("keymap", km_user)
                rna_keymap_ui.draw_kmi([], kc, km_user, item, layout, 0)
                return
    layout.label(text="Pie menu: Shift + Alt + D in the 3D Viewport")


classes = (DOTSBENCH_OT_popout, DOTSBENCH_OT_stamp_settings, DOTSBENCH_MT_pie,
           DOTSBENCH_PT_stamp_fill_pop)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:  # background mode
        return
    km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
    kmi = km.keymap_items.new("wm.call_menu_pie", **HOTKEY)
    kmi.properties.name = PIE
    _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
