"""Stylised Pixar-ish characters for CapLanthe: Jotha (left) and Hez (right).
Built procedurally from metaballs + shells derived from the head mesh. Each character gets a simple
empty-based rig (Root > Spine > Neck/Head, Shoulder > Elbow) driven later by animate.py."""
import bpy, bmesh, math, random
from mathutils import Vector, Matrix, Euler, Quaternion
from lib import *
import build_set
import build_studio

K = 0.574  # metaball: lone BALL with stiffness 2 has surface at K*radius

def meta_mesh(name, elems, res=0.006, mat=None, parent=None, loc=(0, 0, 0), thresh=0.6):
    mb = bpy.data.metaballs.new(name + "_mb"); mb.resolution = res; mb.render_resolution = res; mb.threshold = thresh
    for e in elems:
        t = e.get("t", "ELLIPSOID"); el = mb.elements.new(type=t); el.co = e["co"]; el.stiffness = e.get("stiff", 2.0)
        if t == "BALL": el.radius = e["r"] / K
        elif t == "ELLIPSOID":
            s = e["s"]; m = max(s); el.radius = m / K; el.size_x, el.size_y, el.size_z = s[0] / m, s[1] / m, s[2] / m
        elif t == "CAPSULE":
            el.radius = e["r"] / K; el.size_x = e["len"]
        if "rot" in e: el.rotation = Euler([math.radians(a) for a in e["rot"]]).to_quaternion()
        if e.get("neg"): el.use_negative = True
    tmp = bpy.data.objects.new(name + "_tmp", mb); bpy.context.scene.collection.objects.link(tmp)
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg)); me.name = name
    bpy.data.objects.remove(tmp); bpy.data.metaballs.remove(mb)
    o = obj(name, me, loc, mat=mat, parent=parent); smooth(o)
    return o

def capsule(name, a, b, r, mat=None, parent=None, r2=None, seg=24):
    """Capsule mesh from point a to b (in parent space)."""
    a, b = Vector(a), Vector(b); L = (b - a).length
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=16, radius=1)
    r2 = r if r2 is None else r2
    for v in bm.verts:
        top = v.co.z > 0; rr = r2 if top else r
        v.co = Vector((v.co.x * rr, v.co.y * rr, v.co.z * rr + (L if top else 0)))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = obj(name, me, a, mat=mat, parent=parent); smooth(o)
    o.rotation_euler = (b - a).to_track_quat('Z', 'Y').to_euler()
    return o

def empty(name, loc, parent=None, size=0.05):
    e = bpy.data.objects.new(name, None); link(e); e.empty_display_size = size; e.location = loc
    if parent: e.parent = parent
    return e

