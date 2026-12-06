"""Mood-light look: hard cel + inverted-hull ink + strong coloured suns on desaturated materials.

  blender -b scene/caplanthe.blend -P scripts/apply_moodlight.py -- --mood 0|1 [knobs] [--save]

render_chunk.py (--mood), run_episode.py (--mood ...) and the desk's Look tab apply it. Off by default. Mutually
exclusive with apply_cel.py (--cel): when both are asked for, mood wins and cel is switched off (apply_looks()).

On (--mood 1):
  * Materials: every plain Principled material on a mesh gets a toon copy "MoodToon_<name>". Colours are pulled
    toward neutral grey / muted brown. Shading = Shader to RGB of a white diffuse -> constant colour ramp
    (near-black tinted shadow / dim mid / full lit): hard bands, no gradients. The lit bands take the HUE OF THE
    LIGHT that hits them, so the lights drive the palette. Emissive, glass, see-through, mouth cavity and teeth
    materials are skipped, same as apply_cel. The originals are untouched (a fake user keeps them alive).
  * Lights: the studio lights are hidden from the render (their energies are left alone) and two coloured sun lamps
    are added: a warm orange sun raking from front-left and a magenta key from the right that grazes the floor and
    wall, so it mostly rims the hosts. Tiny sun angle -> crisp shadow edges.
  * Window: a hidden blocker (invisible to the camera, casts shadows) with a window opening in front of the sun, so
    the sun lands as one hard-edged pool and the rest of the frame stays near-black.
  * Ink: inverted hull (Solidify, flipped normals, back-face-culled black emission material) with thickness that
    varies per vertex from smooth noise + jitter, so the line is chunky and uneven. Eyelids, planes, the cove and
    the wall slats get no hull. Pure Eevee geometry, no Freestyle, so it is cheap.
  * View: Standard transform, look None.
Off (--mood 0): puts back everything it changed (materials, material slots, hull modifiers, vertex groups, lights,
view transform and look). When mood was never enabled it changes nothing.

Knobs (flags, or edit the constants; all optional):
  --mood-sun-color R,G,B     primary sun, linear, default 1.0,0.42,0.08       --mood-sun-strength 8
  --mood-key-color R,G,B     magenta key, linear, default 0.85,0.08,0.9       --mood-key-strength 7
  --mood-ink-thickness M     hull thickness in world metres, default 0.026    --mood-ink-jitter 0.65 (0 = even, 1 = very uneven)
  --mood-desat 0.45          saturation multiplier on base colours (1 = original)
  --mood-shadow-color R,G,B  tint of the near-black shadow band, default 0.03,0.012,0.07
  --mood-gobo 2              0 clean sun, 1 blinds shadow (busy on the slat wall), 2 window-frame pool of light
  --mood-win-w 7.5 --mood-win-h 4.6 --mood-win-x -1.5 --mood-win-y 1.4   window opening and shift, metres in the sun plane
  --mood-gobo-pitch 0.95 --mood-gobo-width 0.32                         blinds spacing / bar width (--mood-gobo 1)
The sun and key directions are the SUN_ROT / KEY_ROT constants.
"""
import bpy, sys, os, json, math
from mathutils import Vector, noise

PREFIX = "MoodToon_"
GROUP = "MoodToonGroup"
INK_MAT = "MoodInk"
SRC_KEY, FAKE_KEY = "moodlook_src", "moodlook_fake"
STATE_KEY, SAVE_KEY = "moodlook", "moodlook_saved"
SKIP_WORDS = ("mouthcav", "teeth", "dreambg")
NO_HULL_WORDS = ("lid", "mouthcav", "cove", "slats", "vuface", "notebook", "nbcover")   # planes / tiny / wall
LIGHT_NAMES = ("Mood_Sun", "Mood_Key")
GOBO_PREFIX = "Mood_Gobo"


def arg(flag, default=None, cast=str):
    if flag not in sys.argv:
        return default
    i = sys.argv.index(flag)
    return cast(sys.argv[i + 1]) if i + 1 < len(sys.argv) else default


