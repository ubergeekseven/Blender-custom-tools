"""Play a help-video script in the open Blender window and record it.

A script is a generator function taking a ``Tutor``. It sets callouts and
runs tools through the Tutor, and yields how many seconds to hold before
the next step:

    def silicone_box(t):
        t.title("Silicone Box", "Dot's Bench: Mold Making")
        yield 3
        t.caption("Build the printed pieces", step=True)
        t.press("Build Box", "dots_bench.mold_build_box")
        yield 3

Playing happens on Blender's timer, so the window keeps drawing between
steps. While recording, ffmpeg films the Blender window (without the
mouse pointer) to a raw file, then makes a 1920x1080 MP4 of it, and the
captions go into a .vtt subtitle file next to it.

Everything a script changes is in its own scene, which is left behind for
you to look at; the window's layout is put back when it ends.
"""

import ctypes
import math
import os
import subprocess
import tempfile
import threading
import time
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import overlay

# Longer than this, a busy moment is cut out of the video (seconds).
CUT_OVER = 0.25
TICK = 1.0 / 30.0
SCENE_NAME = "Dot's Bench Help"

_current = {"tutor": None}


def current():
    return _current["tutor"]


def _view3d(window):
    """The biggest 3D Viewport in ``window`` and its main region."""
    areas = [a for a in window.screen.areas if a.type == 'VIEW_3D']
    if not areas:
        return None, None
    area = max(areas, key=lambda a: a.width * a.height)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return area, region


class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                ("r", ctypes.c_long), ("b", ctypes.c_long)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint), ("flags", ctypes.c_uint),
                ("showCmd", ctypes.c_uint), ("ptMin", ctypes.c_long * 2),
                ("ptMax", ctypes.c_long * 2), ("rc", RECT)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT),
                ("dwFlags", ctypes.c_ulong)]


def _monitors():
    """Screen rectangles (x, y, w, h) of every monitor."""
    user32 = ctypes.windll.user32
    out = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
                              ctypes.POINTER(RECT), ctypes.c_void_p)

    def each(hmon, _hdc, _rc, _data):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(ctypes.c_void_p(hmon), ctypes.byref(mi))
        r = mi.rcMonitor
        dpi_x, dpi_y = ctypes.c_uint(96), ctypes.c_uint(96)
        try:
            ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(hmon), 0,
                                                  ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        except (AttributeError, OSError):
            pass
        out.append((r.l, r.t, r.r - r.l, r.b - r.t, dpi_x.value))
        return True
    cb = proc(each)
    user32.EnumDisplayMonitors(None, None, cb, None)
    return out


def best_monitor():
    """A 16:9 monitor at 1080 lines or more, preferring 100% scaling (so the
    interface looks as it usually does), then the smallest. (x, y, w, h)."""
    mons = _monitors()
    if not mons:
        return None
    m = min(mons, key=lambda m: (abs(m[2] / m[3] - 16 / 9) > 0.02, m[3] < 1080,
                                 m[4] != 96, m[2] * m[3]))
    return m[:4]


def get_placement():
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    ctypes.windll.user32.GetWindowPlacement(ctypes.c_void_p(_hwnd()), ctypes.byref(wp))
    return wp


def set_placement(wp):
    hwnd = ctypes.c_void_p(_hwnd())
    ctypes.windll.user32.SetWindowPlacement(hwnd, ctypes.byref(wp))
    if wp.showCmd == 3:                     # SW_SHOWMAXIMIZED
        ctypes.windll.user32.ShowWindow(hwnd, 3)


def move_to(mon):
    """Put the Blender window (not maximized) over monitor ``mon``."""
    user32 = ctypes.windll.user32
    hwnd = ctypes.c_void_p(_hwnd())
    user32.ShowWindow(hwnd, 9)   # SW_RESTORE
    x, y, w, h = mon
    user32.SetWindowPos(hwnd, None, x + 40, y + 40, w - 80, h - 80, 0x0004)  # NOZORDER


