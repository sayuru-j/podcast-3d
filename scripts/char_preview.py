"""Quick character-only preview (portraits) for iterating on the character look.
blender -b -P scripts/char_preview.py -- out_prefix"""
import bpy, sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import build_set, build_characters
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["/tmp/cp"]
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
M = build_set.materials()
import build_studio
TY, TZ = build_studio.table_and_props(M); build_studio.chairs(M)
RJ, RH = build_characters.build(M, TY, TZ)
set_coll(None)
s = bpy.context.scene; s.render.engine = 'BLENDER_EEVEE_NEXT'; s.eevee.taa_render_samples = 8
s.view_settings.view_transform = 'AgX'; s.view_settings.look = 'AgX - Punchy'
w = bpy.data.worlds.new("W"); s.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.05, 0.04, 0.035, 1)
k = light("Key", 'AREA', 300, kelvin(3200), (0, -3, 2.5), size=2); look_at(k, (0, 0, 1.2))
r = light("Rim", 'AREA', 200, kelvin(2600), (0, 2.5, 2.5), size=1); look_at(r, (0, 0, 1.2))
s.render.resolution_x, s.render.resolution_y = 800, 800
bpy.context.view_layer.update()
for tag, R, sgn in (("Jotha", RJ, 1), ("Hez", RH, -1)):
    hp = R["head"].matrix_world.translation
    fwd = (R["root"].matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
    side = fwd.cross(Vector((0, 0, 1))).normalized()
    for view, off in (("front", fwd * 0.9), ("three", (fwd - side * 0.9).normalized() * 0.9), ("side", -side * 0.9)):
        c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); link(c); c.location = hp + off + Vector((0, 0, 0.02)); look_at(c, hp + Vector((0, 0, -0.02)))
        c.data.lens = 60; c.data.clip_start = 0.02; s.camera = c
        s.render.filepath = f"{argv[0]}_{tag}_{view}.png"; bpy.ops.render.render(write_still=True)
    c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); link(c); c.location = hp + (fwd - side * 0.8).normalized() * 2.0 + Vector((0, 0, -0.1)); look_at(c, hp + Vector((0, 0, -0.32)))
    c.data.lens = 40; s.camera = c; s.render.filepath = f"{argv[0]}_{tag}_body.png"; bpy.ops.render.render(write_still=True)

# expressions sheet (shape keys via root props) + hand close-up
for tag, R in (("Jotha", RJ), ("Hez", RH)):
    hp = R["head"].matrix_world.translation; fwd = (R["root"].matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized()
    side = fwd.cross(Vector((0, 0, 1))).normalized()
    c = bpy.data.objects.new("c", bpy.data.cameras.new("c")); link(c); c.location = hp + (fwd - side * 0.5).normalized() * 0.75 + Vector((0, 0, 0.0)); look_at(c, hp + Vector((0, 0, -0.03)))
    c.data.lens = 60; c.data.clip_start = 0.02; s.camera = c; s.render.resolution_x = s.render.resolution_y = 500
    for ex, vals in (("half", {"mouth_half": 1}), ("open", {"mouth_open": 1}), ("O", {"mouth_o": 1}), ("smile", {"smile": 1, "mouth_half": 0.4}), ("blink", {"blink": 1, "brow_up": 1})):
        for p in ("mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"): R["root"][p] = 0.0
        for k, v in vals.items(): R["root"][k] = v
        R["root"].location = R["root"].location
        bpy.context.view_layer.update()
        s.frame_set(1); s.render.filepath = f"{argv[0]}_{tag}_x_{ex}.png"; bpy.ops.render.render(write_still=True)
    for p in ("mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"): R["root"][p] = 0.0
    w = bpy.data.objects[f"{tag}_WristL"].matrix_world.translation
    c.location = w + Vector((0, 0, 0.3)) + (fwd - side) * 0.15; look_at(c, w + fwd * 0.06); c.data.lens = 50
    s.render.filepath = f"{argv[0]}_{tag}_hand.png"; bpy.ops.render.render(write_still=True)
