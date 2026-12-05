"""Apply a studio background preset and optional custom FBX backdrop.

  blender -b scene/caplanthe.blend -P scripts/apply_background.py -- \
      --preset studio [--hide-studio 0] [--fbx path.fbx] \
      [--scale 1] [--uniform 1] [--sx 1 --sy 1 --sz 1] [--x 0 --y 0 --z 0]

Presets tint Cove / Slats / world. Dream presets hide the walls and drive a soft
world gradient instead. A custom FBX is imported under Empty 'CustomBG'
(replacing any previous custom backdrop). With --hide-studio 1 the cove and slat
walls are hidden so the FBX can stand in as the set.
"""
import bpy, os, sys

def arg(flag, default=None, cast=str):
    if flag not in sys.argv:
        return default
    i = sys.argv.index(flag)
    if i + 1 >= len(sys.argv):
        return default
    return cast(sys.argv[i + 1])

# Cove / slat / world colours for each built-in mood (linear-ish RGB).
# Dream presets set walls=False and use a soft vertical world gradient (bottom→top).
PRESETS = {
    "studio": {     # default warm dark podcast cove
        "cove": (0.090, 0.075, 0.065), "slat": (0.040, 0.050, 0.060), "back": (0.012, 0.016, 0.020),
        "world": (0.040, 0.035, 0.030), "world_str": 0.35,
    },
    "dark_void": {
        "cove": (0.018, 0.018, 0.022), "slat": (0.025, 0.028, 0.035), "back": (0.006, 0.006, 0.008),
        "world": (0.010, 0.012, 0.018), "world_str": 0.15,
    },
    "charcoal": {
        "cove": (0.045, 0.045, 0.048), "slat": (0.055, 0.055, 0.060), "back": (0.015, 0.015, 0.018),
        "world": (0.030, 0.030, 0.035), "world_str": 0.28,
    },
    "cool_night": {
        "cove": (0.035, 0.045, 0.070), "slat": (0.030, 0.050, 0.075), "back": (0.010, 0.015, 0.030),
        "world": (0.025, 0.040, 0.070), "world_str": 0.30,
    },
    "soft_light": {
        "cove": (0.55, 0.54, 0.52), "slat": (0.42, 0.44, 0.46), "back": (0.28, 0.30, 0.32),
        "world": (0.70, 0.72, 0.75), "world_str": 0.85,
    },
    "warm_day": {
        "cove": (0.62, 0.55, 0.45), "slat": (0.48, 0.40, 0.32), "back": (0.30, 0.24, 0.18),
        "world": (0.85, 0.78, 0.65), "world_str": 0.90,
    },
    "teal_stage": {
        "cove": (0.040, 0.070, 0.075), "slat": (0.030, 0.090, 0.095), "back": (0.010, 0.030, 0.035),
        "world": (0.030, 0.080, 0.090), "world_str": 0.35,
    },
    # Wall-free dreamy gradients (hide cove/slats; emissive backdrop + world Window.Y).
    # lo = bottom, hi = top — high contrast so the blend reads under Filmic.
    "dream_dusk": {
        "walls": False,
        "cove": (0.04, 0.03, 0.06), "slat": (0.03, 0.025, 0.05), "back": (0.015, 0.012, 0.025),
        "grad_lo": (0.02, 0.01, 0.05), "grad_hi": (0.55, 0.28, 0.85), "world_str": 0.55, "emit_str": 3.2,
    },
    "dream_ember": {
        "walls": False,
        "cove": (0.06, 0.03, 0.02), "slat": (0.04, 0.025, 0.02), "back": (0.02, 0.01, 0.01),
        "grad_lo": (0.04, 0.01, 0.015), "grad_hi": (0.95, 0.38, 0.10), "world_str": 0.55, "emit_str": 3.5,
    },
    "dream_aurora": {
        "walls": False,
        "cove": (0.02, 0.05, 0.06), "slat": (0.02, 0.04, 0.05), "back": (0.01, 0.02, 0.03),
        "grad_lo": (0.01, 0.04, 0.06), "grad_hi": (0.55, 0.12, 0.70), "world_str": 0.55, "emit_str": 3.2,
    },
    "dream_mist": {
        "walls": False,
        "cove": (0.55, 0.58, 0.62), "slat": (0.45, 0.48, 0.52), "back": (0.35, 0.38, 0.42),
        "grad_lo": (0.40, 0.55, 0.85), "grad_hi": (1.0, 0.92, 0.82), "world_str": 0.85, "emit_str": 4.0,
    },
    "dream_dawn": {
        "walls": False,
        "cove": (0.62, 0.52, 0.50), "slat": (0.50, 0.42, 0.40), "back": (0.38, 0.30, 0.28),
        "grad_lo": (0.75, 0.35, 0.42), "grad_hi": (1.0, 0.95, 0.78), "world_str": 0.90, "emit_str": 4.2,
    },
    "dream_haze": {
        "walls": False,
        "cove": (0.55, 0.55, 0.60), "slat": (0.45, 0.48, 0.52), "back": (0.35, 0.38, 0.42),
        "grad_lo": (0.45, 0.55, 0.90), "grad_hi": (0.92, 1.0, 0.88), "world_str": 0.85, "emit_str": 4.0,
    },
}

