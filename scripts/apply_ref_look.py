"""Apply the reference studio look to the current scene without moving meshes or cameras.

    blender -b scene/caplanthe.blend -P scripts/apply_ref_look.py -- --still renders/look-wide.png
"""
import bpy, sys, os, math
import numpy as np
from mathutils import Vector

def lin(u):
    return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4

def to_srgb(u):
    return np.where(u <= 0.0031308, u * 12.92, 1.055 * np.power(np.clip(u, 0, None), 1 / 2.4) - 0.055)

def hex_lin(h):
    h = h.lstrip("#")
    return tuple(lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))

def look_at(o, target):
    d = Vector(target) - Vector(o.location)
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

def principled(mat):
    if not mat or not mat.use_nodes:
        return None
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    return None

def set_input(node, name, value):
    sock = node.inputs.get(name)
    if sock is None:
        return
    for lk in list(sock.links):
        node.id_data.links.remove(lk)
    sock.default_value = value

def desaturate_color(rgb, sat_mul=0.65, val_mul=0.82):
    """sRGB-space saturation cut, returned as linear."""
    r, g, b = [max(0.0, min(1.0, c)) for c in rgb[:3]]
    R, G, B = [c / 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055 for c in (r, g, b)]
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(max(0, R), max(0, G), max(0, B))
    R, G, B = colorsys.hsv_to_rgb(h, s * sat_mul, v * val_mul)
    return (lin(R), lin(G), lin(B), 1.0)

def desaturate_materials(skip_names):
    for mat in bpy.data.materials:
        if any(k in mat.name for k in skip_names):
            continue
        b = principled(mat)
        if b is None:
            continue
        sock = b.inputs.get("Base Color")
        if sock is None or sock.is_linked:
            continue
        col = sock.default_value
        sock.default_value = desaturate_color(col)

def paint_solid(mat, color, rough, spec):
    b = principled(mat)
    if b is None:
        return
    set_input(b, "Base Color", (*color, 1.0))
    set_input(b, "Roughness", rough)
    if "Specular IOR Level" in b.inputs:
        set_input(b, "Specular IOR Level", spec)
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = 0.0

def recolor_image(img, who):
    """Shift clothing pixels. Skin and hair stay, only less saturated. Does not write the source file."""
    w, h = img.size
    flat = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(flat)
    px = flat.reshape(-1, 4)
    srgb = np.clip(to_srgb(px[:, :3]), 0, 1)
    r, g, b = srgb[:, 0], srgb[:, 1], srgb[:, 2]
    cmax = srgb.max(1)
    cmin = srgb.min(1)
    delta = np.maximum(cmax - cmin, 1e-8)
    v = cmax
    sat = np.where(cmax > 1e-5, (cmax - cmin) / np.maximum(cmax, 1e-5), 0)
    hue = np.zeros_like(v)
    mr = cmax == r
    hue[mr] = np.mod((g[mr] - b[mr]) / delta[mr], 6)
    mg = (cmax == g) & ~mr
    hue[mg] = (b[mg] - r[mg]) / delta[mg] + 2
    mb = (cmax == b) & ~mr & ~mg
    hue[mb] = (r[mb] - g[mb]) / delta[mb] + 4
    hue = np.mod(hue / 6.0, 1.0)
    skin = ((hue < 0.12) | (hue > 0.94)) & (sat > 0.18) & (v > 0.22) & (v < 0.95)
    hair = ((hue < 0.12) | (hue > 0.94)) & (sat > 0.22) & (v <= 0.40) & ~skin
    # smooth desat so the face stays continuous, then a soft lerp toward the clothing colours
    gray = srgb.mean(1, keepdims=True)
    out = gray + (srgb - gray) * 0.65
    out *= 0.92
    warm = (r > g) & (g > b * 0.8) & (v > 0.15) & (sat > 0.16)
    skin = skin | warm | hair
    slate = np.array([0x4A, 0x5C, 0x66]) / 255.0
    charcoal_pants = np.array([0x1C, 0x1E, 0x21]) / 255.0
    denim = np.array([0x2D, 0x3E, 0x50]) / 255.0
    sweater = np.array([0x1E, 0x1E, 0x20]) / 255.0

    def lerp(mask_w, target):
        wgt = np.clip(mask_w, 0, 1)[:, None]
        return out * (1 - wgt) + target * wgt

    if who == "custom":
        pass  # a swapped-in skin keeps its own colours; only the shared tone-down above applies
    elif who == "Jotha":
        shirt_w = np.clip((v - 0.48) / 0.22, 0, 1) * np.clip((0.32 - sat) / 0.18, 0, 1) * (~skin)
        pants_w = np.clip((0.28 - v) / 0.16, 0, 1) * np.clip((0.45 - sat) / 0.25, 0, 1) * (~skin)
        out = lerp(shirt_w, slate)
        out = lerp(pants_w, charcoal_pants)
    else:
        jeans_w = np.clip((hue - 0.48) / 0.08, 0, 1) * np.clip((0.72 - hue) / 0.08, 0, 1) * np.clip(sat / 0.12, 0, 1) * (~skin)
        dark_w = np.clip((0.32 - v) / 0.16, 0, 1) * np.clip((0.35 - sat) / 0.2, 0, 1) * (~skin) * (1 - np.clip(jeans_w, 0, 1))
        out = lerp(jeans_w, denim)
        out = lerp(dark_w, sweater)
    lin_rgb = np.where(out <= 0.04045, out / 12.92, ((out + 0.055) / 1.055) ** 2.4)
    px[:, :3] = lin_rgb.astype(np.float32)
    img.pixels.foreach_set(np.ascontiguousarray(px, dtype=np.float32).ravel())
    img.update()