# ------------------------------------------------------------------ materials
def skin_mat(name, col):
    m = pbr(name, col, rough=0.48, sss=0.25, sss_radius=(1.0, 0.35, 0.2), spec=0.4)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    # subtle blush / colour variation
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 30
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.inputs["Factor"].default_value = 0.08
    mix.inputs["A"].default_value = (*col, 1); L.new(nz.outputs["Color"], mix.inputs["B"]); L.new(mix.outputs["Result"], b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.05; nz2 = N.new("ShaderNodeTexNoise"); nz2.inputs["Scale"].default_value = 400
    L.new(nz2.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m

def hair_mat(name, col, stripe_scale=120, curly=False, fade_skin=None):
    m = pbr(name, col, rough=0.55, sheen=0.0, spec=0.4, coat=0.0)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    if curly:
        tex = N.new("ShaderNodeTexVoronoi"); tex.inputs["Scale"].default_value = 160; tex.feature = 'SMOOTH_F1'
        L.new(tc.outputs["Object"], tex.inputs["Vector"]); hs = tex.outputs["Distance"]
    else:
        tex = N.new("ShaderNodeTexWave"); tex.wave_type = 'BANDS'; tex.bands_direction = 'X'
        tex.inputs["Scale"].default_value = stripe_scale; tex.inputs["Distortion"].default_value = 2; tex.inputs["Detail"].default_value = 1
        L.new(tc.outputs["Object"], tex.inputs["Vector"]); hs = tex.outputs["Fac"]
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.18; L.new(hs, bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    # strand highlight variation
    ramp = N.new("ShaderNodeValToRGB"); ramp.color_ramp.elements[0].color = (*[c * 0.55 for c in col], 1); ramp.color_ramp.elements[1].color = (*[min(1, c * 1.35) for c in col], 1)
    L.new(hs, ramp.inputs["Fac"]); col_out = ramp.outputs["Color"]
    if fade_skin:
        sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
        mr = N.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = fade_skin[1]; mr.inputs["From Max"].default_value = fade_skin[2]
        L.new(sep.outputs["Z"], mr.inputs["Value"])
        mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; L.new(mr.outputs["Result"], mx.inputs["Factor"])
        mx.inputs["A"].default_value = (*fade_skin[0], 1); L.new(col_out, mx.inputs["B"]); col_out = mx.outputs["Result"]
    L.new(col_out, b.inputs["Base Color"])
    return m

def eye_mat(name, iris=(0.12, 0.05, 0.015)):
    """Eyeball facing -Y in object space: white sclera, brown iris with gradient, black pupil, glossy coat."""
    m, N, L = pbr(name, (0.9, 0.88, 0.85), rough=0.25, coat=1.0, sss=0.1), None, None
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    b.inputs["Coat Roughness"].default_value = 0.02
    tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    vx = N.new("ShaderNodeCombineXYZ"); L.new(sep.outputs["X"], vx.inputs["X"]); L.new(sep.outputs["Z"], vx.inputs["Y"])
    ln = N.new("ShaderNodeVectorMath"); ln.operation = 'LENGTH'; L.new(vx.outputs[0], ln.inputs[0])
    # only front hemisphere (y<0)
    gate = N.new("ShaderNodeMath"); gate.operation = 'LESS_THAN'; gate.inputs[1].default_value = 0.0; L.new(sep.outputs["Y"], gate.inputs[0])
    R = 0.045
    ramp = N.new("ShaderNodeValToRGB"); cr = ramp.color_ramp; cr.interpolation = 'EASE'
    iris = tuple(x * 0.7 for x in iris)
    cr.elements[0].position = 0.0; cr.elements[0].color = (0.005, 0.004, 0.004, 1)
    cr.elements[1].position = 1.0; cr.elements[1].color = (0.9, 0.88, 0.85, 1)
    for p, c in [(0.36, (0.005, 0.004, 0.004, 1)), (0.40, (*[x * 0.6 for x in iris], 1)), (0.62, (*[x * 1.8 for x in iris], 1)), (0.70, (*[x * 0.5 for x in iris], 1)), (0.74, (0.82, 0.8, 0.76, 1))]:
        e = cr.elements.new(p); e.color = c
    div = N.new("ShaderNodeMath"); div.operation = 'DIVIDE'; div.inputs[1].default_value = R; L.new(ln.outputs["Value"], div.inputs[0])
    # behind: force white
    mx = N.new("ShaderNodeMath"); mx.operation = 'MULTIPLY_ADD'; mx.inputs[2].default_value = 0.0
    inv = N.new("ShaderNodeMath"); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0; L.new(gate.outputs[0], inv.inputs[1])
    add = N.new("ShaderNodeMath"); add.operation = 'ADD'; L.new(div.outputs[0], add.inputs[0]); L.new(inv.outputs[0], add.inputs[1])
    L.new(add.outputs[0], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m

def mouth_mat(name):
    """Mouth decal on an ellipsoid: top band teeth, dark cavity, tongue at bottom (object space, unscaled)."""
    m = pbr(name, (0.08, 0.01, 0.01), rough=0.5)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    nz = N.new("ShaderNodeMath"); nz.operation = 'DIVIDE'; nz.inputs[1].default_value = 0.018; L.new(sep.outputs["Z"], nz.inputs[0])
    ramp = N.new("ShaderNodeValToRGB"); cr = ramp.color_ramp; cr.interpolation = 'CONSTANT'
    cr.elements[0].position = 0.0; cr.elements[0].color = (0.35, 0.06, 0.06, 1)   # tongue (bottom)
    cr.elements[1].position = 0.78; cr.elements[1].color = (0.85, 0.82, 0.75, 1)  # teeth (top)
    e = cr.elements.new(0.25); e.color = (0.05, 0.008, 0.008, 1)
    mr = N.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -1; mr.inputs["From Max"].default_value = 1
    L.new(nz.outputs[0], mr.inputs["Value"]); L.new(mr.outputs["Result"], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m

# ------------------------------------------------------------------ head
def head_skin_mat(name, P):
    """Skin with a short 'fade' of dark hair on the sides/back of the scalp (object space of the head)."""
    m = skin_mat(name, P["skin"]); N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    base = b.inputs["Base Color"].links[0].from_socket
    tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    mz = N.new("ShaderNodeMapRange"); mz.inputs["From Min"].default_value = -0.02; mz.inputs["From Max"].default_value = 0.05; L.new(sep.outputs["Z"], mz.inputs["Value"])
    my = N.new("ShaderNodeMapRange"); my.inputs["From Min"].default_value = -0.12; my.inputs["From Max"].default_value = -0.07; L.new(sep.outputs["Y"], my.inputs["Value"])
    mul = N.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'; L.new(mz.outputs["Result"], mul.inputs[0]); L.new(my.outputs["Result"], mul.inputs[1])
    mul2 = N.new("ShaderNodeMath"); mul2.operation = 'MULTIPLY'; mul2.inputs[1].default_value = 0.85; L.new(mul.outputs[0], mul2.inputs[0])
    mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; L.new(mul2.outputs[0], mx.inputs["Factor"]); L.new(base, mx.inputs["A"])
    mx.inputs["B"].default_value = (*P["hair_col"], 1); L.new(mx.outputs["Result"], b.inputs["Base Color"])
    return m

def ray_front(o, x, z, y0=-1.0):
    """Hit point on mesh o (local space) casting +Y from the front at (x, z)."""
    ok, loc, nor, idx = o.ray_cast(Vector((x, y0, z)), Vector((0, 1, 0)))
    return (loc, nor) if ok else (None, None)

def build_head(P, head_piv, skin):
    tag = P["tag"]
    elems = [
        {"s": (0.15, 0.158, 0.162), "co": (0, 0.014, 0.038)},              # cranium
        {"s": P["face_s"], "co": (0, -0.04, -0.058)},                          # cheeks / jaw
        {"t": "BALL", "r": 0.05, "co": (0, -0.1, -0.122)},                     # chin
        {"s": (0.06, 0.05, 0.05), "co": (0.07, -0.1, -0.03)}, {"s": (0.06, 0.05, 0.05), "co": (-0.07, -0.1, -0.03)},  # cheekbones
        {"s": P["nose_s"], "co": (0, -0.168, -0.028), "stiff": 3.0},          # nose
        {"s": (0.022, 0.038, 0.052), "co": (0.152, 0.018, -0.02), "rot": (0, 0, 15)},  # ears
        {"s": (0.022, 0.038, 0.052), "co": (-0.152, 0.018, -0.02), "rot": (0, 0, -15)},
        {"t": "BALL", "r": 0.04, "co": (0.062, -0.135, 0.018), "neg": True, "stiff": 1.0},  # eye sockets
        {"t": "BALL", "r": 0.04, "co": (-0.062, -0.135, 0.018), "neg": True, "stiff": 1.0},
    ]
    hs = head_skin_mat(f"{tag}_HeadSkin", P) if P["curly"] else skin
    head = meta_mesh(f"{tag}_Head", elems, res=0.005, mat=hs, parent=head_piv)
    bpy.context.view_layer.update()
    return head

def shell_from(src, name, keep, offset_fn, mat, parent, solid=0.004, subsurf_lv=1):
    """Copy verts of src where keep(co) and push them out along normals by offset_fn(co, normal)."""
    me = src.data.copy(); me.name = name
    bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table(); bm.normal_update()
    dead = [v for v in bm.verts if not keep(v.co)]
    bmesh.ops.delete(bm, geom=dead, context='VERTS')
    for v in bm.verts:
        v.co = v.co + v.normal * offset_fn(v.co, v.normal)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(mat)
    o = obj(name, me, (0, 0, 0), parent=parent); smooth(o)
    if solid:
        s = o.modifiers.new("sol", "SOLIDIFY"); s.thickness = solid; s.offset = -1; s.use_even_offset = True
    if subsurf_lv: subsurf(o, subsurf_lv)
    return o

def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a))); return t * t * (3 - 2 * t)

def face_rig(P, head, head_piv, skin, M):
    """Eyes, lids, brows, mouth, beard, hair, nose-free extras. Returns dict of animatable parts."""
    tag = P["tag"]; R = {}
    hair_col = P["hair_col"]
    eyem = eye_mat(f"{tag}_Eye")
    for side, sx in (("L", 1), ("R", -1)):
        c = Vector((sx * 0.062, -0.128, 0.02))
        piv = empty(f"{tag}_EyePiv{side}", c, parent=head_piv, size=0.02)
        e = sphere(f"{tag}_Eye{side}", 0.045, (0, 0, 0), mat=eyem, parent=piv, seg=48, rings=24)
        R["eye" + side] = piv
        # upper / lower lids (hemispherical skin shells rotating about X)
        for lid, zsign in (("Up", 1), ("Lo", -1)):
            bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=0.0485)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z * zsign < -0.002], context='VERTS')
            me = bpy.data.meshes.new(f"{tag}_Lid{lid}{side}"); bm.to_mesh(me); bm.free()
            lp = empty(f"{tag}_LidPiv{lid}{side}", c, parent=head_piv, size=0.02)
            lo = obj(f"{tag}_Lid{lid}{side}", me, (0, 0, 0), mat=skin, parent=lp); smooth(lo)
            sol = lo.modifiers.new("sol", "SOLIDIFY"); sol.thickness = 0.004
            R[f"lid{lid}{side}"] = lp
            lp.rotation_euler = (math.radians(-22 if lid == "Up" else 28), 0, 0)
        # lash line on upper lid edge
        # brows
        bpts = [(sx * (0.025 + 0.06 * t), 0, 0.012 * math.sin(math.pi * (0.25 + 0.75 * t)) - 0.004 * t) for t in [i / 6 for i in range(7)]]
        bp = empty(f"{tag}_BrowPiv{side}", (0, -0.168, 0.088), parent=head_piv, size=0.02)
        br = curve_obj(f"{tag}_Brow{side}", [(x, -0.012 * abs(x) / 0.085, z) for (x, _, z) in bpts], bevel=P["brow_w"], parent=bp,
                       mat=hair_mat(f"{tag}_BrowMat", hair_col), kind='NURBS')
        br.data.bevel_resolution = 2
        br.scale = (1, 1, 0.75)
        R["brow" + side] = bp
    # mouth: placed on the skin surface found by ray casting the head mesh
    hit, _ = ray_front(head, 0.0, -0.09)
    my = hit.y if hit else -0.16
    mp = empty(f"{tag}_MouthPiv", (0, my + 0.002, -0.09), parent=head_piv, size=0.02)
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1)
    for v in bm.verts:
        x, y, z = v.co; v.co = Vector((x * 0.032, y * 0.01, z * 0.018 + 0.008 * (x * x)))  # slight smile curve
    me = bpy.data.meshes.new(f"{tag}_Mouth"); bm.to_mesh(me); bm.free()
    mo = obj(f"{tag}_Mouth", me, (0, 0, 0), mat=mouth_mat(f"{tag}_MouthMat"), parent=mp); smooth(mo)
    R["mouth"] = mp
    lip = capsule(f"{tag}_LowerLip", (-0.02, 0, 0), (0.02, 0, 0), 0.006, mat=pbr(f"{tag}_LipMat", P["lip_col"], rough=0.35, sss=0.3), parent=mp)
    lip.location = (-0.02, -0.001, -0.016); lip.rotation_euler = (0, math.radians(90), 0)
    R["lip"] = lip
    # beard + hair from metaball clumps placed on the head surface
    C0 = Vector((0, 0.0, 0.0))
    def surf(d):
        d = Vector(d).normalized(); o = C0 + d * 0.5
        ok, loc, nor, _ = head.ray_cast(o, -d)
        return (loc, nor) if ok else (None, None)
    def sph_dirs(n=2400):
        ga = math.pi * (3 - math.sqrt(5))
        for i in range(n):
            z = 1 - 2 * (i + 0.5) / n; r = math.sqrt(1 - z * z); a = ga * i
            yield Vector((r * math.cos(a), r * math.sin(a), z))
    rnd = random.Random(hash(tag) & 0xffff)
    beard_m = hair_mat(f"{tag}_BeardMat", P["beard_col"], stripe_scale=400)
    bt = P["beard_t"]; mz = -0.09
    upper, lower = [], []
    for d in sph_dirs(5000):
        p, n = surf(d)
        if p is None: continue
        x, y, z = p
        if y > 0.07 or n.y > 0.45: continue
        lip_hole = (x / 0.036) ** 2 + ((z - mz) / 0.017) ** 2 < 1.0
        if lip_hole: continue
        mous = abs(x) < 0.05 and mz + 0.014 < z < mz + 0.032 and y < -0.11
        side = abs(x) > 0.1 and z < 0.01 and -0.07 < y < 0.06
        jaw = z < P["beard_top"] - 0.35 * max(0, 0.06 - abs(x)) and not (abs(x) < 0.03 and z > mz - 0.02 and not mous)
        if not (mous or side or jaw): continue
        chin = smoothstep(-0.1, -0.17, z) * (1 - smoothstep(0.03, 0.09, abs(x)) * 0.5)
        r = bt * (1 + P["beard_chin"] * chin) * (0.75 if mous else 1.0) * rnd.uniform(0.85, 1.1)
        r *= 1.7
        c = p - n * (r * 0.5) + Vector((0, -0.3 * bt * chin, -bt * P["beard_chin"] * chin * 1.2))
        e = {"t": "BALL", "r": r, "co": tuple(c)}
        (lower if (z < mz - 0.01 and abs(x) < 0.1) else upper).append(e)
    bu = meta_mesh(f"{tag}_Beard", upper, res=0.004, mat=beard_m, parent=head_piv)
    jp = empty(f"{tag}_JawPiv", (0, 0.03, -0.05), parent=head_piv, size=0.02)
    bj = meta_mesh(f"{tag}_BeardJaw", [dict(e, co=tuple(Vector(e["co"]) - Vector((0, 0.03, -0.05)))) for e in lower], res=0.004, mat=beard_m, parent=jp)
    R["jaw"] = jp
    # hair
    hm = hair_mat(f"{tag}_HairMat", P["hair_col"], curly=P["curly"], stripe_scale=90)
    def hairline(p):
        x, y, z = p
        if y < -0.06: base = P["hairline"] - 0.25 * max(0, abs(x) - 0.05) * (1 if not P["curly"] else 0)
        elif y < 0.06: base = P["hairline"] - 0.06 - 0.15 * (y + 0.06) * 0
        else: base = P["hairline"] - 0.13
        return base - (0.04 if abs(x) > 0.12 and y > -0.06 else 0)
    clumps = []
    for d in sph_dirs(1400 if P["curly"] else 700):
        p, n = surf(d)
        if p is None or n.z < -0.35: continue
        if p.z < hairline(p): continue
        if abs(p.x) > 0.13 and -0.05 < p.y < 0.07 and p.z < 0.03: continue   # ears free
        if P["curly"]:
            if p.z < 0.045 and not (p.y > 0.08): continue      # faded sides: top only (fade in skin shader)
            r = rnd.uniform(0.011, 0.016) * (0.8 + 0.4 * smoothstep(0.04, 0.14, p.z))
            clumps.append({"t": "BALL", "r": r, "co": tuple(p + n * (r * 0.2))})
        else:
            top = smoothstep(-0.02, 0.15, p.z)
            pomp = math.exp(-((p.y + 0.1) ** 2) / 0.003) * smoothstep(0.06, 0.13, p.z)
            side = smoothstep(0.06, 0.13, abs(p.x))
            off = 0.004 + 0.028 * top * (1 - 0.7 * side) + 0.045 * pomp
            t = Vector((0, 1, 0.25)) - n * n.dot(Vector((0, 1, 0.25)))
            if t.length < 1e-3: t = Vector((0, 0, -1))
            t.normalize(); b = n.cross(t)
            m3 = Matrix((t, b, n)).transposed()
            wave = 0.006 * math.sin(p.x * 80 + p.y * 20)
            c = p + n * (off * 0.6 + wave)
            clumps.append({"s": (0.055, 0.022, 0.012 + off * 0.45), "co": tuple(c), "rot": tuple(math.degrees(a) for a in m3.to_euler())})
    hair = meta_mesh(f"{tag}_Hair", clumps, res=0.0045, mat=hm, parent=head_piv)
    R["hair"] = hair
    return R

