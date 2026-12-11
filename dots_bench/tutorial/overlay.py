"""Callouts drawn over the 3D Viewport for help videos: a title card, a
caption with the step number, a badge for the button being clicked,
labelled markers on the model, and a highlight round the sidebar.

They only draw; nothing in the scene changes. Sizes are for a 1080-pixel
tall window and scale with it.
"""

import math
import time

import blf
import bpy
import gpu
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

ACCENT = (1.0, 0.62, 0.15, 1.0)      # orange
PANEL = (0.06, 0.07, 0.09, 0.82)
WHITE = (1.0, 1.0, 1.0, 1.0)
DIM = (0.80, 0.83, 0.88, 1.0)
FONT = 0

STATE = {
    "on": False,
    "title": None,          # (title, subtitle)
    "caption": "",
    "step": "",
    "press": None,          # (text, time shown)
    "markers": [],          # (world point, text)
    "sidebar": False,
}
_handles = []


def reset():
    STATE.update(on=False, title=None, caption="", step="", press=None, markers=[],
                 sidebar=False)


# --------------------------------------------------------------------------
# Drawing helpers
# --------------------------------------------------------------------------

def _shader():
    return gpu.shader.from_builtin('UNIFORM_COLOR')


def _tris(verts, color):
    sh = _shader()
    batch = batch_for_shader(sh, 'TRIS', {"pos": verts})
    gpu.state.blend_set('ALPHA')
    sh.bind()
    sh.uniform_float("color", color)
    batch.draw(sh)


def rounded_rect(x, y, w, h, r, color):
    r = max(0.0, min(r, w / 2, h / 2))
    pts = []
    for cx, cy, a0 in ((x + w - r, y + h - r, 0), (x + r, y + h - r, 90),
                       (x + r, y + r, 180), (x + w - r, y + r, 270)):
        for i in range(7):
            a = math.radians(a0 + i * 15)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    c = (x + w / 2, y + h / 2)
    verts = []
    for i in range(len(pts)):
        verts += [c, pts[i], pts[(i + 1) % len(pts)]]
    _tris(verts, color)


def ring(x, y, r, width, color, segments=48):
    verts = []
    for i in range(segments):
        a0, a1 = 2 * math.pi * i / segments, 2 * math.pi * (i + 1) / segments
        o0 = (x + r * math.cos(a0), y + r * math.sin(a0))
        o1 = (x + r * math.cos(a1), y + r * math.sin(a1))
        i0 = (x + (r - width) * math.cos(a0), y + (r - width) * math.sin(a0))
        i1 = (x + (r - width) * math.cos(a1), y + (r - width) * math.sin(a1))
        verts += [o0, o1, i1, o0, i1, i0]
    _tris(verts, color)


def line(a, b, width, color):
    d = Vector(b) - Vector(a)
    if d.length < 1e-6:
        return
    n = Vector((-d.y, d.x)).normalized() * width * 0.5
    a, b = Vector(a), Vector(b)
    _tris([a + n, b + n, b - n, a + n, b - n, a - n], color)


def frame(x, y, w, h, width, color):
    _tris([(x, y), (x + w, y), (x + w, y + width), (x, y), (x + w, y + width), (x, y + width),
           (x, y + h - width), (x + w, y + h - width), (x + w, y + h), (x, y + h - width),
           (x + w, y + h), (x, y + h),
           (x, y), (x + width, y), (x + width, y + h), (x, y), (x + width, y + h), (x, y + h),
           (x + w - width, y), (x + w, y), (x + w, y + h), (x + w - width, y),
           (x + w, y + h), (x + w - width, y + h)], color)


def text(x, y, s, size, color=WHITE):
    blf.size(FONT, size)
    blf.color(FONT, *color)
    blf.position(FONT, x, y, 0)
    blf.draw(FONT, s)


def text_size(s, size):
    blf.size(FONT, size)
    return blf.dimensions(FONT, s)


def wrap(s, size, width):
    lines, cur = [], ""
    for word in s.split():
        trial = (cur + " " + word).strip()
        if cur and text_size(trial, size)[0] > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def _visible_width(area, region):
    """Width of the viewport not covered by the sidebar."""
    w = region.width
    for r in area.regions:
        if r.type == 'UI' and r.width > 1 and area.spaces.active.show_region_ui:
            if bpy.context.preferences.system.use_region_overlap:
                w -= r.width
    return max(w, 200)


# --------------------------------------------------------------------------
# The two draw callbacks
# --------------------------------------------------------------------------

