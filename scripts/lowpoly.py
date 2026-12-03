"""Low-poly faceted style pass (episode-1 look v3).

Runs after the set + characters are built (build_scene.py calls apply()), or standalone on a saved scene:
    blender -b scene/caplanthe.blend -P scripts/lowpoly.py -- [out.blend]
- removes Subdivision, decimates dense meshes to a target face count (shape-keyed face meshes are decimated
  in edit mode so their Half/Open/O/Smile/Blink/Brow keys survive), flat shading everywhere,
- adds a per-face random 'facet' attribute that varies the base colour by +-5%,
- flattens textures to their mean colour, matte roughness (0.6-0.8), no clearcoat.
"""
import bpy, sys, random
import numpy as np

SKIP = ("Cove", "Lens", "VUFace", "Notebook", "_Eye", "_Body", "_MouthCav", "_Lid")
KEEP_TEX = ("VU", "Notebook")          # materials that keep their image (meter scales, pages)
# target face counts (static meshes) or ratios (shape-keyed meshes, decimated in edit mode)
TARGET = {"_HairClumps": None, "_Torso": 900, "_Hand": 300, "ArmChair": 1400, "WoodenTable": 500,
          "_EarIn": 50, "_Ear": 90, "_Neck": 60, "_Shoe": 120, "Band": 140, "Shock": 120, "Elbow": 110, "Grille": 140}
RATIO = {"_Head": 0.11, "_Beard": 0.16, "_Scalp": 0.16, "_Brow": 0.35}
HAIR = {"Jotha": 1500, "Hez": 1100}

def _target(o, F):
    for k, v in TARGET.items():
        if k in o.name:
            if k == "_HairClumps": return HAIR.get(o.name.split("_")[0], 1200)
            return v
    return int(np.clip(F * 0.3, 60, 300)) if F > 200 else F

def flat(me):
    me.polygons.foreach_set("use_smooth", [False] * len(me.polygons))
    a = me.attributes.get("facet") or me.attributes.new("facet", 'FLOAT', 'FACE')
    rnd = random.Random(hash(me.name) & 0xffff)
    a.data.foreach_set("value", [rnd.random() for _ in range(len(me.polygons))])

def decimate_static(o, target):
    for m in list(o.modifiers):
        if m.type == 'SUBSURF': o.modifiers.remove(m)
        elif m.type == 'BEVEL': m.segments = 1; m.harden_normals = False
    F = len(o.data.polygons)
    if F > target * 1.15:
        d = o.modifiers.new("lp_dec", 'DECIMATE'); d.ratio = target / F
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)); me.name = o.data.name + "_lp"
        o.modifiers.clear(); o.data = me
    flat(o.data)

def decimate_keyed(o, ratio):
    for m in list(o.modifiers):
        if m.type == 'SUBSURF': o.modifiers.remove(m)
    vl = bpy.context.view_layer
    for x in vl.objects: x.select_set(False)
    vl.objects.active = o; o.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.decimate(ratio=ratio)
    bpy.ops.object.mode_set(mode='OBJECT'); o.select_set(False)
    flat(o.data)

def srgb2lin(c): return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

def mean_col(img):
    try:
        px = np.empty(len(img.pixels), np.float32); img.pixels.foreach_get(px); px = px.reshape(-1, img.channels)[:, :3]
        m = px[::7].mean(0)
        return tuple(srgb2lin(m) if img.colorspace_settings.name == 'sRGB' else m) + (1.0,)
    except Exception:
        return (0.3, 0.2, 0.15, 1.0)

TEX = {'TEX_IMAGE', 'TEX_NOISE', 'TEX_WAVE', 'TEX_VORONOI', 'TEX_MUSGRAVE', 'TEX_BRICK', 'TEX_CHECKER', 'TEX_MAGIC', 'TEX_GRADIENT'}

