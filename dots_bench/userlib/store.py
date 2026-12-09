"""Your library: a folder of your own printers, materials, default settings
and stamps, kept as plain files.

Point every computer at the same synced folder (NextCloud, Dropbox, a USB
stick…) and they all get the same setup; hand the folder, or one file of it,
to someone else and they get it too. Layout, made when missing:

    <folder>/README.txt
    <folder>/printers.json
    <folder>/materials.json
    <folder>/defaults.json
    <folder>/stamps/<name>.json    settings of a saved stamp
    <folder>/stamps/<name>.blend   its brush shape, for a custom stamp

Nothing here writes on its own: files change only when a Save or Delete
button is pressed, so two synced computers rarely clash.

No bpy at import time: this module is imported by the settings modules.
"""

import json
import os
import re
import time
import zlib

VERSION = 1
STAMPS = "stamps"
FILES = {
    "printers": {"version": VERSION, "printers": []},
    "materials": {"version": VERSION, "mold": [], "cast": []},
    "defaults": {"version": VERSION},
}

README = """Dot's Bench library
===================

Blender's Dot's Bench add-on reads this folder. Point it here on every
computer (Edit > Preferences > Add-ons > Dot's Bench > Library Folder) and
they all share the same printers, materials, defaults and stamps.

printers.json   your printers; they appear in every printer list
materials.json  your mold and cast materials ("mold" and "cast" lists)
defaults.json   settings every new Blender file starts with
stamps/         saved stamps: <name>.json settings, <name>.blend brush shape

The add-on only writes here when you press a Save or Delete button. The
.json files are plain text: you can edit them, or give one to someone else.
"""

_override = None   # tests and scripts: set_root()
_cache = {}        # path -> (mtime, data)
problems = {}      # file name -> error text, shown in the panel


# ---------------------------------------------------------------------------
# Where
# ---------------------------------------------------------------------------

def set_root(path):
    """Use ``path`` instead of the preference (tests, scripts). None: back to
    the preference."""
    global _override
    _override = path
    _cache.clear()
    problems.clear()


def root(context=None):
    """The library folder, or None when none is set."""
    if _override is not None:
        return _override or None
    try:
        from ..core.panel import prefs
        import bpy
    except ImportError:
        return None
    p = prefs(context)
    path = getattr(p, "library_path", "") if p is not None else ""
    if not path:
        return None
    return os.path.normpath(bpy.path.abspath(path))


def ensure(path):
    """Make the folder, its subfolders and empty files where missing. Returns
    the names made; existing files are never touched."""
    made = []
    for sub in ("", STAMPS):
        d = os.path.join(path, sub)
        if not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
            made.append((sub or os.path.basename(path)) + "/")
    readme = os.path.join(path, "README.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as f:
            f.write(README)
        made.append("README.txt")
    for name, empty in FILES.items():
        fp = os.path.join(path, name + ".json")
        if not os.path.exists(fp):
            _write(fp, empty)
            made.append(name + ".json")
    return made


def ready(context=None):
    """The folder if it is set and exists, else None."""
    r = root(context)
    return r if r and os.path.isdir(r) else None


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def _write(fp, data):
    """Write JSON so a half-written file is never left behind."""
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, fp)
    _cache.pop(fp, None)


def _read(fp, empty):
    """JSON from ``fp``, cached until the file changes (a synced copy from
    another computer is picked up on the next redraw)."""
    try:
        mtime = os.path.getmtime(fp)
    except OSError:
        return empty
    hit = _cache.get(fp)
    if hit is not None and hit[0] == mtime:
        return hit[1]
    key = os.path.basename(fp)
    try:
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        problems.pop(key, None)
    except (OSError, ValueError) as e:
        problems[key] = str(e)
        data = empty
    _cache[fp] = (mtime, data)
    return data


def load(name, context=None):
    """Contents of ``<name>.json`` (printers, materials, defaults)."""
    r = root(context)
    empty = json.loads(json.dumps(FILES[name]))
    if not r:
        return empty
    return _read(os.path.join(r, name + ".json"), empty)


def save(name, data, context=None):
    r = root(context)
    if not r:
        raise RuntimeError("Set a library folder first")
    ensure(r)
    data = dict(data)
    data["version"] = VERSION
    _write(os.path.join(r, name + ".json"), data)


# ---------------------------------------------------------------------------
# Names and enum numbers
# ---------------------------------------------------------------------------