# ------------------------------------------------------------------ body
def build_character(P, M):
    tag = P["tag"]; set_coll(coll(tag))
    skin = skin_mat(f"{tag}_Skin", P["skin"])
    top_m = P["top_mat"]; pants = pbr(f"{tag}_Pants", (0.02, 0.022, 0.03), rough=0.75, sheen=0.1)
    shoe = pbr(f"{tag}_Shoe", (0.09, 0.045, 0.02), rough=0.35, coat=0.3)
    root = empty(f"{tag}_Root", P["root_loc"], size=0.2); root.rotation_euler = (0, 0, math.radians(P["root_rot"]))
    root.scale = (P.get("scale", 1.18),) * 3
    hips = empty(f"{tag}_Hips", (0, 0.08, 0.545), parent=root)
    spine = empty(f"{tag}_Spine", (0, 0, 0), parent=hips)
    # torso
    meta_mesh(f"{tag}_Torso", [
        {"s": (0.22, 0.145, 0.24), "co": (0, 0.03, 0.25)},
        {"s": (0.2, 0.16, 0.14), "co": (0, 0.0, 0.08)},
        {"t": "CAPSULE", "r": 0.09, "len": 0.12, "co": (0, 0.035, 0.39)},
    ], res=0.01, mat=top_m, parent=spine)
    neck = capsule(f"{tag}_Neck", (0, 0.03, 0.42), (0, 0.02, 0.56), 0.052, mat=skin, parent=spine)
    if P["shirt"]:
        # collar flaps + placket + buttons
        for s in (1, -1):
            c = box(f"{tag}_Collar", (0.07, 0.012, 0.05), (s * 0.04, -0.035, 0.475), rot=(-20, s * -25, s * 35), mat=top_m, bevel=0.004, parent=spine)
        box(f"{tag}_Placket", (0.025, 0.006, 0.36), (0, -0.103, 0.24), rot=(-8, 0, 0), mat=top_m, bevel=0.002, parent=spine)
        for i in range(4):
            cyl(f"{tag}_Btn{i}", 0.006, 0.003, (0, -0.108 - 0.004 * (i < 1), 0.38 - i * 0.095), rot=(90, 0, 0), mat=pbr(f"{tag}_BtnMat", (0.12, 0.12, 0.12), rough=0.3), parent=spine, verts=12)
        # V-neck skin
    else:
        torus(f"{tag}_NeckRib", 0.06, 0.016, (0, 0.025, 0.465), rot=(10, 0, 0), mat=top_m, parent=spine)
    neck_piv = empty(f"{tag}_NeckPiv", (0, 0.025, 0.5), parent=spine)
    head_piv = empty(f"{tag}_HeadPiv", (0, -0.01, 0.22), parent=neck_piv, size=0.15)
    head = build_head(P, head_piv, skin)
    R = face_rig(P, head, head_piv, skin, M)
    R.update(root=root, hips=hips, spine=spine, neck=neck_piv, head=head_piv, headmesh=head)
    # arms
    hand_m = skin
    for side, s in (("L", 1), ("R", -1)):
        sh = empty(f"{tag}_Shoulder{side}", (s * 0.225, 0.03, 0.38), parent=spine)
        elbow_p = Vector((s * 0.07, -0.17, -0.22)); wrist_p = Vector((-s * 0.07, -0.27, -0.03))
        capsule(f"{tag}_UpperArm{side}", (0, 0, 0), elbow_p, 0.066, mat=top_m, parent=sh, r2=0.064)
        el = empty(f"{tag}_Elbow{side}", elbow_p, parent=sh)
        capsule(f"{tag}_Forearm{side}", (0, 0, 0), wrist_p, 0.056, mat=top_m, parent=el, r2=0.05)
        wr = empty(f"{tag}_Wrist{side}", wrist_p, parent=el)
        d = wrist_p.normalized(); wr.rotation_euler = d.to_track_quat('-Y', 'Z').to_euler()
        meta_mesh(f"{tag}_Hand{side}", [
            {"s": (0.042, 0.05, 0.019), "co": (0, -0.04, 0)},
            {"t": "CAPSULE", "r": 0.012, "len": 0.025, "co": (s * 0.03, -0.07, -0.008), "rot": (0, 0, 90 - s * 35)},     # thumb
            {"t": "CAPSULE", "r": 0.0115, "len": 0.03, "co": (0.025, -0.1, -0.006), "rot": (0, 0, 90)},
            {"t": "CAPSULE", "r": 0.012, "len": 0.034, "co": (0.008, -0.105, -0.006), "rot": (0, 0, 90)},
            {"t": "CAPSULE", "r": 0.012, "len": 0.032, "co": (-0.009, -0.103, -0.006), "rot": (0, 0, 90)},
            {"t": "CAPSULE", "r": 0.0105, "len": 0.026, "co": (-0.026, -0.095, -0.006), "rot": (0, 0, 90)},
        ], res=0.004, mat=hand_m, parent=wr)
        cuff = cyl(f"{tag}_Cuff{side}", 0.051, 0.03, (0, 0.0, 0), rot=(90, 0, 0), mat=top_m, parent=wr)
        R["shoulder" + side] = sh; R["elbow" + side] = el; R["wrist" + side] = wr
    # legs (static, children of hips)
    for side, s in (("L", 1), ("R", -1)):
        capsule(f"{tag}_Thigh{side}", (s * 0.1, 0.02, 0.02), (s * 0.12, -0.42, 0.02), 0.095, mat=pants, parent=hips, r2=0.078)
        capsule(f"{tag}_Shin{side}", (s * 0.12, -0.44, 0.0), (s * 0.13, -0.48, -0.42), 0.065, mat=pants, parent=hips, r2=0.055)
        sphere(f"{tag}_Shoe{side}", 0.06, (s * 0.13, -0.54, -0.505), scale=(0.85, 1.6, 0.6), mat=shoe, parent=hips)
    # accessories
    if P.get("glasses"):
        gm = pbr(f"{tag}_GlassesMat", (0.01, 0.01, 0.01), rough=0.15, coat=1.0)
        for s in (1, -1):
            w, h, rr = 0.078, 0.052, 0.012; pts = []
            for (qx, qz, a0) in [(w / 2 - rr, h / 2 - rr, 0), (-w / 2 + rr, h / 2 - rr, 90), (-w / 2 + rr, -h / 2 + rr, 180), (w / 2 - rr, -h / 2 + rr, 270)]:
                for k in range(5):
                    a = math.radians(a0 + k * 22.5); pts.append((qx + rr * math.cos(a), 0, qz + rr * math.sin(a)))
            curve_obj(f"{tag}_Rim{s}", pts, bevel=0.0035, loc=(s * 0.064, -0.183, 0.02), mat=gm, closed=True, parent=head_piv)
            curve_obj(f"{tag}_Temple{s}", [(s * 0.103, -0.183, 0.03), (s * 0.15, -0.12, 0.03), (s * 0.158, 0.0, 0.01)], bevel=0.003, mat=gm, parent=head_piv)
            lens = plane(f"{tag}_Lens{s}", 0.074, 0.048, (s * 0.064, -0.183, 0.02), rot=(90, 0, 0), mat=None, parent=head_piv)
        lm = pbr(f"{tag}_LensMat", (0.8, 0.85, 0.9), rough=0.02); lm.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.12
        lm.surface_render_method = 'BLENDED'
        for o in head_piv.children:
            if o.name.startswith(f"{tag}_Lens"): o.data.materials.append(lm)
        curve_obj(f"{tag}_Bridge", [(-0.025, -0.186, 0.03), (0, -0.19, 0.036), (0.025, -0.186, 0.03)], bevel=0.003, mat=gm, parent=head_piv, kind='NURBS')
    if P.get("headphones"):
        hp = M["rubber"]
        torus(f"{tag}_HPBand", 0.188, 0.012, (0, 0.025, 0.035), rot=(90, 0, 0), arc=180, mat=hp, parent=head_piv)
        for s in (1, -1):
            cyl(f"{tag}_HPCup{s}", 0.055, 0.045, (s * 0.178, 0.02, -0.01), rot=(0, 90, 0), mat=hp, parent=head_piv)
            cyl(f"{tag}_HPPad{s}", 0.05, 0.02, (s * 0.158, 0.02, -0.01), rot=(0, 90, 0), mat=pbr(f"{tag}_Pad", (0.03, 0.03, 0.03), rough=0.8), parent=head_piv)
    return R

