"""blender -b scene/caplanthe.blend -P scripts/meshy_snapshots.py -- OUT_DIR PREFIX SAMPLES [set]
set = base (wide, two-shot, seated 3/4, close-ups closed) | face (close-ups closed/open/O/smile/blink)
    | feet (side ortho + tight foot close-ups of both hosts, floor line at z=0)
    | look (base set with the hosts facing camera/forward, plus *_lookat variants turned to each other's faces)"""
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
def setlook(v):
    """Pose both hosts with the same chest/neck/head look-at render_chunk.py keys (gaze.py), v = 0 camera .. 1 co-host."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import gaze
    for t, o in (("Jotha", "Hez"), ("Hez", "Jotha")):
        rig = bpy.data.objects.get(f"{t}_Rig")
        if rig is None: return
        ad = rig.animation_data or rig.animation_data_create()
        ad.action = None; s.frame_set(1); bpy.context.view_layer.update()
        qd = gaze.look_quats(rig, bpy.data.objects[f"{t}_Root"], H[o], [v])
        ad.action = bpy.data.actions.new(f"{t}_snaplook")
        for b, q in qd.items():
            pb = rig.pose.bones[b]; pb.rotation_quaternion = tuple(q[0]); pb.keyframe_insert("rotation_quaternion", frame=1)
    s.frame_set(1); bpy.context.view_layer.update()
def closeup(tag, name):
    h = H[tag]; d = (F[tag] + Vector((0, -1.0, 0))).normalized()
    custom(name, h + d * 1.0 + Vector((0, 0, 0.02)), h + Vector((0, 0, -0.03)), 60, (1080, 1080))
def seated34(t, name):   # lower + slightly wider than before ((+-3.0,-2.9,1.5) -> z 0.85, 45 mm) so the feet are in frame
    sx = -1 if t == "Jotha" else 1
    custom(name, (sx * 2.7, -2.65, 1.25), (H[t].x - sx * 0.15, 0.05, 0.58), 38)
def ortho(name, loc, tgt, scale, res=(1600, 700)):
    cam.data.type = 'ORTHO'; cam.data.ortho_scale = scale; custom(name, loc, tgt, 50, res); cam.data.type = 'PERSP'
if which == "feet":
    # side ortho views (floor plane = thin red slab whose top face is z=0) + tight foot close-ups
    import bmesh
    me_ = bpy.data.meshes.new("FloorLine"); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(6.0, 6.0, 0.002), verts=bm.verts); bm.to_mesh(me_); bm.free()
    sl = bpy.data.objects.new("FloorLine", me_); s.collection.objects.link(sl); sl.location = (0, 0, -0.001)
    fm = bpy.data.materials.new("FloorLineM"); fm.use_nodes = True; bs = fm.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (1, 0, 0, 1); bs.inputs["Emission Color"].default_value = (1, 0, 0, 1); bs.inputs["Emission Strength"].default_value = 1.0
    sl.data.materials.append(fm); sl.hide_render = False
    for t, sx in (("Jotha", -1), ("Hez", 1)):
        c = H[t]
        ortho(f"{t}_feet_side_ortho", (c.x, -5.0, 0.22), (c.x, 0, 0.22), 1.3, (1600, 700))      # looking along +Y: shows x/z
    ortho("feet_side_ortho_x", (5.0, 0.0, 0.22), (0.0, 0, 0.22), 3.2, (1600, 700))   # looking along -X: both hosts, y/z
    sl.hide_render = True
    for t, sx in (("Jotha", -1), ("Hez", 1)):
        c = H[t]
        custom(f"{t}_feet_closeup", (c.x + sx * 0.2, -1.7, 0.45), (c.x - sx * 0.05, -0.15, 0.08), 50, (1600, 900))
        custom(f"{t}_feet_closeup_side", (c.x + 1.6, -0.9, 0.3), (c.x, -0.15, 0.08), 50, (1600, 900))
elif which in ("base", "look"):
    if which == "look": setlook(0.0)
    render("wide", bpy.data.objects["CamWide"])
    render("twoshot", bpy.data.objects["CamTwo"])
    for t in H: seated34(t, f"{t}_seated34")
    for t in H: closeup(t, f"{t}_closeup")
    if which == "look":
        setlook(1.0)
        render("wide_lookat", bpy.data.objects["CamWide"])
        render("twoshot_lookat", bpy.data.objects["CamTwo"])
        for t in H: seated34(t, f"{t}_seated34_lookat")
        for t in H: closeup(t, f"{t}_closeup_lookat")
        setlook(0.0)
else:
    for t in H:
        for nm, kw in (("closed", {}), ("open", dict(mouth_open=1.0)), ("half", dict(mouth_half=1.0)), ("O", dict(mouth_o=1.0, mouth_half=0.4)),
                       ("smile", dict(smile=1.0)), ("blink", dict(blink=1.0, brow_up=1.0))):
            setface(t, **kw); closeup(t, f"{t}_closeup_{nm}")
        setface(t)