BODY_TEX = {
    "Jotha": os.path.join("assets", "meshy", "seated", "jotha_sit",
                          "Meshy_AI_Stylized_Low_Poly_Man_Rigged_20261203_animated_mixamo_60fps_Chair_Sit_Idle_M.png"),
    "Hez": os.path.join("assets", "meshy", "seated", "hez_sit",
                        "Meshy_AI_Stylized_Low_Poly_Man_Black_Rigged_20261203_animated_mixamo_60fps_Chair_Sit_Idle_M.png"),
}

def clay_character(tag):
    mat = bpy.data.materials.get(f"{tag}_Meshy")
    if mat is None:
        print("no material", tag)
        return
    b = principled(mat)
    if b is None:
        return
    rough = 0.60 if tag == "Jotha" else 0.62
    set_input(b, "Roughness", rough)
    if "Specular IOR Level" in b.inputs:
        set_input(b, "Specular IOR Level", 0.45)
    sock = b.inputs.get("Base Color")
    if sock and sock.is_linked:
        src = sock.links[0].from_node
        if src.type == "TEX_IMAGE":
            custom = tag in list(bpy.context.scene.get("cast_custom", []))
            if custom and src.image:
                fresh = src.image.copy()  # the swapped skin's own texture
            else:
                root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
                fresh = bpy.data.images.load(os.path.join(root, BODY_TEX[tag]), check_existing=False)
            fresh.name = f"{tag}_baseColor_look"
            fresh.colorspace_settings.name = "sRGB"
            recolor_image(fresh, "custom" if custom else tag)
            src.image = fresh
    print("clay", tag, "rough", rough)

def color_management(scene):
    vs = scene.view_settings
    try:
        vs.view_transform = "AgX"
    except TypeError:
        vs.view_transform = "Filmic"
    try:
        names = [i.identifier for i in vs.bl_rna.properties["look"].enum_items]
        print("looks", names)
    except Exception as ex:
        print("looks", ex)
    # Blender's AgX config has Base Contrast, not a look named Medium Contrast
    for choice in ("AgX - Medium Contrast", "Medium Contrast", "AgX - Base Contrast"):
        try:
            vs.look = choice
            break
        except TypeError:
            continue
    vs.exposure = 0.0
    vs.gamma = 1.0
    print("view", vs.view_transform, vs.look)

def world_black(scene):
    w = scene.world or bpy.data.worlds.new("World")
    scene.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0, 0, 0, 1)
        bg.inputs["Strength"].default_value = 0.0

def materials():
    desaturate_materials(("CovePaper", "SlatWall", "SlatBack", "_Meshy", "Wooden", "Table"))
    floor = hex_lin("2B2B2B")
    wall = hex_lin("101A1D")
    wood = hex_lin("3A2618")
    for mat in bpy.data.materials:
        n = mat.name
        if n in ("CovePaper",):
            paint_solid(mat, floor, 0.75, 0.4)
        elif n in ("SlatWall", "SlatBack"):
            paint_solid(mat, wall, 0.65, 0.3)
        elif "Table" in n or n.startswith("Wooden"):
            paint_solid(mat, wood, 0.65, 0.35)
    # tinted table copies are named like the source plus _tint
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        if "Table" in obj.name or "Wooden" in obj.name:
            for mat in obj.data.materials:
                if mat:
                    paint_solid(mat, wood, 0.65, 0.35)
    clay_character("Jotha")
    clay_character("Hez")

