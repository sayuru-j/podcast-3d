#!/usr/bin/env python3
"""Is scene/caplanthe.blend stale?  Used by run_episode.sh / run_episode.py (auto-rebuild) and build_scene.py (stamp).

  python3 scripts/scene_stale.py        -> prints the reason and exits 0 if the scene must be rebuilt, else exits 1

Stale when: the blend is missing; OR any build input is newer than the blend; OR the build stamp
(scene/caplanthe.blend.stamp, written by build_scene.py after saving) is missing or doesn't match the current inputs.
The stamp catches a fresh clone / pull where the committed blend is old but every file got the same checkout mtime.
Inputs = the build scripts below (content hash), the Meshy FBX/texture and prop GLB files (name + size), and the
CAPLANTHE_* env knobs that change the build.  Neither the blend nor the stamp should be committed."""
import hashlib, os, sys, glob

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BLEND = os.path.join(ROOT, "scene", "caplanthe.blend")
STAMP = BLEND + ".stamp"
SCRIPTS = ["build_scene.py", "build_studio.py", "build_meshy.py", "build_props_lowpoly.py", "build_characters.py",
           "build_set.py", "lowpoly.py", "meshy_face.py", "gaze.py", "lib.py", "scene_stale.py"]
ENV = ["CAPLANTHE_CHARS", "CAPLANTHE_CHAIR", "CAPLANTHE_CHAIR_ROT", "CAPLANTHE_CHAIR_X", "CAPLANTHE_IDLE_SPEED",
       "CAPLANTHE_PROPS", "CAPLANTHE_STYLE", "CAPLANTHE_ENGINE", "CAPLANTHE_PACK"]
ASSET_GLOBS = ["assets/meshy/*.fbx", "assets/meshy/seated/*/*.fbx", "assets/meshy/seated/*/*.png", "assets/props/*/*.glb"]

def inputs():
    files = [os.path.join(ROOT, "scripts", s) for s in SCRIPTS]
    for g in ASSET_GLOBS: files += sorted(glob.glob(os.path.join(ROOT, g)))
    return [f for f in files if os.path.exists(f)]

def digest():
    h = hashlib.sha256()
    for f in inputs():
        rel = os.path.relpath(f, ROOT).replace("\\", "/"); h.update(rel.encode())
        if f.endswith(".py"):
            with open(f, "rb") as fh: h.update(fh.read().replace(b"\r\n", b"\n"))
        else:
            h.update(str(os.path.getsize(f)).encode())
    for k in ENV: h.update(f"{k}={os.environ.get(k, '')}".encode())
    return h.hexdigest()

def stale_reason():
    if not os.path.exists(BLEND): return "scene/caplanthe.blend missing"
    bt = os.path.getmtime(BLEND)
    newer = [os.path.relpath(f, ROOT) for f in inputs() if os.path.getmtime(f) > bt + 1]
    if newer: return "newer than the blend: " + ", ".join(newer[:6]) + (" ..." if len(newer) > 6 else "")
    if not os.path.exists(STAMP): return "no build stamp (blend came from git or an older build)"
    with open(STAMP) as fh:
        if fh.read().strip() != digest(): return "build inputs / CAPLANTHE_* settings changed since the last build"
    return None

def write_stamp():
    with open(STAMP, "w") as fh: fh.write(digest() + "\n")

if __name__ == "__main__":
    r = stale_reason()
    if r: print("rebuild scene:", r); sys.exit(0)
    sys.exit(1)
