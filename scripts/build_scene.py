"""Build the whole CapLanthe scene and save scene/caplanthe.blend.
Usage: blender -b --factory-startup --python scripts/build_scene.py [-- --still out.png --cam CamWide]"""
import bpy, sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib, lib, build_set, build_studio
from lib import *

def render_settings(s, samples=24):
    s.render.engine = 'BLENDER_EEVEE_NEXT'
    e = s.eevee
    e.taa_render_samples = samples
    e.use_shadows = True; e.shadow_ray_count = 1; e.shadow_step_count = 6
    e.use_raytracing = False
    e.use_gtao = True; e.gtao_distance = 0.4
    e.shadow_resolution_scale = 0.5
    e.use_bokeh_jittered = False
    e.bokeh_max_size = 40
    s.render.resolution_x, s.render.resolution_y = 1920, 1080
    s.render.fps = 24
    s.view_settings.view_transform = 'AgX'; s.view_settings.look = 'AgX - Medium High Contrast'
    s.view_settings.exposure = -0.5
    s.render.film_transparent = False
    # compositor: soft glow on bright lamps / fire + gentle vignette
    s.use_nodes = True; nt = s.node_tree; N = nt.nodes; L = nt.links
    for n in list(N):
        if n.type not in ('R_LAYERS', 'COMPOSITE'): N.remove(n)
    rl = N["Render Layers"]; comp = N["Composite"]
    em = N.new("CompositorNodeEllipseMask"); em.width = 1.15; em.height = 1.25
    bl = N.new("CompositorNodeBlur"); bl.filter_type = 'FAST_GAUSS'; bl.use_relative = True; bl.factor_x = bl.factor_y = 25
    L.new(em.outputs["Mask"], bl.inputs["Image"])
    mr = N.new("CompositorNodeMapRange"); mr.inputs["To Min"].default_value = 0.8
    L.new(bl.outputs["Image"], mr.inputs["Value"])
    mul = N.new("CompositorNodeMixRGB"); mul.blend_type = 'MULTIPLY'; mul.inputs["Fac"].default_value = 1
    L.new(rl.outputs["Image"], mul.inputs[1]); L.new(mr.outputs["Value"], mul.inputs[2])
    L.new(mul.outputs["Image"], comp.inputs["Image"])

def cameras():
    set_coll(coll("Cameras"))
    def cam(name, loc, target, lens, fstop=None):
        c = bpy.data.objects.new(name, bpy.data.cameras.new(name)); link(c); c.location = loc; look_at(c, target)
        c.data.lens = lens; c.data.sensor_width = 36; c.data.clip_start = 0.05; c.data.clip_end = 60
        if fstop:
            c.data.dof.use_dof = True; c.data.dof.aperture_fstop = fstop
            c.data.dof.focus_distance = (Vector(target) - Vector(loc)).length
        c["target"] = list(target)
        return c
    C = {}
    C["CamWide"] = cam("CamWide", (0, -5.6, 1.4), (0, 0.1, 1.08), 40, 8.0)
    C["CamTwo"] = cam("CamTwo", (0, -3.75, 1.12), (0, 0.1, 0.68), 38, 5.6)   # lower + a touch wider so the feet stay in frame (was (0,-3.6,1.3)->(0,0.1,1.08), 42 mm)
    C["CamTable"] = cam("CamTable", (0.45, -1.05, 1.02), (0, 0.05, 0.8), 40, 2.0)
    bpy.context.view_layer.update()
    H = {t: bpy.data.objects[f"{t}_HeadPiv"].matrix_world.translation.copy() for t in ("Jotha", "Hez")}
    F = {t: (bpy.data.objects[f"{t}_Root"].matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized() for t in H}
    for t, o in (("Jotha", "Hez"), ("Hez", "Jotha")):
        h, f = H[t], F[t]
        d34 = (f + Vector((0, -1.25, 0))).normalized()          # 3/4 front view from the camera side
        C[f"CamCU_{t}"] = cam(f"CamCU_{t}", h + d34 * 3.2 + Vector((0, 0, 0.08)), h + Vector((0, 0, 0.0)), 70, 2.8)
        C[f"CamMCU_{t}"] = cam(f"CamMCU_{t}", h + d34 * 3.4 + Vector((0, 0, 0.0)), h + Vector((0, 0, -0.25)), 45, 4.0)
        # over the listener's shoulder (behind and a bit to the camera side of the other host)
        ho = H[o]; back = -F[o]
        C[f"CamOTS_{t}"] = cam(f"CamOTS_{t}", ho + back * 0.55 + Vector((0, -0.42, 0.08)), h + Vector((0, 0, -0.08)), 45, 2.8)
    return C

def main(argv):
    s = bpy.context.scene
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    import build_studio
    M, TY, TZ = build_studio.build()
    s.render.fps = 24; s.render.fps_base = 1.0   # before the Meshy FBX import, so the sit-idle is retimed to 24 fps (not the FBX's 60)
    import build_characters
    if os.environ.get("CAPLANTHE_CHARS", "meshy") == "meshy":      # Jotha's Meshy AI models (procedural rig = fallback)
        import build_meshy; build_meshy.build(TY, TZ, build_studio.LAYOUT, build_studio.TABLE_H, M)
    else:
        build_characters.build(M, TY, TZ)
    C = cameras()
    render_settings(s)
    if build_characters.LOW:
        import lowpoly; lowpoly.apply(s)
    s.camera = C["CamWide"]
    # textures stay external, relative to the .blend (assets/...), so the project folder can be moved/zipped;
    # CAPLANTHE_PACK=1 packs everything into one self-contained (large) .blend instead
    try:
        for im in bpy.data.images:
            if im.packed_file and im.filepath and os.path.exists(bpy.path.abspath(im.filepath)) and os.environ.get("CAPLANTHE_PACK") != "1": im.unpack(method='REMOVE') if False else None
        if os.environ.get("CAPLANTHE_PACK") == "1": bpy.ops.file.pack_all()
        else: bpy.ops.file.make_paths_relative()
    except Exception as e: print("pack/relative failed:", e)
    os.makedirs(os.path.join(ROOT, "scene"), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene", "caplanthe.blend"))
    try:
        import scene_stale; scene_stale.write_stamp()     # lets run_episode skip the rebuild until an input changes
    except Exception as e: print("stamp failed:", e)
    if "--still" in argv:
        out = argv[argv.index("--still") + 1]
        if "--cam" in argv: s.camera = bpy.data.objects[argv[argv.index("--cam") + 1]]
        if "--samples" in argv: s.eevee.taa_render_samples = int(argv[argv.index("--samples") + 1])
        if "--frame" in argv: s.frame_set(int(argv[argv.index("--frame") + 1]))
        if "--half" in argv: s.render.resolution_percentage = 50
        s.render.filepath = out; bpy.ops.render.render(write_still=True)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
main(argv)
