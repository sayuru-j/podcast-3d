"""Toggle a Spider-Verse-style comic look on the current blend.

  blender -b scene/caplanthe.blend -P scripts/apply_cel.py -- --cel 0|1

On (--cel 1):
  * Materials: every plain Principled material on a mesh is swapped for a toon copy named
    CaplantheCel_<name>. The copy keeps the original base colour / texture and normal map, and shades it
    with Shader to RGB -> constant colour ramp (lit / mid / cool dark shadow) plus a small Ben-Day dot screen
    that only shows in the shadow band. Emissive, glass, see-through, mouth-cavity and teeth materials
    keep their original look. The originals are left untouched (a fake user keeps them alive).
  * Ink: GPU inverted hulls - a Solidify shell with flipped normals and a back-face-culled near-black emission
    material, with a wobbling per-vertex thickness. Drawn in the normal Eevee pass (the old Freestyle line sets were
    CPU work per frame). CAPLANTHE_CEL_INK=0 skips the outline.
  * Compositor: a subtle RGB misregistration inserted just before the Composite node, fed from whatever
    fed the Composite (glare, vignette and the rest of the grade stay in the chain).
  * View: Standard view transform, look None, so the flat colours stay punchy.
Off (--cel 0): undoes exactly what --cel 1 did (materials swapped back, cel copies/node groups/line styles
removed, hull modifiers/ink slots gone, the original Composite link, view transform and look restored; Freestyle
settings from older saves too). When cel was
never enabled it changes nothing.

Enabling again rebuilds the toon copies from the current original materials, so edits other scripts make to
the originals (background moods, cove tint) show up the next time cel is applied (render_chunk.py applies it
right before rendering).
"""
import bpy, sys, json, os

NODE_PREFIX = "CaplantheCel_"
STATE_KEY = "caplanthe_cel"            # 1 while cel is on (removed when off)
SAVE_KEY = "caplanthe_cel_saved"       # JSON with what enable changed, so disable can put it back
LEGACY_VIEW_KEY = "caplanthe_cel_view" # written by the first (posterize) version
GROUP = NODE_PREFIX + "Toon"
SRC_KEY = "caplanthe_cel_src"          # on a toon copy: the original material's name
FAKE_KEY = "caplanthe_cel_fake"        # on a toon copy: the original's use_fake_user before enable
SKIP_WORDS = ("mouthcav", "teeth", "dreambg")

# --- look knobs (tuned on the studio set; linear values) ---------------------------------------------------
LIGHT_GAIN = 1.0          # scales the white-diffuse light level before the ramp
T_CORE, T_MID, T_LIGHT = 0.18, 0.45, 1.15   # solid shadow < T_CORE <= halftone band < T_MID <= mid < T_LIGHT <= lit
TONE_SHADOW = (0.10, 0.085, 0.20)  # cool dark shadow (multiplies the albedo)
TONE_MID = (0.55, 0.50, 0.60)
TONE_LIGHT = (1.25, 1.18, 1.08)
DOT_FREQ = 130.0          # dot cells across the frame height (45 degree screen)
DOT_R_MIN, DOT_R_MAX = 0.14, 0.52   # dot radius (fraction of a cell) at the light / dark edge of the band
SATURATION = 1.25        # comic colours run a bit hotter than the textures
INK = (0.012, 0.010, 0.022)
SHIFT = 0.0007            # RGB misregistration, fraction of the frame width
SHIFT_MIX = 0.6


def arg(flag, default=None, cast=str):
    if flag not in sys.argv:
        return default
    i = sys.argv.index(flag)
    if i + 1 >= len(sys.argv):
        return default
    return cast(sys.argv[i + 1])