def rgb(flag, default):
    v = arg(flag)
    return tuple(float(x) for x in v.split(",")) if v else default


# ---------------------------------------------------------------- knobs
SUN_COLOR = rgb("--mood-sun-color", (1.0, 0.42, 0.08))
SUN_STRENGTH = arg("--mood-sun-strength", 8.0, float)
SUN_ROT = (math.radians(62), 0.0, math.radians(-40))      # elevation ~25 deg above the horizon, from front-left
KEY_COLOR = rgb("--mood-key-color", (0.85, 0.08, 0.9))
KEY_STRENGTH = arg("--mood-key-strength", 7.0, float)
KEY_ROT = (math.radians(90), 0.0, math.radians(92))       # horizontal, from the right (grazes floor and wall)
SUN_ANGLE = math.radians(0.6)                             # tiny -> crisp shadow edges
DESAT = arg("--mood-desat", 0.45, float)
NEUTRAL_MIX = 0.30                                        # extra pull toward grey-brown (0..1)
NEUTRAL_TINT = (0.62, 0.55, 0.50)
ALBEDO_GAIN, ALBEDO_FLOOR = 1.25, 0.12                    # lift very dark albedos so the coloured light can read on them
SHADOW_TINT = rgb("--mood-shadow-color", (0.03, 0.012, 0.07))
T_SHADOW, T_LIT = 0.09, 0.30                              # light-level thresholds on max(R,G,B) of the white diffuse
MID_GAIN, LIT_GAIN = 0.26, 2.3
INK_COLOR = (0.005, 0.004, 0.010, 1.0)
INK_THICK = arg("--mood-ink-thickness", 0.026, float)
INK_JITTER = arg("--mood-ink-jitter", 0.65, float)
INK_FREQ = 9.0                                            # noise blobs per metre
CHAR_INK_SCALE = 0.8                                      # characters get a slightly finer line than props