STUDIO_WALLS = ("Cove", "Slats", "SlatsBack")
CUSTOM_ROOT = "CustomBG"
DREAM_ROOT = "DreamBG"
DREAM_MAT = "DreamBG_Emit"
WORLD_NODE_PREFIX = "CaplantheBG_"


def _set_mat_color(mat_name, rgb):
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        print(f"BG missing mat {mat_name}")
        return
    col = (*rgb, 1.0)
    mat.diffuse_color = col
    if mat.use_nodes:
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Base Color"].default_value = col
    print(f"BG mat {mat_name} {rgb[0]:.3f},{rgb[1]:.3f},{rgb[2]:.3f}")


def _world_bg_node(nt):
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        bg.location = (200, 0)
    return bg


def _world_out_node(nt):
    out = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), None)
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputWorld")
        out.location = (420, 0)
    return out


def _clear_world_links(nt, bg):
    for link in list(nt.links):
        if link.to_node == bg:
            nt.links.remove(link)


def _purge_world_helpers(nt):
    for n in list(nt.nodes):
        if n.name.startswith(WORLD_NODE_PREFIX):
            nt.nodes.remove(n)


def _set_world_flat(rgb, strength):
    world = bpy.context.scene.world
    if world is None:
        print("BG missing world")
        return
    if not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    bg = _world_bg_node(nt)
    out = _world_out_node(nt)
    _clear_world_links(nt, bg)
    _purge_world_helpers(nt)
    bg.inputs["Color"].default_value = (*rgb, 1.0)
    bg.inputs["Strength"].default_value = float(strength)
    if not any(l.from_node == bg and l.to_node == out for l in nt.links):
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    print(f"BG world flat {rgb[0]:.3f},{rgb[1]:.3f},{rgb[2]:.3f} str={strength:.2f}")