# ============================================================ toon node group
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
        for k, v in kw.items(): setattr(n, k, v)
        return n
    def math(op, a, b, x, y, label=""):
        n = node("ShaderNodeMath", x, y, operation=op, label=label)
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)): n.inputs[i].default_value = float(v)
            else: L.new(v, n.inputs[i])
        return n.outputs[0]
    gi = node("NodeGroupInput", -1400, 0); go = node("NodeGroupOutput", 900, 0)
    gi.outputs["Albedo"].default_value = (0.8, 0.8, 0.8, 1.0)

    # light level from a white diffuse (shadows included), independent of the albedo
    diff = node("ShaderNodeBsdfDiffuse", -1150, 200)
    diff.inputs["Color"].default_value = (1, 1, 1, 1)
    L.new(gi.outputs["Normal"], diff.inputs["Normal"])
    s2r = node("ShaderNodeShaderToRGB", -950, 200); L.new(diff.outputs[0], s2r.inputs[0])
    bw = node("ShaderNodeRGBToBW", -780, 200); L.new(s2r.outputs["Color"], bw.inputs[0])
    lv = math("MULTIPLY", bw.outputs[0], LIGHT_GAIN, -620, 200, "light level")

    ramp = node("ShaderNodeValToRGB", -440, 260, label="tones")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    el[0].position = 0.0; el[0].color = (*TONE_SHADOW, 1)
    el[1].position = T_LIGHT; el[1].color = (*TONE_LIGHT, 1)
    mid = el.new(T_MID); mid.color = (*TONE_MID, 1)
    L.new(lv, ramp.inputs["Fac"])

    # Ben-Day dots in screen space (square cells via the render aspect, 45 degree grid)
    tc = node("ShaderNodeTexCoord", -1150, -250)
    sep = node("ShaderNodeSeparateXYZ", -950, -250); L.new(tc.outputs["Window"], sep.inputs[0])
    asp = node("ShaderNodeValue", -950, -420, label="aspect"); asp.name = NODE_PREFIX + "Aspect"
    asp.outputs[0].default_value = 16 / 9
    try:
        fc = asp.outputs[0].driver_add("default_value"); d = fc.driver; d.type = "SCRIPTED"
        for nm, path in (("w", "render.resolution_x"), ("h", "render.resolution_y")):
            v = d.variables.new(); v.name = nm; v.type = "SINGLE_PROP"
            v.targets[0].id_type = "SCENE"; v.targets[0].id = bpy.context.scene; v.targets[0].data_path = path
        d.expression = "w / max(h, 1)"      # simple expression: evaluated without Python auto-run
    except Exception as ex:
        print("CEL aspect driver skipped:", ex)
    xa = math("MULTIPLY", sep.outputs["X"], asp.outputs[0], -780, -250)
    k = DOT_FREQ * 0.70710678
    u = math("MULTIPLY", math("ADD", xa, sep.outputs["Y"], -620, -200), k, -460, -200)
    v = math("MULTIPLY", math("SUBTRACT", sep.outputs["Y"], xa, -620, -320), k, -460, -320)
    fu = math("SUBTRACT", math("FRACT", u, 0, -300, -200), 0.5, -150, -200)
    fv = math("SUBTRACT", math("FRACT", v, 0, -300, -320), 0.5, -150, -320)
    r2 = math("ADD", math("MULTIPLY", fu, fu, 0, -200), math("MULTIPLY", fv, fv, 0, -320), 150, -260)
    # dot radius grows toward the dark edge of the band -> a printed halftone gradient
    mr = node("ShaderNodeMapRange", 150, -480, clamp=True)
    L.new(lv, mr.inputs["Value"])
    mr.inputs["From Min"].default_value = T_CORE; mr.inputs["From Max"].default_value = T_MID
    mr.inputs["To Min"].default_value = DOT_R_MAX; mr.inputs["To Max"].default_value = DOT_R_MIN
    rad2 = math("MULTIPLY", mr.outputs[0], mr.outputs[0], 300, -480)
    dot = math("LESS_THAN", r2, rad2, 450, -300, "dot")
    in_band = math("MULTIPLY", math("GREATER_THAN", lv, T_CORE, 300, -100), math("LESS_THAN", lv, T_MID, 300, -160),
                   450, -120, "halftone band")
    lift = math("MULTIPLY", in_band, math("SUBTRACT", 1.0, dot, 600, -300), 750, -200)   # 1 = paper (mid tone) between dots

    tone = node("ShaderNodeMix", 100, 300); tone.data_type = "RGBA"; tone.blend_type = "MIX"
    L.new(lift, tone.inputs["Factor"])
    L.new(ramp.outputs["Color"], tone.inputs[6]); tone.inputs[7].default_value = (*TONE_MID, 1)
    hsv = node("ShaderNodeHueSaturation", -200, 450)
    hsv.inputs["Saturation"].default_value = SATURATION
    L.new(gi.outputs["Albedo"], hsv.inputs["Color"])
    col = node("ShaderNodeVectorMath", 300, 200, operation="MULTIPLY")
    L.new(hsv.outputs["Color"], col.inputs[0]); L.new(tone.outputs[2], col.inputs[1])
    em = node("ShaderNodeEmission", 700, 100); em.inputs["Strength"].default_value = 1.0
    L.new(col.outputs[0], em.inputs["Color"])
    L.new(em.outputs[0], go.inputs["Shader"])
    return g


