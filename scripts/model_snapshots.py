"""Turnaround / close-up snapshots of the characters in the real studio lighting.
blender -b scene/caplanthe.blend -P scripts/model_snapshots.py -- OUT_DIR [prefix] [samples]"""
import bpy, sys, os, math
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]
out = argv[0]; pre = argv[1] if len(argv) > 1 else "m"; samples = int(argv[2]) if len(argv) > 2 else 16
os.makedirs(out, exist_ok=True)
s = bpy.context.scene; s.eevee.taa_render_samples = samples
s.render.resolution_x, s.render.resolution_y = 900, 900
cam = bpy.data.objects.new("SnapCam", bpy.data.cameras.new("SnapCam")); s.collection.objects.link(cam); s.camera = cam
cam.data.clip_start = 0.02; cam.data.dof.use_dof = False
def look(c, t): c.rotation_euler = (Vector(t) - c.location).to_track_quat('-Z', 'Y').to_euler()
def shot(name, loc, tgt, lens, res=(900, 900)):
    s.render.resolution_x, s.render.resolution_y = res
    cam.location = loc; look(cam, tgt); cam.data.lens = lens
    s.render.filepath = os.path.join(out, f"{pre}_{name}.png"); bpy.ops.render.render(write_still=True)
bpy.context.view_layer.update()
for tag in ("Jotha", "Hez"):
    root = bpy.data.objects[f"{tag}_Root"]; hp = bpy.data.objects[f"{tag}_HeadPiv"].matrix_world.translation.copy()
    fwd = (root.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized()
    side = fwd.cross(Vector((0, 0, 1))).normalized()
    toward_cam = side if side.y < 0 else -side
    shot(f"{tag}_front", hp + fwd * 0.95 + Vector((0, 0, 0.02)), hp + Vector((0, 0, -0.02)), 55)
    shot(f"{tag}_34", hp + (fwd + toward_cam * 0.9).normalized() * 0.95 + Vector((0, 0, 0.03)), hp + Vector((0, 0, -0.02)), 55)
    shot(f"{tag}_profile", hp + toward_cam * 0.95, hp + Vector((0, 0, -0.02)), 55)
    shot(f"{tag}_back34", hp + (-fwd + toward_cam).normalized() * 0.95 + Vector((0, 0, 0.05)), hp, 55)
    shot(f"{tag}_seated", hp + (fwd * 0.8 + toward_cam).normalized() * 2.2 + Vector((0, 0, -0.05)), hp + Vector((0, 0, -0.3)), 45, (1280, 720))
    w = bpy.data.objects[f"{tag}_WristL"].matrix_world.translation.copy()
    shot(f"{tag}_hands", w + Vector((0, 0, 0.45)) + (fwd * 0.3 + toward_cam * 0.5), w + fwd * 0.05 + (bpy.data.objects[f"{tag}_WristR"].matrix_world.translation - w) * 0.5, 45, (1280, 720))
    for ex, vals in (("x_open", {"mouth_open": 1}), ("x_O", {"mouth_o": 1, "mouth_half": 0.5}), ("x_smile", {"smile": 1, "mouth_half": 0.5, "brow_up": 0.5}), ("x_blink", {"blink": 1})):
        for p in ("mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"): root[p] = 0.0
        for k, v in vals.items(): root[k] = v
        root.location = root.location; bpy.context.view_layer.update()
        shot(f"{tag}_{ex}", hp + (fwd + toward_cam * 0.6).normalized() * 0.8 + Vector((0, 0, 0.02)), hp + Vector((0, 0, -0.03)), 55, (600, 600))
    for p in ("mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"): root[p] = 0.0
shot("both_wide", Vector((0, -5.6, 1.4)), Vector((0, 0.1, 1.08)), 40, (1280, 720))