def _wire_vertical_ramp(nt, fac_socket, lo, hi, prefix):
    """ColorRamp bottom→top from an existing 0..1 Fac socket."""
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = prefix + "Ramp"
    ramp.location = (-40, 40)
    while len(ramp.color_ramp.elements) > 2:
        ramp.color_ramp.elements.remove(ramp.color_ramp.elements[-1])
    ramp.color_ramp.interpolation = "EASE"
    # Even stops so the blend fills the frame behind the hosts, not just the bottom edge.
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (*lo, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (*hi, 1.0)
    low_mid = ramp.color_ramp.elements.new(0.35)
    low_mid.color = (
        lo[0] * 0.65 + hi[0] * 0.35,
        lo[1] * 0.65 + hi[1] * 0.35,
        lo[2] * 0.65 + hi[2] * 0.35,
        1.0,
    )
    high_mid = ramp.color_ramp.elements.new(0.70)
    high_mid.color = (
        lo[0] * 0.30 + hi[0] * 0.70,
        lo[1] * 0.30 + hi[1] * 0.70,
        lo[2] * 0.30 + hi[2] * 0.70,
        1.0,
    )
    nt.links.new(fac_socket, ramp.inputs["Fac"])
    return ramp


def _set_world_gradient(lo, hi, strength):
    """Screen-locked vertical dream backdrop via Window.Y (0 bottom → 1 top)."""
    world = bpy.context.scene.world
    if world is None:
        print("BG missing world")
        return
    if not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    bg = _world_bg_node(nt)
    out = _world_out_node(nt)
    _clear_world_links(nt, bg)
    _purge_world_helpers(nt)

    tex = nt.nodes.new("ShaderNodeTexCoord")
    tex.name = WORLD_NODE_PREFIX + "TexCoord"
    tex.location = (-720, 40)

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.name = WORLD_NODE_PREFIX + "Separate"
    sep.location = (-500, 40)

    nt.links.new(tex.outputs["Window"], sep.inputs["Vector"])
    ramp = _wire_vertical_ramp(nt, sep.outputs["Y"], lo, hi, WORLD_NODE_PREFIX)

    bg.inputs["Strength"].default_value = float(strength)
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    if not any(l.from_node == bg and l.to_node == out for l in nt.links):
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    print(
        f"BG world gradient lo={lo[0]:.3f},{lo[1]:.3f},{lo[2]:.3f} "
        f"hi={hi[0]:.3f},{hi[1]:.3f},{hi[2]:.3f} str={strength:.2f}"
    )


def _dream_emit_mat(lo, hi, emit_str):
    mat = bpy.data.materials.get(DREAM_MAT)
    if mat is None:
        mat = bpy.data.materials.new(DREAM_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (360, 0)
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.location = (160, 0)
    emit.inputs["Strength"].default_value = float(emit_str)

    tex = nt.nodes.new("ShaderNodeTexCoord")
    tex.location = (-720, 40)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-500, 40)
    # Window.Y is screen-vertical; Object/Generated on the rotated plane read as a solid fill.
    nt.links.new(tex.outputs["Window"], sep.inputs["Vector"])
    ramp = _wire_vertical_ramp(nt, sep.outputs["Y"], lo, hi, "DreamMat_")
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def _clear_dream():
    o = bpy.data.objects.get(DREAM_ROOT)
    if o is not None:
        me = o.data if o.type == "MESH" else None
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
        print("BG cleared dream backdrop")
    mat = bpy.data.materials.get(DREAM_MAT)
    if mat is not None and mat.users == 0:
        bpy.data.materials.remove(mat)


def _ensure_dream(lo, hi, emit_str):
    """Large emissive plane behind the desk so the gradient fills the shot."""
    mat = _dream_emit_mat(lo, hi, emit_str)
    o = bpy.data.objects.get(DREAM_ROOT)
    if o is None or o.type != "MESH":
        if o is not None:
            bpy.data.objects.remove(o, do_unlink=True)
        mesh = bpy.data.meshes.get(DREAM_ROOT) or bpy.data.meshes.new(DREAM_ROOT)
        if len(mesh.vertices) == 0:
            # Unit plane in XY; rotate so local Y becomes world up facing -Y.
            verts = [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)]
            mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
            mesh.update()
        o = bpy.data.objects.new(DREAM_ROOT, mesh)
        bpy.context.scene.collection.objects.link(o)
    o.location = (0.0, 5.4, 2.6)
    o.scale = (28.0, 14.0, 1.0)
    o.rotation_euler = (1.5707963267948966, 0.0, 0.0)  # face the camera
    o.hide_render = False
    o.hide_viewport = False
    o["caplanthe_dream_bg"] = 1
    if o.data.materials:
        o.data.materials[0] = mat
    else:
        o.data.materials.append(mat)
    print(f"BG dream plane emit={emit_str:.2f}")