# ============================================================ materials
def _toonable(mat):
    if mat is None or not mat.use_nodes or mat.get(SRC_KEY) is not None:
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
    cel.name = (NODE_PREFIX + mat.name)[:63]
    cel[SRC_KEY] = mat.name
    cel[FAKE_KEY] = int(mat.use_fake_user)
    nt = cel.node_tree
    p = nt.nodes[p_name]
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None) \
        or next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    gn = nt.nodes.new("ShaderNodeGroup"); gn.node_tree = group; gn.name = NODE_PREFIX + "Toon"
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
        geo = nt.nodes.new("ShaderNodeNewGeometry"); geo.name = NODE_PREFIX + "Geo"
        geo.location = (gn.location.x - 200, gn.location.y - 200)
        nt.links.new(geo.outputs["Normal"], gn.inputs["Normal"])
    nt.links.new(gn.outputs["Shader"], out.inputs["Surface"])
    return cel


def _swap_materials():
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
            m.use_fake_user = True          # keep the original alive while no slot uses it
            made[m.name] = cel
            slot.material = cel
    return len(made)


def _restore_materials():
    copies = [m for m in bpy.data.materials if m.get(SRC_KEY) is not None]
    if not copies:
        return 0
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


# ============================================================ inverted-hull ink (GPU)
# A Solidify shell with flipped normals and a back-face-culled black emission material draws the outline in the
# normal Eevee pass. The old Freestyle line sets ran on the CPU for every frame and were the slowest part of the
# cel look; _disable_ink() below still removes them from blends saved by that version.
INK_MAT = NODE_PREFIX + "InkHull"
HULL_MOD = NODE_PREFIX + "Hull"
HULL_VG = NODE_PREFIX + "InkW"
INK_THICK = 0.016         # metres of outline on props
CHAR_INK_SCALE = 0.8      # characters get a slightly finer line than props
INK_JITTER = 0.45         # 0 = even line, 1 = strongly varying (hand-inked wobble)
INK_FREQ = 9.0            # wobble blobs per metre
NO_HULL_WORDS = ("lid", "mouthcav", "cove", "slats", "vuface", "notebook", "nbcover")   # planes / tiny / wall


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
    em.inputs["Color"].default_value = (*INK, 1.0); em.inputs["Strength"].default_value = 1.0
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
        if o.type != "MESH" or o.hide_render or not o.data.polygons or len(o.data.polygons) < 4:
            continue
        n = o.name.lower()
        if any(w in n for w in NO_HULL_WORDS):
            continue
        mats = [s.material for s in o.material_slots if s.material]
        if not mats or any(any(w in m.name.lower() for w in SKIP_WORDS) for m in mats):
            continue
        yield o


def _enable_ink(scene, saved):
    from mathutils import Vector, noise
    ink = _ink_material()
    done = {}                                   # mesh data -> number of original slots (shared meshes get one ink slot set)
    count = 0
    for o in _hull_targets():
        me = o.data
        if me.name not in done:
            done[me.name] = len(o.material_slots)
            for _ in range(done[me.name]):
                me.materials.append(ink)
        n_slots = done[me.name]
        vg = o.vertex_groups.get(HULL_VG) or o.vertex_groups.new(name=HULL_VG)
        for v in me.vertices:
            p = v.co * INK_FREQ
            smooth = 0.5 + 0.5 * noise.noise(p + Vector((11.3, 4.1, 7.7)))
            grain = 0.5 + 0.5 * noise.noise(p * 3.7 + Vector((2.9, 8.2, 1.3)))
            w = (1.0 - INK_JITTER) + INK_JITTER * (0.15 + 0.85 * (0.7 * smooth + 0.3 * grain))
            vg.add([v.index], min(max(w, 0.05), 1.0), "REPLACE")
        char = o.parent is not None and o.parent.type == "ARMATURE"
        md = o.modifiers.new(HULL_MOD, "SOLIDIFY")
        md.thickness = INK_THICK * (CHAR_INK_SCALE if char else 1.0) / _scale_of(o)
        md.offset = 1.0
        md.use_flip_normals = True
        md.use_rim = False
        md.material_offset = n_slots
        md.vertex_group = vg.name
        md.thickness_vertex_group = 0.05
        count += 1
    saved["hull"] = count