def flatten_material(m):
    if not m or not m.use_nodes or any(k in m.name for k in ("_Eye", "Lens", "_Meshy", "_MouthCav", "_LidSkin")): return
    N, L = m.node_tree.nodes, m.node_tree.links
    keep_img = any(k in m.name for k in KEEP_TEX)
    for n in list(N):
        if n.type in TEX and not (keep_img and n.type == 'TEX_IMAGE'):
            col = mean_col(n.image) if n.type == 'TEX_IMAGE' and n.image else (0.5, 0.5, 0.5, 1)
            for out in n.outputs:
                for lk in list(out.links):
                    to = lk.to_socket; L.remove(lk)
                    if out.type == 'RGBA':
                        c = N.new("ShaderNodeRGB"); c.outputs[0].default_value = col; L.new(c.outputs[0], to)
                    else:
                        v = N.new("ShaderNodeValue"); v.outputs[0].default_value = 1.0 if out.name == "Alpha" else 0.5; L.new(v.outputs[0], to)
        if n.type in ('BUMP', 'NORMAL_MAP', 'DISPLACEMENT'):
            for lk in list(n.outputs[0].links): L.remove(lk)
    for lk in list(L):
        if lk.to_node.type == 'OUTPUT_MATERIAL' and lk.to_socket.name == "Displacement": L.remove(lk)
    for b in [n for n in N if n.type == 'BSDF_PRINCIPLED']:
        r = b.inputs["Roughness"]
        if r.is_linked:
            for lk in list(r.links): L.remove(lk)
        if "Black" in m.name or "Glasses" in m.name or "Rubber" in m.name: r.default_value = 0.5
        else: r.default_value = float(np.clip(max(r.default_value, 0.65), 0.6, 0.8))
        b.inputs["Coat Weight"].default_value = 0.0
        b.inputs["Specular IOR Level"].default_value = min(b.inputs["Specular IOR Level"].default_value, 0.35)
        b.inputs["Subsurface Weight"].default_value = min(b.inputs["Subsurface Weight"].default_value, 0.05)
        bc = b.inputs["Base Color"]
        mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs["Factor"].default_value = 1.0
        if bc.is_linked:
            src = bc.links[0].from_socket; L.remove(bc.links[0]); L.new(src, mix.inputs["A"])
        else:
            mix.inputs["A"].default_value = bc.default_value
        at = N.new("ShaderNodeAttribute"); at.attribute_type = 'GEOMETRY'; at.attribute_name = "facet"
        mm = N.new("ShaderNodeMapRange"); mm.inputs["To Min"].default_value = 0.95; mm.inputs["To Max"].default_value = 1.05
        L.new(at.outputs["Fac"], mm.inputs["Value"]); L.new(mm.outputs["Result"], mix.inputs["B"]); L.new(mix.outputs["Result"], bc)

def eyes():
    """Cartoon eyes: white sclera, big round dark pupil (no visible iris ring)."""
    for m in bpy.data.materials:
        if not m.name.endswith("_Eye") or not m.use_nodes: continue
        for n in m.node_tree.nodes:
            if n.type == 'VALTORGB':
                cr = n.color_ramp
                while len(cr.elements) > 2: cr.elements.remove(cr.elements[-1])
                cr.interpolation = 'CONSTANT'
                cr.elements[0].position = 0.0; cr.elements[0].color = (0.006, 0.004, 0.003, 1)
                cr.elements[1].position = 0.58; cr.elements[1].color = (0.92, 0.91, 0.89, 1)
                e = cr.elements.new(0.5); e.color = (0.035, 0.018, 0.008, 1)

def lights(scene):
    e = scene.eevee
    e.use_gtao = True; e.gtao_distance = 0.6
    e.use_shadows = True
    try: e.shadow_ray_count = 2; e.shadow_step_count = 6
    except Exception: pass
    scene.view_settings.exposure = -0.25
    scene.view_settings.look = 'AgX - Base Contrast'
    for o in scene.objects:
        if o.type == 'LIGHT':
            if o.data.type == 'AREA': o.data.size = max(o.data.size, 2.5)
            elif o.data.type in ('SPOT', 'POINT'): o.data.shadow_soft_size = max(o.data.shadow_soft_size, 0.4)
    w = scene.world
    if w and w.use_nodes:
        for n in w.node_tree.nodes:
            if n.type == 'BACKGROUND': n.inputs["Strength"].default_value = max(n.inputs["Strength"].default_value, 0.45)

def apply(scene=None):
    scene = scene or bpy.context.scene
    if bpy.context.object and bpy.context.object.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    done = set()
    for o in list(scene.objects):
        if o.type == 'CURVE':
            o.data.bevel_resolution = min(o.data.bevel_resolution, 1); o.data.resolution_u = min(o.data.resolution_u, 4)
            for s in o.data.splines: s.use_smooth = False
            continue
        if o.type != 'MESH' or any(k in o.name for k in SKIP) or o.data.name in done: continue
        if o.data.users > 1: o.data = o.data.copy()
        F = len(o.data.polygons)
        if o.name.startswith("LP_"):        # already low-poly imported props: flat shade + facet attribute only
            flat(o.data); done.add(o.data.name); continue
        if o.data.shape_keys:
            r = next((v for k, v in RATIO.items() if k in o.name), None)
            if r and F > 300: decimate_keyed(o, r)
            else:
                for m in list(o.modifiers):
                    if m.type == 'SUBSURF': o.modifiers.remove(m)
                flat(o.data)
        else:
            decimate_static(o, _target(o, F))
        done.add(o.data.name)
    for m in bpy.data.materials: flatten_material(m)
    eyes(); lights(scene)
    scene["style"] = "lowpoly"

if __name__ == "__main__" and "--" in sys.argv:
    args = sys.argv[sys.argv.index("--") + 1:]
    apply()
    bpy.ops.wm.save_as_mainfile(filepath=bpy.path.abspath(args[0]) if args else bpy.data.filepath)
