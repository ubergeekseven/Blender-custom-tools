"""Live Link: let a helper on this computer (Claude, or your own scripts)
run Python inside this Blender session.

Off until you turn it on. It listens on 127.0.0.1 only, so nothing on your
network can reach it, and every request has to carry a random key that is
made fresh each time it's turned on. The port and key are written to
``dots_bench_live_link.json`` in your temp folder, which only programs
running as you can read. Turn it off (or quit Blender) and it's gone.

Protocol: one JSON object per connection, ``{"key": ..., "code": ...}``,
answered with ``{"ok": bool, "result": str, "output": str, "error": str}``.
Code runs on Blender's main thread, one request at a time, in a namespace
that persists between requests (``bpy``, ``C`` for the context and ``D``
for bpy.data are ready). The value of a last line that is an expression
comes back as ``result``.
"""

import ast
import contextlib
import io
import json
import os
import queue
import secrets
import socket
import tempfile
import threading
import traceback

import bpy

PORT = 47652
INFO_FILE = os.path.join(tempfile.gettempdir(), "dots_bench_live_link.json")

_state = {"server": None, "thread": None, "key": None, "jobs": queue.Queue(),
          "namespace": None, "port": None, "count": 0}


def is_on():
    return _state["server"] is not None


def info():
    return {"port": _state["port"], "requests": _state["count"]}


def _run(code):
    ns = _state["namespace"]
    if ns is None:
        ns = _state["namespace"] = {"bpy": bpy, "__name__": "__live_link__"}
    ns["C"], ns["D"] = bpy.context, bpy.data
    out = io.StringIO()
    result = None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            tree = ast.parse(code, "<live link>")
            last = tree.body[-1] if tree.body and isinstance(tree.body[-1], ast.Expr) \
                else None
            if last is not None:
                tree.body.pop()
            exec(compile(tree, "<live link>", "exec"), ns)
            if last is not None:
                result = eval(compile(ast.Expression(last.value), "<live link>", "eval"), ns)
        return {"ok": True, "result": "" if result is None else repr(result)[:20000],
                "output": out.getvalue()[-20000:], "error": ""}
    except Exception:
        return {"ok": False, "result": "", "output": out.getvalue()[-20000:],
                "error": traceback.format_exc()[-20000:]}


def _pump():
    """Main thread: run waiting requests."""
    if not is_on():
        return None
    try:
        while True:
            code, reply, done = _state["jobs"].get_nowait()
            _state["count"] += 1
            reply.update(_run(code))
            done.set()
    except queue.Empty:
        pass
    # Put the key file back if something cleared it from the temp folder.
    _state["checked"] = _state.get("checked", 0) + 1
    if _state["checked"] % 40 == 0 and not os.path.exists(INFO_FILE):
        try:
            with open(INFO_FILE, "w", encoding="utf-8") as f:
                json.dump({"port": _state["port"], "key": _state["key"],
                           "pid": os.getpid()}, f)
        except OSError:
            pass
    return 0.05


def _serve(server, key):
    while True:
        try:
            conn, _addr = server.accept()
        except OSError:
            return   # closed
        threading.Thread(target=_handle, args=(conn, key), daemon=True).start()


def _handle(conn, key):
    with conn:
        try:
            conn.settimeout(30)
            data = b""
            while not data.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            req = json.loads(data.decode("utf-8"))
            if not secrets.compare_digest(str(req.get("key", "")), key):
                reply = {"ok": False, "error": "wrong key"}
            else:
                reply, done = {}, threading.Event()
                _state["jobs"].put((str(req.get("code", "")), reply, done))
                if not done.wait(float(req.get("timeout", 600))):
                    reply = {"ok": False, "error": "timed out waiting for Blender"}
            conn.settimeout(None)
            conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
        except Exception as e:  # a bad request must not stop the server
            try:
                conn.sendall((json.dumps({"ok": False, "error": str(e)}) + "\n").encode())
            except OSError:
                pass


KEEP = "dots_bench_live_link_keep"


def start(port=PORT, key=None):
    if is_on():
        return _state["port"]
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", port))
    server.listen(4)
    key = key or secrets.token_hex(16)
    _state.update(server=server, key=key, port=port, count=0, namespace=None)
    with open(INFO_FILE, "w", encoding="utf-8") as f:
        json.dump({"port": port, "key": key, "pid": os.getpid()}, f)
    t = threading.Thread(target=_serve, args=(server, key), daemon=True)
    _state["thread"] = t
    t.start()
    if not bpy.app.timers.is_registered(_pump):
        bpy.app.timers.register(_pump, first_interval=0.05, persistent=True)
    return port


def stop():
    server = _state["server"]
    _state.update(server=None, key=None, port=None, namespace=None)
    if server is not None:
        try:
            server.close()
        except OSError:
            pass
    try:
        os.remove(INFO_FILE)
    except OSError:
        pass
    if bpy.app.timers.is_registered(_pump):
        bpy.app.timers.unregister(_pump)


class DOTSBENCH_OT_live_link(bpy.types.Operator):
    """Turn Live Link on or off: while on, a helper on this computer (such
    as Claude) can run Python in this Blender session"""
    bl_idname = "dots_bench.live_link"
    bl_label = "Live Link"

    def execute(self, context):
        if is_on():
            stop()
            self.report({'INFO'}, "Live Link off")
        else:
            try:
                port = start()
            except OSError as e:
                self.report({'ERROR'}, "Couldn't start Live Link: %s" % e)
                return {'CANCELLED'}
            self.report({'INFO'}, "Live Link on, port %d (this computer only)" % port)
        return {'FINISHED'}


classes = (DOTSBENCH_OT_live_link,)


def reload_addon(package, source=None):
    """Reload Dot's Bench (after copying ``source``, a dots_bench folder,
    over the installed one), keeping Live Link on with the same key. Runs
    a moment later, outside the request that asks for it."""
    import shutil
    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def later():
        if source:
            for root, dirs, files in os.walk(source):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                rel = os.path.relpath(root, source)
                os.makedirs(os.path.join(pkg_dir, rel), exist_ok=True)
                for f in files:
                    if f.endswith((".py", ".toml", ".json")):
                        shutil.copyfile(os.path.join(root, f), os.path.join(pkg_dir, rel, f))
        if is_on():
            bpy.app.driver_namespace[KEEP] = (_state["port"], _state["key"])
        bpy.ops.preferences.addon_disable(module=package)
        bpy.ops.preferences.addon_enable(module=package)
        return None
    bpy.app.timers.register(later, first_interval=0.3)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    keep = bpy.app.driver_namespace.pop(KEEP, None)
    if keep:
        try:
            start(*keep)
        except OSError as e:
            print("Dot's Bench: Live Link didn't come back after reloading:", e)


def unregister():
    keeping = bpy.app.driver_namespace.get(KEEP)
    stop()
    if keeping:
        # stop() removed the file; the new copy writes it again.
        bpy.app.driver_namespace[KEEP] = keeping
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