def _hull_off(scene):
    """Remove the hull modifiers, weight groups and the ink slots again (also cleans up after a crash)."""
    ink = bpy.data.materials.get(INK_MAT)
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        md = o.modifiers.get(HULL_MOD)
        if md is not None:
            o.modifiers.remove(md)
        vg = o.vertex_groups.get(HULL_VG)
        if vg is not None:
            o.vertex_groups.remove(vg)
    if ink is not None:
        for me in bpy.data.meshes:
            for i in reversed(range(len(me.materials))):
                if me.materials[i] == ink:
                    me.materials.pop(index=i)
        bpy.data.materials.remove(ink)


def _disable_ink(scene, saved):
    fsv = saved.get("fs")
    for vl in scene.view_layers:
        fs = vl.freestyle_settings
        for ls in list(fs.linesets):
            if ls.name.startswith(NODE_PREFIX):
                fs.linesets.remove(ls)
        if fsv and vl.name in fsv["layers"]:
            st = fsv["layers"][vl.name]
            vl.use_freestyle = st["use"]; fs.crease_angle = st["crease"]; fs.use_culling = st["culling"]
            for ls in fs.linesets:
                if ls.name in st["sets"]:
                    ls.show_render = st["sets"][ls.name]
    for style in list(bpy.data.linestyles):
        if style.name.startswith(NODE_PREFIX) and style.users == 0:
            bpy.data.linestyles.remove(style)
    if fsv:
        r = scene.render
        r.use_freestyle = fsv["use_freestyle"]; r.line_thickness_mode = fsv["mode"]; r.line_thickness = fsv["thick"]


# ============================================================ compositor misregistration
def _purge_cel_nodes(nt):
    for n in list(nt.nodes):
        if n.name.startswith(NODE_PREFIX):
            nt.nodes.remove(n)


def _enable_comp(scene, saved):
    saved["use_nodes"] = bool(scene.use_nodes)
    scene.use_nodes = True
    nt = scene.node_tree
    comp = next((n for n in nt.nodes if n.type == "COMPOSITE"), None)
    if comp is None:
        saved["comp_src"] = None
        return
    link = comp.inputs["Image"].links[0] if comp.inputs["Image"].links else None
    if link is None:
        saved["comp_src"] = None
        return
    src = link.from_socket
    saved["comp_src"] = [link.from_node.name, src.identifier]
    N, L = nt.nodes, nt.links
    def node(t, name, x, y):
        n = N.new(t); n.name = NODE_PREFIX + name; n.label = "cel " + name; n.location = (x, y); return n
    x0, y0 = comp.location.x, comp.location.y - 300
    sep = node("CompositorNodeSeparateColor", "SepRGB", x0 - 900, y0); sep.mode = "RGB"
    L.new(src, sep.inputs["Image"])
    shifted = {}
    for ch, dx, dy in (("Red", SHIFT, 0.0), ("Blue", -SHIFT, SHIFT * 0.5)):
        tr = node("CompositorNodeTranslate", "Shift" + ch[0], x0 - 650, y0 + (150 if ch == "Red" else -150))
        tr.use_relative = True
        tr.inputs["X"].default_value = dx; tr.inputs["Y"].default_value = dy
        L.new(sep.outputs[ch], tr.inputs["Image"]); shifted[ch] = tr.outputs["Image"]
    comb = node("CompositorNodeCombineColor", "CombRGB", x0 - 420, y0); comb.mode = "RGB"
    L.new(shifted["Red"], comb.inputs["Red"]); L.new(sep.outputs["Green"], comb.inputs["Green"])
    L.new(shifted["Blue"], comb.inputs["Blue"]); L.new(sep.outputs["Alpha"], comb.inputs["Alpha"])
    mix = node("CompositorNodeMixRGB", "Misregister", x0 - 200, y0)
    mix.inputs["Fac"].default_value = SHIFT_MIX
    L.new(src, mix.inputs[1]); L.new(comb.outputs["Image"], mix.inputs[2])
    L.remove(link)
    L.new(mix.outputs["Image"], comp.inputs["Image"])


