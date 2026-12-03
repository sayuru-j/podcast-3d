"""blender -b scene/caplanthe.blend -P scripts/meshy_snapshots.py -- OUT_DIR PREFIX SAMPLES [set]
set = base (wide, two-shot, seated 3/4, close-ups closed) | face (close-ups closed/open/O/smile/blink)"""
import bpy, sys, os
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]; out, pre, samples = argv[0], argv[1], int(argv[2]); which = argv[3] if len(argv) > 3 else "base"
s = bpy.context.scene; s.eevee.taa_render_samples = samples
cam = bpy.data.objects.new("SnapCam", bpy.data.cameras.new("SnapCam")); s.collection.objects.link(cam); cam.data.dof.use_dof = False
PROPS = ["mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"]
def render(name, camobj, res=(1920, 1080)):
    s.camera = camobj; s.render.resolution_x, s.render.resolution_y = res
    s.render.filepath = os.path.join(out, f"{pre}_{name}.png"); bpy.ops.render.render(write_still=True)
def custom(name, loc, tgt, lens, res=(1920, 1080)):
    cam.location = loc; cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); cam.data.lens = lens
    render(name, cam, res)
def setface(tag, **kw):
    r = bpy.data.objects[f"{tag}_Root"]
    for p in PROPS: r[p] = 0.0
    for k, v in kw.items(): r[k] = v
    r.location = r.location; bpy.context.view_layer.update()
H = {t: bpy.data.objects[f"{t}_HeadPiv"].matrix_world.translation.copy() for t in ("Jotha", "Hez")}
F = {t: (bpy.data.objects[f"{t}_Root"].matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized() for t in H}
def closeup(tag, name):
    h = H[tag]; d = (F[tag] + Vector((0, -1.0, 0))).normalized()
    custom(name, h + d * 1.0 + Vector((0, 0, 0.02)), h + Vector((0, 0, -0.03)), 60, (1080, 1080))
if which == "base":
    render("wide", bpy.data.objects["CamWide"])
    render("twoshot", bpy.data.objects["CamTwo"])
    custom("Jotha_seated34", (-3.0, -2.9, 1.5), (H["Jotha"].x + 0.1, 0.1, 0.85), 45)
    custom("Hez_seated34", (3.0, -2.9, 1.5), (H["Hez"].x - 0.1, 0.1, 0.85), 45)
    for t in H: closeup(t, f"{t}_closeup_closed")
else:
    for t in H:
        for nm, kw in (("closed", {}), ("open", dict(mouth_open=1.0)), ("half", dict(mouth_half=1.0)), ("O", dict(mouth_o=1.0, mouth_half=0.4)),
                       ("smile", dict(smile=1.0)), ("blink", dict(blink=1.0, brow_up=1.0))):
            setface(t, **kw); closeup(t, f"{t}_closeup_{nm}")
        setface(t)
