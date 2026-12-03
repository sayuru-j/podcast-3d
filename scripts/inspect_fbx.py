"""Check an uploaded character FBX before it goes into a scene.

    blender -b --factory-startup --python scripts/inspect_fbx.py -- model.fbx report.json

Writes report.json: the bones the scene needs, how many meshes and armatures the file has, the character's height in
metres, and whether its textures were found next to the FBX."""
import bpy, json, sys

NEED = ["Hips", "Spine01", "Spine02", "neck", "Head"] + [
    f"{side}{bone}" for side in ("Left", "Right")
    for bone in ("Shoulder", "Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot", "ToeBase")]

argv = sys.argv[sys.argv.index("--") + 1:]
path, out = argv[0], argv[1]
report = {"ok": False, "error": ""}
try:
    before = set(bpy.data.objects)             # factory startup brings a cube, a camera and a light
    bpy.ops.import_scene.fbx(filepath=path)
    added = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in added if o.type == 'ARMATURE']
    meshes = [o for o in added if o.type == 'MESH']
    report["armatures"] = len(arms)
    report["meshes"] = len(meshes)
    bones = {b.name for b in arms[0].data.bones} if arms else set()
    report["bones"] = len(bones)
    report["missing_bones"] = [n for n in NEED if n not in bones]
    if meshes:
        zs = [(m.matrix_world @ v.co).z for m in meshes for v in m.data.vertices]
        report["height"] = round(max(zs) - min(zs), 3) if zs else 0.0
        report["vertices"] = sum(len(m.data.vertices) for m in meshes)
    images = [i for i in bpy.data.images if i.type == 'IMAGE' and i.name != "Render Result"]
    report["images"] = len(images)
    report["images_missing"] = sum(1 for i in images if not i.packed_file and (i.size[0] * i.size[1]) == 0)
    report["embedded_images"] = sum(1 for i in images if i.packed_file)
    report["has_action"] = bool(arms and arms[0].animation_data and arms[0].animation_data.action)
    report["ok"] = True
except Exception as ex:
    report["error"] = str(ex)
with open(out, "w", encoding="utf-8") as fh:
    json.dump(report, fh)
print("INSPECT", json.dumps(report))