# ============================================================ toon group
def _toon_group():
    g = bpy.data.node_groups.get(GROUP)
    if g is not None:
        bpy.data.node_groups.remove(g)
    g = bpy.data.node_groups.new(GROUP, "ShaderNodeTree")
    g.interface.new_socket(name="Albedo", in_out="INPUT", socket_type="NodeSocketColor")
    g.interface.new_socket(name="Normal", in_out="INPUT", socket_type="NodeSocketVector")
    g.interface.new_socket(name="Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    N, L = g.nodes, g.links

    def node(t, x, y, **kw):
        n = N.new(t); n.location = (x, y)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def math_(op, a, b, x, y):
        n = node("ShaderNodeMath", x, y, operation=op)
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = float(v)
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    gi = node("NodeGroupInput", -1400, 0); go = node("NodeGroupOutput", 1100, 0)
    gi.outputs["Albedo"].default_value = (0.8, 0.8, 0.8, 1.0)

    # desaturated, neutral-leaning albedo
    hsv = node("ShaderNodeHueSaturation", -1150, 450)
    hsv.inputs["Saturation"].default_value = DESAT
    L.new(gi.outputs["Albedo"], hsv.inputs["Color"])
    bw = node("ShaderNodeRGBToBW", -1150, 650); L.new(gi.outputs["Albedo"], bw.inputs[0])
    grey = node("ShaderNodeVectorMath", -950, 650, operation="SCALE"); L.new(bw.outputs[0], grey.inputs[3])
    grey.inputs[0].default_value = NEUTRAL_TINT
    # SCALE multiplies the vector by the scalar socket ("Scale" = input 3)
    neut = node("ShaderNodeMix", -750, 500); neut.data_type = "RGBA"
    neut.inputs[0].default_value = NEUTRAL_MIX
    L.new(hsv.outputs["Color"], neut.inputs[6]); L.new(grey.outputs[0], neut.inputs[7])

    # coloured light level from a white diffuse (shadows included)
    diff = node("ShaderNodeBsdfDiffuse", -1150, 100)
    diff.inputs["Color"].default_value = (1, 1, 1, 1)
    L.new(gi.outputs["Normal"], diff.inputs["Normal"])
    s2r = node("ShaderNodeShaderToRGB", -950, 100); L.new(diff.outputs[0], s2r.inputs[0])
    sep = node("ShaderNodeSeparateColor", -780, 100); L.new(s2r.outputs["Color"], sep.inputs[0])
    lv = math_("MAXIMUM", math_("MAXIMUM", sep.outputs[0], sep.outputs[1], -620, 150), sep.outputs[2], -460, 100)
    # hue of the light = colour / peak (so each lit band is the light colour at full value)
    inv = math_("DIVIDE", 1.0, math_("MAXIMUM", lv, 0.0005, -300, -60), -140, -60)
    hue = node("ShaderNodeVectorMath", 0, 0, operation="SCALE")
    L.new(s2r.outputs["Color"], hue.inputs[0]); L.new(inv, hue.inputs[3])

    # constant ramp: 0 = shadow, 1 = mid, 2 = lit  (hard bands)
    ramp = node("ShaderNodeValToRGB", -300, 250, label="bands")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    el[0].position = 0.0; el[0].color = (0, 0, 0, 1)
    el[1].position = T_LIT; el[1].color = (LIT_GAIN, LIT_GAIN, LIT_GAIN, 1)
    mid = el.new(T_SHADOW); mid.color = (MID_GAIN, MID_GAIN, MID_GAIN, 1)
    L.new(lv, ramp.inputs["Fac"])

    lit = node("ShaderNodeVectorMath", 300, 150, operation="MULTIPLY")        # hue * band gain
    L.new(hue.outputs[0], lit.inputs[0]); L.new(ramp.outputs["Color"], lit.inputs[1])
    tint = node("ShaderNodeVectorMath", 500, 150, operation="ADD")            # + near-black shadow tint
    L.new(lit.outputs[0], tint.inputs[0]); tint.inputs[1].default_value = SHADOW_TINT
    lift = node("ShaderNodeVectorMath", 500, 400, operation="MULTIPLY_ADD")
    L.new(neut.outputs[2], lift.inputs[0])
    lift.inputs[1].default_value = (ALBEDO_GAIN,) * 3; lift.inputs[2].default_value = (ALBEDO_FLOOR,) * 3
    col = node("ShaderNodeVectorMath", 700, 250, operation="MULTIPLY")
    L.new(lift.outputs[0], col.inputs[0]); L.new(tint.outputs[0], col.inputs[1])
    em = node("ShaderNodeEmission", 900, 200); em.inputs["Strength"].default_value = 1.0
    L.new(col.outputs[0], em.inputs["Color"])
    L.new(em.outputs[0], go.inputs["Shader"])
    return g


# ============================================================ materials
def _toonable(mat):
    if mat is None or not mat.use_nodes or mat.get(SRC_KEY) is not None or mat.name == INK_MAT:
        return None
    if any(w in mat.name.lower() for w in SKIP_WORDS):
        return None
    nt = mat.node_tree
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None) \
        or next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None or not out.inputs["Surface"].links:
        return None
    p = out.inputs["Surface"].links[0].from_node
    if p.type != "BSDF_PRINCIPLED":
        return None
    i = p.inputs
    em_on = i["Emission Strength"].links or (i["Emission Strength"].default_value > 0 and
            (i["Emission Color"].links or max(i["Emission Color"].default_value[:3]) > 0))
    if em_on or i["Transmission Weight"].default_value > 0 or i["Transmission Weight"].links:
        return None
    if i["Alpha"].links or i["Alpha"].default_value < 0.999:
        return None
    return p