def _disable_comp(scene, saved):
    if scene.node_tree is None:
        return
    nt = scene.node_tree
    had = any(n.name.startswith(NODE_PREFIX) for n in nt.nodes)
    _purge_cel_nodes(nt)
    comp = next((n for n in nt.nodes if n.type == "COMPOSITE"), None)
    src = saved.get("comp_src") if "comp_src" in saved else None
    if comp is not None and src:
        node = nt.nodes.get(src[0])
        sock = next((s for s in node.outputs if s.identifier == src[1]), None) if node else None
        if sock is not None:
            for lk in list(comp.inputs["Image"].links):
                nt.links.remove(lk)
            nt.links.new(sock, comp.inputs["Image"])
    elif comp is not None and had and not comp.inputs["Image"].links and "comp_src" not in saved:
        # legacy posterize version (no saved state): reconnect the end of the grade chain it orphaned
        # (the deepest node with an unused Image output), else the render layer itself
        def depth(n, seen=()):
            ups = [lk.from_node for sock in n.inputs for lk in sock.links if lk.from_node not in seen]
            return 1 + max((depth(u, seen + (n,)) for u in ups), default=0)
        ends = [n for n in nt.nodes if n.type not in ("COMPOSITE", "VIEWER", "R_LAYERS") and "Image" in n.outputs
                and not n.outputs["Image"].links and any(sock.links for sock in n.inputs)]
        end = max(ends, key=depth, default=None) or next((n for n in nt.nodes if n.type == "R_LAYERS"), None)
        if end is not None:
            nt.links.new(end.outputs["Image"], comp.inputs["Image"])
            print(f"CEL legacy cleanup: Composite fed from {end.name}")
    if "use_nodes" in saved:
        scene.use_nodes = saved["use_nodes"]


# ============================================================ on / off
def _disable_cel(scene):
    raw = scene.get(SAVE_KEY)
    saved = json.loads(raw) if raw else {}
    _hull_off(scene)
    n = _restore_materials()
    _disable_ink(scene, saved)      # Freestyle lines from blends saved by the older version
    _disable_comp(scene, saved)
    if "view" in saved:
        try:
            scene.view_settings.view_transform = saved["view"]
            scene.view_settings.look = saved["look"]
        except TypeError as ex:
            print("CEL could not restore the view:", ex)
    elif scene.get(LEGACY_VIEW_KEY):
        try:
            scene.view_settings.view_transform = scene[LEGACY_VIEW_KEY]
        except TypeError:
            pass
    for k in (SAVE_KEY, LEGACY_VIEW_KEY, STATE_KEY):
        if k in scene:
            del scene[k]
    print(f"CEL off (restored {n} materials)" if (raw or n) else "CEL off (nothing to undo)")


def _enable_cel(scene):
    _disable_cel(scene)                     # fresh copies from the current originals
    saved = {"view": scene.view_settings.view_transform, "look": scene.view_settings.look}
    n = _swap_materials()
    ink = os.environ.get("CAPLANTHE_CEL_INK", "1").strip().lower() not in ("0", "false", "no", "off")
    if ink:
        _enable_ink(scene, saved)           # GPU inverted hulls; CAPLANTHE_CEL_INK=0 skips the outline
    _enable_comp(scene, saved)
    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
    except TypeError as ex:
        print("CEL view transform:", ex)
    scene[SAVE_KEY] = json.dumps(saved)
    scene[STATE_KEY] = 1
    print(f"CEL on (spider-verse): {n} toon materials, {'hull ink' if ink else 'no ink (CAPLANTHE_CEL_INK=0)'}, misregistration")


def apply_cel(enabled):
    scene = bpy.context.scene
    if enabled:
        _enable_cel(scene)
    else:
        _disable_cel(scene)


if __name__ == "__main__":
    on = int(arg("--cel", 0, int) or 0) == 1
    try:
        apply_cel(on)
        bpy.ops.wm.save_mainfile()
        print(f"CEL saved enabled={int(on)}")
    except Exception as ex:
        print(f"CEL failed: {ex}")
        raise
