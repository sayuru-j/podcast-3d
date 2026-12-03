"""Set the studio light energies and exposure on the current blend. Does not move meshes.

    blender -b scene/caplanthe.blend -P scripts/apply_look_knobs.py -- --key 420 --graze 2400 --sides 700 --amber 700 --exposure 0
"""
import bpy, sys

def arg(flag, default, cast=float):
    if flag not in sys.argv:
        return default
    return cast(sys.argv[sys.argv.index(flag) + 1])

ENERGY = {
    "KeySoft": arg("--key", 420.0),
    "WallGraze": arg("--graze", 2400.0),
    "WallSideL": arg("--sides", 700.0),
    "WallSideR": arg("--sides", 700.0),
    "UnderDesk": arg("--amber", 700.0),
}
scene = bpy.context.scene
scene.view_settings.exposure = arg("--exposure", 0.0)
missing = []
for name, energy in ENERGY.items():
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "LIGHT":
        missing.append(name)
        continue
    obj.data.energy = energy
    print(f"LOOK {name} {energy:.0f}")
print(f"LOOK exposure {scene.view_settings.exposure:.2f}")
if missing:
    print("LOOK missing " + " ".join(missing))
bpy.ops.wm.save_mainfile()
print("LOOK saved")