def add_light(name, kind, energy, color, loc, size, spot=50, blend=0.9, shadow=True):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    ld.use_shadow = shadow
    if kind == "AREA":
        ld.size = size
        ld.shape = "DISK"
    else:
        ld.shadow_soft_size = size
    if kind == "SPOT":
        ld.spot_size = math.radians(spot)
        ld.spot_blend = blend
    o = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    return o

def lighting():
    for o in list(bpy.data.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o, do_unlink=True)
    teal = hex_lin("78B2B8")
    deep = hex_lin("4A8A94")
    warm_key = hex_lin("FFE8D6")
    amber = hex_lin("D9783B")
    # down the centre of the slats, fading toward the floor
    c = add_light("WallGraze", "SPOT", 2400, teal, (0.0, 2.2, 5.1), 0.9, spot=100, blend=1.0, shadow=False)
    look_at(c, (0.0, 4.55, 2.0))
    for tag, sx in (("L", -1), ("R", 1)):
        s = add_light(f"WallSide{tag}", "SPOT", 700, deep, (sx * 5.4, 3.2, 4.0), 0.8, spot=56, blend=0.9, shadow=False)
        look_at(s, (sx * 3.4, 4.55, 2.2))
    k = add_light("KeySoft", "AREA", 420, warm_key, (0.1, -3.0, 2.6), 3.0, shadow=True)
    look_at(k, (0.0, 0.05, 1.05))
    u = add_light("UnderDesk", "SPOT", 700, amber, (0.0, -2.1, 0.7), 1.0, spot=96, blend=0.75, shadow=False)
    look_at(u, (0.0, 0.05, 0.08))
    print("lights", [o.name for o in bpy.data.objects if o.type == "LIGHT"])

def engine(scene):
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    e = scene.eevee
    e.use_shadows = True
    e.use_raytracing = True
    try:
        e.shadow_ray_count = 4
        e.shadow_step_count = 10
        e.shadow_resolution_scale = 1.0
        e.ray_tracing_options.resolution_scale = "4"
        e.ray_tracing_options.trace_max_roughness = 0.5
    except Exception as ex:
        print("eevee tune", ex)
    e.use_gtao = True
    e.gtao_distance = 0.8
    print("engine", scene.render.engine, "raytracing", e.use_raytracing)

def glare(scene):
    scene.use_nodes = True
    nt = scene.node_tree
    if any(n.type == "GLARE" for n in nt.nodes):
        print("glare already connected")
        return
    rl = nt.nodes.get("Render Layers")
    if rl is None:
        print("no render layers node")
        return
    g = nt.nodes.new("CompositorNodeGlare")
    g.glare_type = "FOG_GLOW"
    g.quality = "HIGH"
    g.mix = -0.78
    g.threshold = 0.55
    try:
        g.size = 7
    except Exception:
        pass
    g.location = (rl.location.x + 220, rl.location.y)
    sock = rl.outputs["Image"]
    tos = [lk.to_socket for lk in list(sock.links)]
    for lk in list(sock.links):
        nt.links.remove(lk)
    nt.links.new(sock, g.inputs[0])
    out = g.outputs[0]
    if not tos:
        comp = next(n for n in nt.nodes if n.type == "COMPOSITE")
        nt.links.new(out, comp.inputs[0])
    else:
        for to in tos:
            nt.links.new(out, to)
    print("glare FOG_GLOW")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    scene = bpy.context.scene
    color_management(scene)
    world_black(scene)
    materials()
    lighting()
    engine(scene)
    glare(scene)
    blend = bpy.data.filepath
    bpy.ops.wm.save_mainfile(filepath=blend)
    print("saved", blend)
    if "--still" in argv:
        out = argv[argv.index("--still") + 1]
        cam = bpy.data.objects.get("CamWide") or scene.camera
        scene.camera = cam
        scene.eevee.taa_render_samples = 24
        scene.render.filepath = os.path.abspath(out)
        scene.render.image_settings.file_format = "PNG"
        bpy.ops.render.render(write_still=True)
        print("still", scene.render.filepath)

if __name__ == "__main__":
    main()