def _toon_copy(mat, p_name, group):
    cel = mat.copy()
    cel.name = (PREFIX + mat.name)[:63]
    cel[SRC_KEY] = mat.name
    cel[FAKE_KEY] = int(mat.use_fake_user)
    nt = cel.node_tree
    p = nt.nodes[p_name]
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None) \
        or next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    gn = nt.nodes.new("ShaderNodeGroup"); gn.node_tree = group; gn.name = PREFIX + "Group"
    gn.location = (p.location.x + 300, p.location.y + 200)
    bc = p.inputs["Base Color"]
    if bc.links:
        nt.links.new(bc.links[0].from_socket, gn.inputs["Albedo"])
    else:
        gn.inputs["Albedo"].default_value = tuple(bc.default_value)
    nrm = p.inputs["Normal"]
    if nrm.links:
        nt.links.new(nrm.links[0].from_socket, gn.inputs["Normal"])
    else:
        geo = nt.nodes.new("ShaderNodeNewGeometry"); geo.location = (gn.location.x - 200, gn.location.y - 200)
        nt.links.new(geo.outputs["Normal"], gn.inputs["Normal"])
    nt.links.new(gn.outputs["Shader"], out.inputs["Surface"])
    return cel


def _swap_materials(saved):
    group = _toon_group()
    made = {}
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        for slot in o.material_slots:
            m = slot.material
            if m is None:
                continue
            if m.name in made:
                slot.material = made[m.name]; continue
            p = _toonable(m)
            if p is None:
                continue
            cel = _toon_copy(m, p.name, group)
            m.use_fake_user = True
            made[m.name] = cel
            slot.material = cel
    return len(made)


def _restore_materials():
    copies = [m for m in bpy.data.materials if m.get(SRC_KEY) is not None]
    by_copy = {m.name: m for m in copies}
    for o in bpy.data.objects:
        for slot in getattr(o, "material_slots", []):
            m = slot.material
            if m is not None and m.name in by_copy:
                orig = bpy.data.materials.get(m[SRC_KEY])
                if orig is not None:
                    slot.material = orig
    for m in copies:
        orig = bpy.data.materials.get(m[SRC_KEY])
        if orig is not None:
            orig.use_fake_user = bool(m.get(FAKE_KEY, 0))
        bpy.data.materials.remove(m)
    g = bpy.data.node_groups.get(GROUP)
    if g is not None:
        bpy.data.node_groups.remove(g)
    return len(copies)


# ============================================================ lights
def _lights_on(saved):
    # The studio lights are hidden from the render (not turned down), so the Look-panel energies the desk writes with
    # apply_look_knobs.py stay valid and come back untouched when mood is switched off.
    saved["lights"] = {}
    for o in bpy.data.objects:
        if o.type == "LIGHT" and o.name not in LIGHT_NAMES:
            saved["lights"][o.name] = bool(o.hide_render)
            o.hide_render = True
    scene = bpy.context.scene
    for name, color, strength, rot in (("Mood_Sun", SUN_COLOR, SUN_STRENGTH, SUN_ROT),
                                       ("Mood_Key", KEY_COLOR, KEY_STRENGTH, KEY_ROT)):
        d = bpy.data.lights.new(name, "SUN")
        d.color = color[:3]; d.energy = strength; d.angle = SUN_ANGLE; d.use_shadow = True
        o = bpy.data.objects.new(name, d)
        o.location = (0, -6, 6); o.rotation_euler = rot
        scene.collection.objects.link(o)


def _lights_off(saved):
    for name, hidden in (saved.get("lights") or {}).items():
        o = bpy.data.objects.get(name)
        if o is not None and o.type == "LIGHT":
            o.hide_render = bool(hidden)
    for name in LIGHT_NAMES:
        o = bpy.data.objects.get(name)
        if o is not None:
            d = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.lights.remove(d)


# ============================================================ blinds gobo (sun raking through slats)
GOBO = arg("--mood-gobo", 2, int)                 # 0 none, 1 blinds (busy on the slat wall), 2 window frame: one big pool of sun
WIN_W, WIN_H = arg("--mood-win-w", 7.5, float), arg("--mood-win-h", 4.6, float)   # window opening in metres, seen from the sun
WIN_X, WIN_Y = arg("--mood-win-x", -1.5, float), arg("--mood-win-y", 1.4, float)   # shift the pool (sun-plane metres)
GOBO_PITCH, GOBO_BAR = arg("--mood-gobo-pitch", 0.95, float), arg("--mood-gobo-width", 0.32, float)