def _hide_studio(hide):
    for name in STUDIO_WALLS:
        o = bpy.data.objects.get(name)
        if o is None:
            continue
        o.hide_render = hide
        o.hide_viewport = hide
        print(f"BG {'hide' if hide else 'show'} {name}")


def _clear_custom():
    root = bpy.data.objects.get(CUSTOM_ROOT)
    doomed = []
    if root is not None:
        doomed.append(root)
        doomed.extend(list(root.children_recursive))
    for o in list(bpy.data.objects):
        if o.name == CUSTOM_ROOT or o.name.startswith(CUSTOM_ROOT + "."):
            if o not in doomed:
                doomed.append(o)
        if o.get("caplanthe_custom_bg"):
            if o not in doomed:
                doomed.append(o)
    # children first
    doomed = sorted(set(doomed), key=lambda o: len(o.children_recursive), reverse=True)
    for o in doomed:
        bpy.data.objects.remove(o, do_unlink=True)
    print("BG cleared custom backdrop")


def _import_fbx(path, loc, scale_xyz):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise RuntimeError(f"background FBX not found: {path}")
    _clear_custom()
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=True)
    added = [o for o in bpy.data.objects if o not in before]
    if not added:
        raise RuntimeError("the FBX brought in no objects")
    root = bpy.data.objects.new(CUSTOM_ROOT, None)
    bpy.context.scene.collection.objects.link(root)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.5
    root["caplanthe_custom_bg"] = 1
    root.location = loc
    root.scale = scale_xyz
    for o in added:
        o["caplanthe_custom_bg"] = 1
        # keep world transform while parenting under the root
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw
    print(f"BG fbx {os.path.basename(path)} objects={len(added)} loc={tuple(loc)} scale={tuple(scale_xyz)}")


def main():
    preset = (arg("--preset", "studio") or "studio").strip().lower()
    if preset not in PRESETS:
        raise SystemExit(f"unknown background preset: {preset}")
    mood = PRESETS[preset]
    walls = mood.get("walls", True)
    _set_mat_color("CovePaper", mood["cove"])
    _set_mat_color("SlatWall", mood["slat"])
    _set_mat_color("SlatBack", mood["back"])
    if walls:
        _set_world_flat(mood["world"], mood["world_str"])
        _clear_dream()
    else:
        _set_world_gradient(mood["grad_lo"], mood["grad_hi"], mood["world_str"])
        _ensure_dream(mood["grad_lo"], mood["grad_hi"], mood.get("emit_str", 3.0))

    hide_flag = int(arg("--hide-studio", 0, int) or 0) == 1
    fbx = arg("--fbx", "") or ""
    uniform = int(arg("--uniform", 1, int) or 1) == 1
    scale = float(arg("--scale", 1.0, float) or 1.0)
    sx = float(arg("--sx", scale, float) or scale)
    sy = float(arg("--sy", scale, float) or scale)
    sz = float(arg("--sz", scale, float) or scale)
    if uniform:
        sx = sy = sz = scale
    loc = (
        float(arg("--x", 0.0, float) or 0.0),
        float(arg("--y", 0.0, float) or 0.0),
        float(arg("--z", 0.0, float) or 0.0),
    )

    if fbx:
        _clear_dream()
        _import_fbx(fbx, loc, (sx, sy, sz))
        _hide_studio(True if not walls else hide_flag)
    else:
        _clear_custom()
        # Dream presets always drop the cove; cove moods restore walls.
        _hide_studio(not walls)

    # If a previous custom backdrop is still there without a new fbx path, just update transform.
    root = bpy.data.objects.get(CUSTOM_ROOT)
    if root is not None and fbx == "":
        root.location = loc
        root.scale = (sx, sy, sz)
        print(f"BG transform loc={loc} scale={(sx, sy, sz)}")

    bpy.ops.wm.save_mainfile()
    print(f"BG saved preset={preset} walls={int(walls)} hide_studio={int(not walls or hide_flag)} fbx={bool(fbx)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:
        print(f"BG failed: {ex}")
        raise
