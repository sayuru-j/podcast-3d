"""Render the prop set without characters: blender -b scene/caplanthe.blend -P scripts/props_snapshots.py -- OUT_DIR [samples]"""
import bpy, sys, os
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]; out = argv[0]; samples = int(argv[1]) if len(argv) > 1 else 16
s = bpy.context.scene; s.eevee.taa_render_samples = samples; s.render.resolution_x, s.render.resolution_y = 1920, 1080
for c in bpy.data.collections:
    if c.name in ("Jotha", "Hez"): c.hide_render = True
cam = bpy.data.objects.new("PropCam", bpy.data.cameras.new("PropCam")); s.collection.objects.link(cam); s.camera = cam; cam.data.dof.use_dof = False
def shot(name, loc, tgt, lens):
    cam.location = loc; cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); cam.data.lens = lens
    s.render.filepath = os.path.join(out, name); bpy.ops.render.render(write_still=True)
shot("props_wide.png", (0, -5.6, 1.4), (0, 0.1, 0.8), 40)
shot("props_table_closeup.png", (0.15, -1.55, 1.45), (0, 0.02, 0.78), 38)