def build(M, TY, TZ):
    set_coll(coll("Characters"))
    jotha = dict(tag="Jotha", root_loc=(-1.42, 0.15, 0), root_rot=58, skin=(0.2, 0.097, 0.054), lip_col=(0.28, 0.09, 0.07),
                 hair_col=(0.018, 0.010, 0.006), beard_col=(0.016, 0.010, 0.007), beard_t=0.0065, beard_chin=0.6, beard_top=-0.055,
                 face_s=(0.125, 0.11, 0.1), nose_s=(0.025, 0.03, 0.03), brow_w=0.0075, hairline=0.075, curly=False, shirt=True,
                 top_mat=pbr("JothaShirt", (0.012, 0.012, 0.013), rough=0.5, sheen=0.1))
    hez = dict(tag="Hez", root_loc=(1.42, 0.15, 0), root_rot=-58, skin=(0.18, 0.085, 0.048), lip_col=(0.25, 0.08, 0.06),
               hair_col=(0.025, 0.018, 0.014), beard_col=(0.02, 0.015, 0.012), beard_t=0.011, beard_chin=1.6, beard_top=-0.045,
               face_s=(0.13, 0.112, 0.102), nose_s=(0.027, 0.032, 0.033), brow_w=0.008, hairline=0.08, curly=True, shirt=False,
               glasses=True, headphones=True,
               top_mat=knit_mat("HezSweater"))
    for P in (jotha, hez):
        P["root_loc"] = build_studio.LAYOUT[P["tag"]]["loc"]; P["root_rot"] = build_studio.LAYOUT[P["tag"]]["rot"]
    RJ = build_character(jotha, M); RH = build_character(hez, M)
    bpy.context.view_layer.update()
    # mics aimed at mouths
    for R, sgn in ((RJ, -1), (RH, 1)):
        mw = R["mouth"].matrix_world.translation.copy()
        fwd = (R["root"].matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
        side = fwd.cross(Vector((0, 0, 1))).normalized()
        if side.y > 0: side = -side          # offset toward the camera side slightly
        tip = mw + fwd * 0.22 + side * 0.0 + Vector((0, 0, -0.19))
        base = Vector((sgn * 0.12, TY + 0.2, TZ))
        build_set.mic(M, R["root"].name.split("_")[0] + "Mic", base, tip, mw + Vector((0, 0, -0.02)))
    set_coll(None)
    bpy.context.scene["rig"] = {"Jotha": "Jotha", "Hez": "Hez"}
    return RJ, RH

def knit_mat(name):
    m = pbr(name, (0.008, 0.008, 0.009), rough=0.85, sheen=0.1)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord"); w = N.new("ShaderNodeTexWave"); w.bands_direction = 'X'; w.inputs["Scale"].default_value = 90
    w.inputs["Distortion"].default_value = 0.5
    L.new(tc.outputs["Object"], w.inputs["Vector"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.4; L.new(w.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m