def _hwnd():
    user32 = ctypes.windll.user32
    pid = os.getpid()
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if "Blender" in buf.value:
                found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    if not found:
        raise RuntimeError("Couldn't find the Blender window")
    return found[0]


def _dxgi_output(x, y):
    """(index, left, top) of the display output, on the first graphics
    adapter, holding the screen point x, y: the numbering ffmpeg's ddagrab
    uses. None when it isn't on that adapter."""
    dxgi = ctypes.windll.dxgi

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                    ("d", ctypes.c_ubyte * 8)]

    class OUTPUT_DESC(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar * 32), ("rc", RECT), ("attached", ctypes.c_int),
                    ("rotation", ctypes.c_int), ("monitor", ctypes.c_void_p)]

    iid = GUID(0x7b7166ec, 0x21c7, 0x44ae,
               (ctypes.c_ubyte * 8)(0xb2, 0x1a, 0xc9, 0xae, 0x32, 0x1a, 0xe3, 0x69))

    def call(obj, index, restype, *args):
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[type(a) for a in args])(vtbl[index])
        return fn(obj, *args)

    factory = ctypes.c_void_p()
    if dxgi.CreateDXGIFactory(ctypes.byref(iid), ctypes.byref(factory)) != 0:
        return None
    adapter = ctypes.c_void_p()
    found = None
    try:
        if call(factory, 7, ctypes.c_long, ctypes.c_uint(0),        # EnumAdapters
                ctypes.pointer(adapter)) != 0:
            return None
        i = 0
        while found is None:
            output = ctypes.c_void_p()
            if call(adapter, 7, ctypes.c_long, ctypes.c_uint(i),    # EnumOutputs
                    ctypes.pointer(output)) != 0:
                break
            desc = OUTPUT_DESC()
            call(output, 7, ctypes.c_long, ctypes.pointer(desc))   # GetDesc
            call(output, 2, ctypes.c_ulong)                        # Release
            r = desc.rc
            if r.l <= x < r.r and r.t <= y < r.b:
                found = (i, r.l, r.t)
            i += 1
    finally:
        if adapter:
            call(adapter, 2, ctypes.c_ulong)
        call(factory, 2, ctypes.c_ulong)
    return found


def _client_rect():
    """(x, y, w, h) on screen of this Blender's main window, in pixels."""
    user32 = ctypes.windll.user32
    hwnd = ctypes.c_void_p(_hwnd())

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    rc = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    w, h = rc.r - rc.l, rc.b - rc.t
    return pt.x, pt.y, w - w % 2, h - h % 2


