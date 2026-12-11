"""Send Python to a Blender session that has Dot's Bench's Live Link on.

    python tools/live_link_client.py -c "bpy.app.version_string"
    python tools/live_link_client.py some_script.py

Prints what the code printed and the value of a single expression; exits 1
if the code raised.
"""

import json
import os
import socket
import sys
import tempfile

INFO_FILE = os.path.join(tempfile.gettempdir(), "dots_bench_live_link.json")


def send(code, timeout=600):
    with open(INFO_FILE, encoding="utf-8") as f:
        info = json.load(f)
    with socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout + 5) as s:
        msg = {"key": info["key"], "code": code, "timeout": timeout}
        s.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode("utf-8"))


def main(argv):
    if len(argv) >= 2 and argv[0] == "-c":
        code = argv[1]
    elif len(argv) == 1:
        with open(argv[0], encoding="utf-8") as f:
            code = f.read()
    else:
        print(__doc__)
        return 2
    try:
        reply = send(code)
    except FileNotFoundError:
        print("Live Link is off: turn it on in Blender (Dot's Bench > Help Videos)")
        return 2
    except OSError as e:
        print("Couldn't reach Blender:", e)
        return 2
    if reply.get("output"):
        sys.stdout.write(reply["output"])
    if reply.get("result"):
        print(reply["result"])
    if not reply.get("ok"):
        sys.stdout.write(reply.get("error", "failed") + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