def safe_name(name):
    """A file name made from ``name``."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    return s or "unnamed"


def user_key(name):
    """Enum identifier for a library entry; the same on every computer."""
    return "USER_%08X" % (zlib.crc32(name.encode("utf-8")) & 0xFFFFFFFF)


def user_number(name):
    """Enum number for a library entry. Built-in entries use 0-999; a
    stable number keeps a saved choice when the list grows or is reordered."""
    return 1000 + (zlib.crc32(name.encode("utf-8")) & 0xFFFFFFFF) % 2000000000


def _entries(data, key):
    out = []
    for e in data.get(key, []):
        if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"].strip():
            out.append(e)
    return out


def _put(entries, entry):
    """Add ``entry``, replacing one with the same name."""
    rest = [e for e in entries if e.get("name") != entry["name"]]
    rest.append(entry)
    rest.sort(key=lambda e: e["name"].lower())
    return rest


# ---------------------------------------------------------------------------
# Printers
# ---------------------------------------------------------------------------

def printers(context=None):
    """Your printers: dicts with name, type ('FDM' or 'RESIN'), bed [x, y, z]
    in mm and note. Bad entries are skipped."""
    out = []
    for e in _entries(load("printers", context), "printers"):
        try:
            bed = [float(v) for v in e.get("bed", ())]
        except (TypeError, ValueError):
            continue
        if len(bed) != 3 or min(bed) <= 0:
            continue
        kind = str(e.get("type", "FDM")).upper()
        out.append({"name": e["name"], "type": kind if kind in ("FDM", "RESIN") else "FDM",
                    "bed": bed, "note": str(e.get("note", ""))})
    return out


def add_printer(name, kind, bed, note="", context=None):
    data = load("printers", context)
    entry = {"name": name, "type": kind, "bed": [round(float(v), 3) for v in bed],
             "note": note}
    data = dict(data, printers=_put(_entries(data, "printers"), entry))
    save("printers", data, context)


def remove_entry(file, list_key, name, context=None):
    data = load(file, context)
    data = dict(data)
    data[list_key] = [e for e in _entries(data, list_key) if e["name"] != name]
    save(file, data, context)


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

MATERIAL_FIELDS = ("density", "part_a", "part_b", "mix_by", "name_a", "name_b", "note")


def materials(kind, context=None):
    """Your 'mold' or 'cast' materials: dicts with name, density (g/ml),
    part_a, part_b, mix_by ('WEIGHT' or 'VOLUME'), name_a, name_b, note and,
    for cast, shrink (%)."""
    out = []
    for e in _entries(load("materials", context), kind):
        try:
            m = {"name": e["name"], "density": float(e.get("density", 1.0)),
                 "part_a": float(e.get("part_a", 1.0)), "part_b": float(e.get("part_b", 0.0)),
                 "mix_by": "VOLUME" if str(e.get("mix_by")).upper() == "VOLUME" else "WEIGHT",
                 "name_a": str(e.get("name_a", "Part A")),
                 "name_b": str(e.get("name_b", "Part B")),
                 "note": str(e.get("note", "")), "shrink": float(e.get("shrink", 0.0))}
        except (TypeError, ValueError):
            continue
        out.append(m)
    return out


def add_material(kind, entry, context=None):
    data = load("materials", context)
    data = dict(data)
    data[kind] = _put(_entries(data, kind), entry)
    save("materials", data, context)


# ---------------------------------------------------------------------------
# Stamps
# ---------------------------------------------------------------------------

def stamps_dir(context=None):
    r = root(context)
    return os.path.join(r, STAMPS) if r else None


def stamps(context=None):
    """Saved stamps, by name: dicts with name, settings, mesh (path of the
    .blend or None), object (name of the brush in it) and path (the .json)."""
    d = stamps_dir(context)
    if not d or not os.path.isdir(d):
        return []
    out = []
    for fn in sorted(os.listdir(d), key=str.lower):
        if not fn.lower().endswith(".json"):
            continue
        fp = os.path.join(d, fn)
        data = _read(fp, {})
        if not isinstance(data.get("settings"), dict):
            continue
        mesh = data.get("mesh")
        out.append({"name": str(data.get("name") or fn[:-5]), "settings": data["settings"],
                    "mesh": os.path.join(d, mesh) if mesh else None,
                    "object": data.get("object"), "path": fp,
                    "note": str(data.get("note", ""))})
    return out


def stamp_paths(name, context=None):
    """(json path, blend path) for a stamp called ``name``."""
    d = stamps_dir(context)
    stem = os.path.join(d, safe_name(name))
    return stem + ".json", stem + ".blend"


def write_stamp(name, settings, mesh_file=None, object_name=None, note="", context=None):
    r = root(context)
    if not r:
        raise RuntimeError("Set a library folder first")
    ensure(r)
    fp, _blend = stamp_paths(name, context)
    _write(fp, {"version": VERSION, "name": name, "saved": time.strftime("%Y-%m-%d %H:%M"),
                "note": note, "settings": settings,
                "mesh": os.path.basename(mesh_file) if mesh_file else None,
                "object": object_name})


def delete_stamp(name, context=None):
    """Remove a stamp's files. Returns the paths removed."""
    gone = []
    for e in stamps(context):
        if e["name"] != name:
            continue
        for fp in (e["path"], e["mesh"]):
            if fp and os.path.exists(fp):
                os.remove(fp)
                _cache.pop(fp, None)
                gone.append(fp)
    return gone