def draw_view():
    if not STATE["on"]:
        return
    ctx = bpy.context
    area, region, rv3d = ctx.area, ctx.region, ctx.region_data
    if area is None or region is None:
        return
    u = region.height / 1080.0          # 1.0 at 1080p
    vw = _visible_width(area, region)
    now = time.monotonic()

    # Markers on the model: rings, then labels pushed outwards (left of the
    # middle go left, right go right) and stacked so none overlap, and kept
    # above the caption.
    pts = []
    for co, label in STATE["markers"]:
        p = location_3d_to_region_2d(region, rv3d, co) if rv3d else None
        if p is not None:
            pts.append((p, label))
    for p, _label in pts:
        ring(p.x, p.y, 16 * u, 4 * u, ACCENT)
        ring(p.x, p.y, 6 * u, 6 * u, ACCENT)
    if pts:
        mid = sum(p.x for p, _l in pts) / len(pts)
        floor = (250 if STATE["caption"] else 40) * u
        size, pad = 26 * u, 10 * u
        placed = []
        for p, label in sorted(pts, key=lambda pl: pl[0].y):
            if not label:
                continue
            tw, th = text_size(label, size)
            bw, bh = tw + 2 * pad, th + 2 * pad
            left = p.x < mid
            bx = p.x - 70 * u - bw if left else p.x + 70 * u
            bx = max(10 * u, min(bx, vw - bw - 10 * u))
            by = max(p.y + 40 * u, floor)
            if by + bh > region.height - 50 * u:      # keep it on screen
                by = max(floor, p.y - 40 * u - bh)
            while any(bx < x + w + 8 * u and x < bx + bw + 8 * u and
                      by < y + h + 8 * u and y < by + bh + 8 * u for x, y, w, h in placed):
                by += bh + 8 * u
            placed.append((bx, by, bw, bh))
            end = (bx + bw if left else bx, by + bh / 2)
            line((p.x, p.y), end, 3 * u, ACCENT)
            ring(p.x, p.y, 6 * u, 6 * u, ACCENT)
            rounded_rect(bx, by, bw, bh, 8 * u, PANEL)
            frame(bx, by, bw, bh, 2 * u, ACCENT)
            text(bx + pad, by + pad + th * 0.1, label, size)

    # Caption at the bottom.
    if STATE["caption"]:
        size = 34 * u
        lines = wrap(STATE["caption"], size, vw * 0.72)
        lh = size * 1.35
        step = STATE["step"]
        ssize = 24 * u
        h = lh * len(lines) + (ssize * 1.6 if step else 0) + 36 * u
        w = max(text_size(l, size)[0] for l in lines) + 64 * u
        if step:
            w = max(w, text_size(step, ssize)[0] + 64 * u)
        x, y = (vw - w) / 2, 60 * u
        rounded_rect(x, y, w, h, 14 * u, PANEL)
        _tris([(x, y + 14 * u), (x + 6 * u, y + 14 * u), (x + 6 * u, y + h - 14 * u),
               (x, y + 14 * u), (x + 6 * u, y + h - 14 * u), (x, y + h - 14 * u)], ACCENT)
        ty = y + h - 18 * u
        if step:
            ty -= ssize
            text(x + 32 * u, ty, step.upper(), ssize, ACCENT)
            ty -= ssize * 0.6
        for l in lines:
            ty -= lh
            text(x + 32 * u, ty + lh * 0.25, l, size)

    # The button being clicked.
    if STATE["press"]:
        label, t0 = STATE["press"]
        age = now - t0
        if age < 3.0:
            a = 1.0 if age < 2.4 else max(0.0, (3.0 - age) / 0.6)
            size = 30 * u
            msg = "Click:  " + label
            tw, th = text_size(msg, size)
            pad = 18 * u
            w, h = tw + 2 * pad, th + 2 * pad
            x, y = vw - w - 40 * u, region.height - h - 90 * u
            pop = 1.0 + 0.08 * max(0.0, 1.0 - age / 0.25)
            rounded_rect(x - (pop - 1) * w / 2, y - (pop - 1) * h / 2, w * pop, h * pop,
                         12 * u, (ACCENT[0], ACCENT[1], ACCENT[2], 0.95 * a))
            text(x + pad, y + pad + th * 0.1, msg, size, (0.08, 0.06, 0.04, a))

    # Title card.
    if STATE["title"]:
        title, sub = STATE["title"]
        _tris([(0, 0), (region.width, 0), (region.width, region.height), (0, 0),
               (region.width, region.height), (0, region.height)], (0.03, 0.04, 0.05, 0.78))
        size, ssize = 84 * u, 34 * u
        tw, th = text_size(title, size)
        cx, cy = vw / 2, region.height / 2
        text(cx - tw / 2, cy + 10 * u, title, size)
        _tris([(cx - 80 * u, cy - 14 * u), (cx + 80 * u, cy - 14 * u), (cx + 80 * u, cy - 8 * u),
               (cx - 80 * u, cy - 14 * u), (cx + 80 * u, cy - 8 * u), (cx - 80 * u, cy - 8 * u)],
              ACCENT)
        if sub:
            sw, _sh = text_size(sub, ssize)
            text(cx - sw / 2, cy - 70 * u, sub, ssize, DIM)
    gpu.state.blend_set('NONE')


def draw_sidebar():
    if not (STATE["on"] and STATE["sidebar"]):
        return
    region = bpy.context.region
    u = bpy.context.area.height / 1080.0 if bpy.context.area else 1.0
    pulse = 0.55 + 0.45 * math.sin(time.monotonic() * 4.0)
    c = (ACCENT[0], ACCENT[1], ACCENT[2], pulse)
    frame(3, 3, region.width - 6, region.height - 6, 5 * u, c)
    gpu.state.blend_set('NONE')


def redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def register():
    _handles.append((bpy.types.SpaceView3D.draw_handler_add(
        draw_view, (), 'WINDOW', 'POST_PIXEL'), 'WINDOW'))
    _handles.append((bpy.types.SpaceView3D.draw_handler_add(
        draw_sidebar, (), 'UI', 'POST_PIXEL'), 'UI'))


def unregister():
    for h, region in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(h, region)
    _handles.clear()
    reset()