def _gobo_on():
    if not GOBO:
        return
    import bmesh
    scene = bpy.context.scene
    sun = bpy.data.objects["Mood_Sun"]
    d = sun.matrix_world.to_3x3() @ Vector((0, 0, -1))
    pivot = bpy.data.objects.new(GOBO_PREFIX, None)
    pivot.location = Vector((0, 0.3, 0.9)) - d * 3.5
    pivot.rotation_euler = sun.rotation_euler
    scene.collection.objects.link(pivot)
    me = bpy.data.meshes.new(GOBO_PREFIX)
    bm = bmesh.new()
    from mathutils import Matrix

    def box(cx, cy, sx, sy):
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((cx, cy, 0)) @ Matrix.Diagonal((sx, sy, 0.03, 1.0)))

    if GOBO == 1:
        for i in range(-11, 12):                       # horizontal blinds
            box(0, i * GOBO_PITCH, 12.0, GOBO_BAR)
    else:                                              # window frame: opaque border + a cross of mullions
        hw, hh, big = WIN_W / 2, WIN_H / 2, 30.0
        box(WIN_X, WIN_Y + hh + big / 2, big * 2, big)             # top
        box(WIN_X, WIN_Y - hh - big / 2, big * 2, big)             # bottom
        box(WIN_X - hw - big / 2, WIN_Y, big, WIN_H + 0.02)        # left
        box(WIN_X + hw + big / 2, WIN_Y, big, WIN_H + 0.02)        # right
        box(WIN_X, WIN_Y, 0.10, WIN_H)                             # vertical mullion
        box(WIN_X, WIN_Y + 0.25 * WIN_H, WIN_W, 0.10)              # transom
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(GOBO_PREFIX + "Bars", me)
    o.parent = pivot
    o.visible_camera = False                  # only casts the shadow
    scene.collection.objects.link(o)


def _gobo_off():
    for o in list(bpy.data.objects):
        if o.name.startswith(GOBO_PREFIX):
            me = o.data if o.type == "MESH" else None
            bpy.data.objects.remove(o)
            if me is not None:
                bpy.data.meshes.remove(me)


# ============================================================ inverted-hull ink
def _ink_material():
    m = bpy.data.materials.get(INK_MAT)
    if m is not None:
        bpy.data.materials.remove(m)
    m = bpy.data.materials.new(INK_MAT)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = INK_COLOR; em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    m.use_backface_culling = True               # hide the near side of the flipped shell
    for attr in ("use_backface_culling_shadow", "use_backface_culling_lightprobe_volume"):
        if hasattr(m, attr):
            setattr(m, attr, True)
    m.use_fake_user = True
    return m


def _scale_of(o):
    s = o.matrix_world.to_scale()
    return max((abs(s.x) + abs(s.y) + abs(s.z)) / 3.0, 1e-6)


def _hull_targets():
    for o in bpy.data.objects:
        if o.type != "MESH" or o.hide_render or not o.data.polygons:
            continue
        n = o.name.lower()
        if any(w in n for w in NO_HULL_WORDS):
            continue
        if len(o.data.polygons) < 4:
            continue
        mats = [s.material for s in o.material_slots if s.material]
        if not mats or any(any(w in m.name.lower() for w in SKIP_WORDS) for m in mats):
            continue
        yield o