class Recorder:
    def __init__(self, out_dir, name):
        os.makedirs(out_dir, exist_ok=True)
        self.raw = os.path.join(out_dir, name + ".raw.mkv")
        self.mp4 = os.path.join(out_dir, name + ".mp4")
        self.vtt = os.path.join(out_dir, name + ".vtt")
        self.proc = None
        self.started = threading.Event()
        self.t0 = None

    def start(self):
        x, y, w, h = _client_rect()
        out = None
        try:
            out = _dxgi_output(x + w // 2, y + h // 2)
        except Exception:
            traceback.print_exc()
        if out is not None:
            # Desktop Duplication: keeps working when Windows hands a full
            # screen window straight to the display (gdigrab goes black then).
            idx, ox, oy = out
            src = ["-f", "lavfi", "-i",
                   "ddagrab=output_idx=%d:framerate=30:draw_mouse=0:offset_x=%d:offset_y=%d:"
                   "video_size=%dx%d,hwdownload,format=bgra" % (idx, x - ox, y - oy, w, h)]
        else:
            src = ["-f", "gdigrab", "-framerate", "30", "-draw_mouse", "0",
                   "-offset_x", str(x), "-offset_y", str(y),
                   "-video_size", "%dx%d" % (w, h), "-i", "desktop"]
        cmd = ["ffmpeg", "-hide_banner", "-y"] + src + [
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14",
               "-pix_fmt", "yuv420p", self.raw]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        buf = b""
        # ffmpeg's messages, for tracing a bad capture (%TEMP%, last video).
        log = open(os.path.join(tempfile.gettempdir(), "dots_bench_capture.log"), "wb")
        try:
            for chunk in iter(lambda: self.proc.stderr.read(64), b""):
                buf += chunk
                if not self.started.is_set() and (b"Press [q]" in buf or b"frame=" in buf):
                    self.t0 = time.monotonic()
                    self.started.set()
                    log.write(b"[started]\n")
                log.write(chunk.replace(b"\r", b"\n") if b"frame=" not in chunk else b"")
                buf = buf[-4096:]
        finally:
            log.close()
        self.started.set()

    def stop(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.write(b"q")
            self.proc.stdin.flush()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def finish(self, cues, end, cuts=()):
        """Make the 1080p MP4 and the subtitles (in the background), leaving
        out ``cuts``: (start, end) seconds where Blender was busy and the
        picture stood still."""
        cuts = sorted(cuts)

        def shift(t):
            return t - sum(min(max(t - a, 0.0), b - a) for a, b in cuts)
        with open(self.vtt, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n")
            for i, (t, text) in enumerate(cues):
                t1 = cues[i + 1][0] if i + 1 < len(cues) else end
                if text and t1 > t:
                    f.write("%s --> %s\n%s\n\n" % (_ts(shift(t)), _ts(shift(t1)), text))
        vf = ""
        if cuts:
            vf = ("select='not(%s)',setpts=N/30/TB," %
                  "+".join("between(t,%.3f,%.3f)" % c for c in cuts))
        vf += ("scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,"
               "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x101216,fps=30")
        cmd = ["ffmpeg", "-hide_banner", "-y", "-i", self.raw, "-vf", vf, "-c:v", "libx264",
               "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", "-an", self.mp4]

        def run():
            r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                try:
                    os.remove(self.raw)
                except OSError:
                    pass
        threading.Thread(target=run, daemon=True).start()


def _ts(t):
    t = max(t, 0.0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return "%02d:%02d:%06.3f" % (h, m, s)


class Tutor:
    """What a script uses to show callouts and drive Blender."""

    def __init__(self, name, script, out_dir=None, record=True, fullscreen=True):
        self.name = name
        self.gen = script(self)
        self.recorder = Recorder(out_dir, name) if record else None
        self.fullscreen = fullscreen
        self.window = bpy.context.window_manager.windows[0]
        self.area, self.region = _view3d(self.window)
        if self.area is None:
            raise RuntimeError("Needs a 3D Viewport in the main window")
        self.space = self.area.spaces.active
        self.wait_until = 0.0
        self.anims = []
        self.cues = []
        self.cuts = []
        self.first_hold = None
        self.steps = 0
        self.total_steps = 0
        self.saved = {}
        self.error = None
        self.state = "starting"
        self._maximized = False

    # -- the window -------------------------------------------------------

    def override(self):
        return bpy.context.temp_override(window=self.window, area=self.area,
                                         region=self.region, screen=self.window.screen)

    def op(self, idname, **kw):
        group, name = idname.split(".", 1)
        fn = getattr(getattr(bpy.ops, group), name)
        with self.override():
            return fn(**kw)

    def setup(self):
        from ..core import panel
        win = self.window
        self.saved["scene"] = win.scene
        scene = bpy.data.scenes.get(SCENE_NAME)
        if scene is not None:
            for o in list(scene.objects):
                bpy.data.objects.remove(o)
            for c in list(scene.collection.children_recursive):
                if c.users <= 1:
                    bpy.data.collections.remove(c)
        else:
            scene = bpy.data.scenes.new(SCENE_NAME)
        scene.unit_settings.system = 'METRIC'
        scene.unit_settings.length_unit = 'MILLIMETERS'
        scene.unit_settings.scale_length = 0.001
        win.scene = scene
        self.scene = scene
        # A tidy, big 3D Viewport with the sidebar on Dot's Bench.
        with self.override():
            bpy.ops.screen.screen_full_area(use_hide_panels=False)
        self._maximized = True
        self.area, self.region = _view3d(self.window)
        self.space = self.area.spaces.active
        sp = self.space
        self.saved["view"] = (sp.show_region_ui, sp.overlay.show_text, sp.overlay.show_stats,
                              sp.show_gizmo_navigate, sp.clip_start, sp.clip_end)
        sp.show_region_ui = True
        sp.overlay.show_text = False
        sp.overlay.show_stats = False
        sp.show_gizmo_navigate = False
        sp.clip_start, sp.clip_end = 0.1, 10000.0
        sp.shading.type = 'SOLID'
        for r in self.area.regions:
            if r.type == 'UI':
                self.saved["tab"] = r.active_panel_category
                try:
                    r.active_panel_category = panel.CATEGORY
                except (TypeError, ValueError):
                    pass
        if self.fullscreen:
            # Full screen on a 16:9 monitor, so the video has no black bars.
            try:
                self.saved["placement"] = get_placement()
                mon = best_monitor()
                if mon is not None:
                    move_to(mon)
            except Exception:
                traceback.print_exc()
            with self.override():
                bpy.ops.wm.window_fullscreen_toggle()
        overlay.reset()
        overlay.STATE["on"] = True

    def restore(self):
        from ..core import panel
        panel.FOCUS = None
        overlay.reset()
        for cls in self.saved.pop("opened", {}).values():
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass
        try:
            if self.fullscreen:
                with self.override():
                    bpy.ops.wm.window_fullscreen_toggle()
                if self.saved.get("placement") is not None:
                    wp = self.saved.pop("placement")
                    # Blender leaves full screen a moment later; put the
                    # window back (maximized if it was) after that.
                    for delay in (0.6, 1.5):
                        bpy.app.timers.register(lambda: set_placement(wp), first_interval=delay)
        except Exception:
            traceback.print_exc()
        sp = self.space
        if "view" in self.saved:
            (sp.show_region_ui, sp.overlay.show_text, sp.overlay.show_stats,
             sp.show_gizmo_navigate, sp.clip_start, sp.clip_end) = self.saved["view"]
        for r in self.area.regions:
            if r.type == 'UI' and self.saved.get("tab"):
                try:
                    r.active_panel_category = self.saved["tab"]
                except (TypeError, ValueError):
                    pass
        if self._maximized:
            try:
                with self.override():
                    bpy.ops.screen.back_to_previous()
            except Exception:
                traceback.print_exc()
        if self.saved.get("scene") is not None:
            self.window.scene = self.saved["scene"]
            remove_scene()
        overlay.redraw()

    # -- callouts -----------------------------------------------------------

    def _cue(self, text):
        if self.recorder is not None:
            t0 = self.recorder.t0
            self.cues.append((time.monotonic() - t0 if t0 is not None else 0.0, text))

    def title(self, title, sub=""):
        overlay.STATE["title"] = (title, sub)
        overlay.STATE["caption"] = ""
        self._cue("%s. %s" % (title, sub) if sub else title)

    def caption(self, text, step=True):
        overlay.STATE["title"] = None
        if step:
            self.steps += 1
            overlay.STATE["step"] = "Step %d of %d" % (self.steps, self.total_steps) \
                if self.total_steps else "Step %d" % self.steps
        overlay.STATE["caption"] = text
        self._cue(text)

    def press(self, label, idname=None, **kw):
        """Show "Click: label" and run the operator at once."""
        overlay.STATE["press"] = (label, time.monotonic())
        if idname:
            result = self.op(idname, **kw)
            if 'FINISHED' not in result:
                raise RuntimeError("%s didn't finish: %s" % (idname, result))
            return result

    def click(self, label, idname, before=1.0, **kw):
        """Show "Click: label", hold, then run the operator, so the viewer
        sees the panel before and after: ``yield from t.click(...)``."""
        overlay.STATE["press"] = (label, time.monotonic())
        yield before
        self.press(label, idname, **kw)
        overlay.STATE["press"] = (label, time.monotonic() - before)

    def markers(self, items):
        overlay.STATE["markers"] = [(Vector(p), s) for p, s in items]

    def sidebar(self, on=True):
        overlay.STATE["sidebar"] = on

    def focus(self, *panel_names):
        """Show only these Dot's Bench panels, open."""
        from ..core import panel
        shown = set()
        opened = self.saved.setdefault("opened", {})
        for name in panel_names:
            cls = getattr(bpy.types, name, None)
            if cls is not None and 'DEFAULT_CLOSED' in getattr(cls, "bl_options", set()):
                if name not in opened:
                    opened[name] = _open_copy(cls)
                shown.add(opened[name].__name__)
            else:
                shown.add(name)
        panel.FOCUS = shown or None
        for r in self.area.regions:
            if r.type == 'UI':
                r.tag_redraw()

    # -- the view -------------------------------------------------------------

    def view(self, direction=(0.3, -1.0, 0.45), around=None, distance=None, seconds=0.0):
        """Look at ``around`` from ``direction``, smoothly over ``seconds``."""
        rv3d = self.space.region_3d
        d = Vector(direction).normalized()
        rot = (-d).to_track_quat('-Z', 'Y')
        target = Vector(around) if around is not None else rv3d.view_location.copy()
        dist = distance if distance is not None else rv3d.view_distance
        rv3d.view_perspective = 'PERSP'
        if seconds <= 0:
            rv3d.view_rotation, rv3d.view_location, rv3d.view_distance = rot, target, dist
            return
        start = (rv3d.view_rotation.copy(), rv3d.view_location.copy(), rv3d.view_distance)
        self._animate(seconds, lambda f: self._set_view(start, (rot, target, dist), f))

    def frame(self, lo, hi, direction=(0.3, -1.0, 0.45), seconds=0.0, fill=4.2):
        """Fit the box lo..hi in the part of the view the caption and the
        sidebar leave free."""
        lo, hi = Vector(lo), Vector(hi)
        centre = (lo + hi) / 2
        r = (hi - lo).length / 2
        d = Vector(direction).normalized()
        rot = (-d).to_track_quat('-Z', 'Y')
        up = rot @ Vector((0, 1, 0))
        right = rot @ Vector((1, 0, 0))
        # Aim a little low and right so the model sits up and left of the
        # caption and the sidebar.
        target = centre - up * r * 0.28 + right * r * 0.30
        self.view(direction, around=target, distance=r * fill, seconds=seconds)

    def _set_view(self, a, b, f):
        rv3d = self.space.region_3d
        rv3d.view_rotation = a[0].slerp(b[0], f)
        rv3d.view_location = a[1].lerp(b[1], f)
        rv3d.view_distance = a[2] + (b[2] - a[2]) * f

    def orbit(self, degrees, seconds):
        rv3d = self.space.region_3d
        start = rv3d.view_rotation.copy()

        def step(f):
            rv3d.view_rotation = Quaternion((0, 0, 1), -math.radians(degrees) * f) @ start
        self._animate(seconds, step, ease=False)

    def move(self, obj, offset, seconds):
        start = obj.location.copy()
        end = start + Vector(offset)
        self._animate(seconds, lambda f: setattr(obj, "location", start.lerp(end, f)))

    def _animate(self, seconds, fn, ease=True):
        self.anims.append((time.monotonic(), seconds, fn, ease))

    # -- playing ----------------------------------------------------------------

    def start(self):
        _current["tutor"] = self
        try:
            self.setup()
            # Everything before the script's first hold (setting up the
            # model, the title card) happens before filming starts.
            try:
                self.first_hold = float(next(self.gen) or 0)
            except StopIteration:
                self.first_hold = 0.0
            # Let the window settle into full screen before filming it.
            self.state = "settling"
            self.wait_until = time.monotonic() + 1.5
        except Exception:
            self.error = traceback.format_exc()
            self._end()
            raise
        bpy.app.timers.register(self._tick, first_interval=0.3)

    def stop(self):
        self.error = self.error or "Stopped"
        self._end()

    def _tick(self):
        if _current["tutor"] is not self:
            return None
        try:
            now = time.monotonic()
            if self.state == "settling":
                if now < self.wait_until:
                    overlay.redraw()
                    return 0.1
                if self.recorder is not None:
                    self.recorder.start()
                    self.state = "waiting for recorder"
                else:
                    self.state = "playing"
                    self.wait_until = now
            if self.state == "waiting for recorder":
                if not self.recorder.started.wait(0):
                    return 0.1
                self.state = "playing"
                self.wait_until = now + (self.first_hold or 0.5)
            if self.anims:
                keep = []
                for t0, dur, fn, ease in self.anims:
                    f = min(1.0, (now - t0) / dur) if dur > 0 else 1.0
                    fn(f * f * (3 - 2 * f) if ease else f)
                    if f < 1.0:
                        keep.append((t0, dur, fn, ease))
                self.anims = keep
            overlay.redraw()
            if now < self.wait_until or self.anims:
                return TICK
            busy_from = time.monotonic()
            try:
                hold = next(self.gen)
            except StopIteration:
                self._end()
                return None
            busy_to = time.monotonic()
            t0 = self.recorder.t0 if self.recorder is not None else None
            if t0 is not None and busy_to - busy_from > CUT_OVER:
                # Blender stood still working: cut that out of the video.
                self.cuts.append((busy_from - t0 + 0.1, busy_to - t0))
            self.wait_until = busy_to + float(hold or 0)
            return TICK
        except Exception:
            self.error = traceback.format_exc()
            print(self.error)
            self._end()
            return None

    def _end(self):
        if _current["tutor"] is self:
            _current["tutor"] = None
        end = None
        if self.recorder is not None and self.recorder.t0 is not None:
            end = time.monotonic() - self.recorder.t0
        if self.recorder is not None:
            self.recorder.stop()
        try:
            self.restore()
        except Exception:
            traceback.print_exc()
        if self.recorder is not None and self.recorder.t0 is not None and not self.error:
            self.recorder.finish(self.cues, end, self.cuts)
        self.state = "failed" if self.error else "done"


def _open_copy(cls):
    """An open copy of a closed-by-default panel, registered under a name of
    its own. (Blender remembers a panel's open state by name and Python
    can't open it, but a name it hasn't seen starts open.)"""
    name = cls.__name__ + "_video"
    attrs = {k: v for k, v in cls.__dict__.items()
             if k not in ("bl_rna", "__dict__", "__weakref__")}
    attrs["bl_idname"] = name
    attrs["bl_options"] = set(getattr(cls, "bl_options", set())) - {'DEFAULT_CLOSED'}
    copy = type(name, cls.__bases__, attrs)
    bpy.utils.register_class(copy)
    return copy


def remove_scene():
    """Delete the help-video scene and everything made in it."""
    scene = bpy.data.scenes.get(SCENE_NAME)
    if scene is None or any(w.scene == scene for w in bpy.context.window_manager.windows):
        return
    data = []
    for o in list(scene.objects):
        if len(o.users_scene) <= 1:
            data.append(o.data)
            bpy.data.objects.remove(o)
    for c in list(scene.collection.children_recursive):
        if c.users <= 1:
            bpy.data.collections.remove(c)
    bpy.data.scenes.remove(scene)
    for d in data:
        if d is not None and d.users == 0 and isinstance(d, bpy.types.Mesh):
            bpy.data.meshes.remove(d)


def play(name, script, out_dir, record=True, fullscreen=True, total_steps=0):
    if current() is not None:
        raise RuntimeError("A help video is already playing")
    t = Tutor(name, script, out_dir, record, fullscreen)
    t.total_steps = total_steps
    t.start()
    return t
