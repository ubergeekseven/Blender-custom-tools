"""Build an installable zip of the add-on into dist/.

    python tools/build_zip.py

Install it in Blender 4.2+ with Edit > Preferences > Get Extensions >
(menu) Install from Disk, or in older versions with Preferences > Add-ons >
Install.
"""

import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = "dots_bench"


def main():
    src = os.path.join(ROOT, PKG)
    with open(os.path.join(src, "blender_manifest.toml"), encoding="utf-8") as f:
        version = re.search(r'^version = "([^"]+)"', f.read(), re.M).group(1)
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    out = os.path.join(ROOT, "dist", "%s-%s.zip" % (PKG, version))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder, dirs, files in os.walk(src):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if name.endswith((".py", ".toml")):
                    path = os.path.join(folder, name)
                    rel = os.path.relpath(path, src).replace(os.sep, "/")
                    zf.write(path, "%s/%s" % (PKG, rel))
    print(out)


if __name__ == "__main__":
    main()