def _ink_on(saved):
    ink = _ink_material()
    saved["hull"] = []
    for o in _hull_targets():
        me = o.data
        n_slots = len(o.material_slots)
        # one ink slot per original slot: the hull faces use index + offset
        for _ in range(n_slots):
            me.materials.append(ink)
        vg = o.vertex_groups.get("MoodInkW") or o.vertex_groups.new(name="MoodInkW")
        for v in me.vertices:
            p = v.co * INK_FREQ
            smooth = 0.5 + 0.5 * noise.noise(p + Vector((11.3, 4.1, 7.7)))
            grain = 0.5 + 0.5 * noise.noise(p * 3.7 + Vector((2.9, 8.2, 1.3)))
            w = (1.0 - INK_JITTER) + INK_JITTER * (0.15 + 0.85 * (0.7 * smooth + 0.3 * grain)) * 1.0
            vg.add([v.index], min(max(w, 0.05), 1.0), "REPLACE")
        char = o.parent is not None and o.parent.type == "ARMATURE"
        k = (CHAR_INK_SCALE if char else 1.0)
        md = o.modifiers.new("MoodHull", "SOLIDIFY")
        md.thickness = INK_THICK * k / _scale_of(o)
        md.offset = 1.0
        md.use_flip_normals = True
        md.use_rim = False
        md.material_offset = n_slots
        md.vertex_group = vg.name
        md.thickness_vertex_group = 0.05
        saved["hull"].append([o.name, n_slots])


def _ink_off(saved):
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        md = o.modifiers.get("MoodHull")
        if md is not None:
            o.modifiers.remove(md)
        vg = o.vertex_groups.get("MoodInkW")
        if vg is not None:
            o.vertex_groups.remove(vg)
        ink = bpy.data.materials.get(INK_MAT)
        if ink is not None:
            for i in reversed(range(len(o.data.materials))):
                if o.data.materials[i] == ink:
                    o.data.materials.pop(index=i)
    ink = bpy.data.materials.get(INK_MAT)
    if ink is not None:
        bpy.data.materials.remove(ink)


# ============================================================ driver
def _disable(scene):
    saved = json.loads(scene[SAVE_KEY]) if SAVE_KEY in scene else {}
    _ink_off(saved)
    _gobo_off()
    _lights_off(saved)
    n = _restore_materials()
    if saved.get("view"):
        try:
            scene.view_settings.view_transform = saved["view"]; scene.view_settings.look = saved["look"]
        except TypeError:
            pass
    for k in (SAVE_KEY, STATE_KEY):
        if k in scene:
            del scene[k]
    print(f"MOOD off (restored {n} materials)")


def apply_moodlight(enabled):
    scene = bpy.context.scene
    _disable(scene)
    if not enabled:
        return
    saved = {"view": scene.view_settings.view_transform, "look": scene.view_settings.look}
    n = _swap_materials(saved)
    _lights_on(saved)
    bpy.context.view_layer.update()
    _gobo_on()
    _ink_on(saved)
    try:
        scene.view_settings.view_transform = "Standard"; scene.view_settings.look = "None"
    except TypeError as ex:
        print("MOOD view:", ex)
    scene[SAVE_KEY] = json.dumps(saved)
    scene[STATE_KEY] = 1
    print(f"MOOD on: {n} toon materials, {len(saved['hull'])} hulls (thickness {INK_THICK} m, jitter {INK_JITTER}), "
          f"sun {SUN_COLOR}x{SUN_STRENGTH}, key {KEY_COLOR}x{KEY_STRENGTH}")


def apply_looks(cel=None, mood=None):
    """Apply the cel and mood-light looks together. They are mutually exclusive: mood wins and cel is switched off.

    cel / mood: True or False to set, None to leave that look untouched. Used by render_chunk.py and
    apply_look_knobs.py so both resolve the pair the same way.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from apply_cel import apply_cel
    if mood:
        if cel:
            print("MOOD: cel and mood light are mutually exclusive; mood light wins, cel stays off")
        apply_cel(False)                     # restores the realistic look first (a no-op when cel was never on)
        apply_moodlight(True)
        return
    if mood is not None:
        apply_moodlight(False)               # put the realistic look back before cel (or nothing) is applied
    if cel is not None:
        apply_cel(bool(cel))


if __name__ == "__main__":
    apply_looks(mood=int(arg("--mood", 1, int) or 0) == 1)
    if "--save" in sys.argv:
        bpy.ops.wm.save_mainfile()
        print("MOOD saved")
