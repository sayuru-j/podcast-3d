"""Build a scene where Jotha and/or Hez wear a different FBX skin. The actions stay the same.

    blender -b --factory-startup --python scripts/build_cast_scene.py -- --cast cast.json --out path/to/scene.blend

cast.json maps a host to the absolute path of that host's FBX, or null to keep the standard character:
    {"Jotha": "C:/.../seated/Jotha/model.fbx", "Hez": null}

This runs the same build_scene.py / build_meshy.py as scene/caplanthe.blend, in this process, with two changes made
while it runs (the scripts themselves are not edited, so scene/caplanthe.blend and its stale check stay as they are):
  1. the chosen host imports the new FBX instead of the standard one;
  2. that host takes the standard character's sit-idle action, so the new skin moves exactly like the old one.
The result is saved to --out and never to scene/caplanthe.blend. The new FBX must use the same Mixamo-style bone names
as the standard rigs (scripts/inspect_fbx.py checks this)."""
import bpy, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
cast = json.load(open(argv[argv.index("--cast") + 1], encoding="utf-8"))
OUT_BLEND = os.path.abspath(argv[argv.index("--out") + 1])

import build_meshy

STANDARD = {tag: dict(cfg) for tag, cfg in build_meshy.CFG.items()}
for tag, path in cast.items():
    if not path:
        continue
    if tag not in STANDARD:
        raise SystemExit(f"unknown host {tag!r}")
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise SystemExit(f"missing FBX for {tag}: {path}")
    if "seated" not in path:                       # build_meshy treats a path containing 'seated' as the sit-idle rig
        raise SystemExit(f"the FBX for {tag} must live in a folder named 'seated': {path}")
    build_meshy.CFG[tag] = dict(file=path, base_fix=None, phase=STANDARD[tag]["phase"])
    print(f"CAST {tag} <- {path}", flush=True)

_import_char = build_meshy.import_char


def _borrow_standard_action(tag, arm):
    """Give the new rig the standard character's sit-idle action (same bone names, so it plays as is)."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=os.path.join(build_meshy.MESHY, STANDARD[tag]["file"]))
    extra = [o for o in bpy.data.objects if o not in before]
    donor = next(o for o in extra if o.type == 'ARMATURE')
    action = donor.animation_data.action if donor.animation_data else None
    if action is None:
        raise SystemExit(f"the standard {tag} rig has no sit-idle action to borrow")
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = action
    for o in extra:
        bpy.data.objects.remove(o, do_unlink=True)
    print(f"CAST {tag} uses the standard sit-idle action '{action.name}'", flush=True)


def import_char(tag, cfg):
    arm, body = _import_char(tag, cfg)
    if cfg["file"] != STANDARD[tag]["file"]:
        _borrow_standard_action(tag, arm)
    return arm, body


build_meshy.import_char = import_char

# Run build_scene.py as is, except that it saves to --out and leaves the master build stamp alone.
path = os.path.join(HERE, "build_scene.py")
src = open(path, encoding="utf-8").read()
SAVE = 'bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene", "caplanthe.blend"))'
STAMP = "import scene_stale; scene_stale.write_stamp()"
if SAVE not in src or STAMP not in src:
    raise SystemExit("build_scene.py changed: update scripts/build_cast_scene.py to match")
CUSTOM_TAGS = [t for t, p in cast.items() if p]
# apply_ref_look.py reads this marker so a custom skin keeps its own texture.
MARK = f'bpy.context.scene["cast_custom"] = {CUSTOM_TAGS!r}; '
src = src.replace(SAVE, MARK + "bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)").replace(STAMP, "pass")
os.makedirs(os.path.dirname(OUT_BLEND), exist_ok=True)
exec(compile(src, path, "exec"), {"__name__": "__main__", "__file__": path, "OUT_BLEND": OUT_BLEND})
print("CAST saved", OUT_BLEND, flush=True)
