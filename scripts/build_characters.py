"""CapLanthe characters v2 - stylised (Pixar-like) Jotha and Hez, fully scripted.

Head: a clean quad sphere sculpted by analytic shaping + feature bumps, with a real mouth opening, inner
mouth bag, teeth and tongue. Shape keys on every face mesh (head, beard, teeth, brows, lids):
  Half, Open, O, Wide, Smile, BrowUp, BrowFrown, Blink
all driven (non-scripted SUM drivers, safe with auto-run off) by custom properties on <Tag>_Root:
  mouth_half, mouth_open, mouth_o, mouth_wide, smile, brow_up, brow_frown, blink
Hair = tapered sculpted clumps (curves), beards = shells extracted from the head (they inherit the
head's shape keys, so beards move with the jaw), hands = metaball sculpted fingers resting on the table.
Rig = empties (Root > Hips > Spine > Neck > Head, Shoulder > Elbow > Wrist) so it works anywhere."""
import bpy, bmesh, math, random, os
import numpy as np
# "lowpoly" (episode-1 look v3, default): chunky faceted hair blocks, then scripts/lowpoly.py flat-shades/decimates.
STYLE = os.environ.get("CAPLANTHE_STYLE", "lowpoly")
LOW = STYLE == "lowpoly"
from mathutils import Vector, Matrix, Euler, Quaternion
from lib import *
import build_set, build_studio
from legacy_build_characters_v1 import meta_mesh, capsule, knit_mat

PROPS = ["mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"]
KEY2PROP = {"Half": "mouth_half", "Open": "mouth_open", "O": "mouth_o", "Wide": "mouth_wide", "Smile": "smile",
            "BrowUp": "brow_up", "BrowFrown": "brow_frown", "Blink": "blink"}

def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)

def empty(name, loc=(0, 0, 0), parent=None, size=0.05):
    e = bpy.data.objects.new(name, None); link(e); e.empty_display_size = size; e.location = loc
    if parent: e.parent = parent
    return e

def parent_keep(ch, par):
    bpy.context.view_layer.update()
    mw = ch.matrix_world.copy(); ch.parent = par; ch.matrix_world = mw

# ============================================================ materials
def skin_mat(name, P):
    """Skin with colour attributes: 'lip' (lip tint), 'stub' (beard shadow), 'fade' (short fade hair)."""
    col = P["skin"]
    m = pbr(name, col, rough=0.5, sss=0.2, sss_radius=(1.0, 0.35, 0.2), spec=0.4)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    out = None
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 25
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.inputs["Factor"].default_value = 0.06
    mix.inputs["A"].default_value = (*col, 1); L.new(nz.outputs["Color"], mix.inputs["B"]); out = mix.outputs["Result"]
    for attr, c, k in (("lip", P["lip_col"], 0.85), ("stub", P["beard_col"], 0.55), ("fade", P["hair_col"], 0.92)):
        a = N.new("ShaderNodeAttribute"); a.attribute_name = attr; a.attribute_type = 'GEOMETRY'
        mm = N.new("ShaderNodeMath"); mm.operation = 'MULTIPLY'; mm.inputs[1].default_value = k; L.new(a.outputs["Fac"], mm.inputs[0])
        mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; L.new(mm.outputs[0], mx.inputs["Factor"]); L.new(out, mx.inputs["A"])
        mx.inputs["B"].default_value = (*c, 1); out = mx.outputs["Result"]
    L.new(out, b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.04; nz2 = N.new("ShaderNodeTexNoise"); nz2.inputs["Scale"].default_value = 600
    L.new(nz2.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m

def hair_mat(name, col, scale=260, aniso_dir='X', rough=0.42):
    m = pbr(name, col, rough=rough, spec=0.5, coat=0.15)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]
    b.inputs["Coat Roughness"].default_value = 0.35
    tc = N.new("ShaderNodeTexCoord")
    w = N.new("ShaderNodeTexWave"); w.wave_type = 'BANDS'; w.bands_direction = aniso_dir
    w.inputs["Scale"].default_value = scale; w.inputs["Distortion"].default_value = 3; w.inputs["Detail"].default_value = 2
    L.new(tc.outputs["UV"] if False else tc.outputs["Object"], w.inputs["Vector"])
    bump = N.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.25; L.new(w.outputs["Fac"], bump.inputs["Height"]); L.new(bump.outputs["Normal"], b.inputs["Normal"])
    ramp = N.new("ShaderNodeValToRGB"); ramp.color_ramp.elements[0].color = (*[c * 0.6 for c in col], 1); ramp.color_ramp.elements[1].color = (*[min(1, c * 1.5) for c in col], 1)
    L.new(w.outputs["Fac"], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m

def eye_mat(name, R, iris=(0.09, 0.04, 0.012)):
    m = pbr(name, (0.9, 0.88, 0.85), rough=0.25, coat=1.0, sss=0.1)
    N, L = m.node_tree.nodes, m.node_tree.links; b = N["Principled BSDF"]; b.inputs["Coat Roughness"].default_value = 0.02
    tc = N.new("ShaderNodeTexCoord"); sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["Object"], sep.inputs[0])
    vx = N.new("ShaderNodeCombineXYZ"); L.new(sep.outputs["X"], vx.inputs["X"]); L.new(sep.outputs["Z"], vx.inputs["Y"])
    ln = N.new("ShaderNodeVectorMath"); ln.operation = 'LENGTH'; L.new(vx.outputs[0], ln.inputs[0])
    gate = N.new("ShaderNodeMath"); gate.operation = 'GREATER_THAN'; gate.inputs[1].default_value = 0.0; L.new(sep.outputs["Y"], gate.inputs[0])
    div = N.new("ShaderNodeMath"); div.operation = 'DIVIDE'; div.inputs[1].default_value = R; L.new(ln.outputs["Value"], div.inputs[0])
    add = N.new("ShaderNodeMath"); add.operation = 'ADD'; L.new(div.outputs[0], add.inputs[0]); L.new(gate.outputs[0], add.inputs[1])
    ramp = N.new("ShaderNodeValToRGB"); cr = ramp.color_ramp; cr.interpolation = 'EASE'
    cr.elements[0].position = 0.0; cr.elements[0].color = (0.004, 0.003, 0.003, 1); cr.elements[1].position = 1.0; cr.elements[1].color = (0.88, 0.86, 0.82, 1)
    for p, c in [(0.3, (0.004, 0.003, 0.003, 1)), (0.34, (*[x * 0.5 for x in iris], 1)), (0.55, (*[x * 1.7 for x in iris], 1)),
                 (0.63, (*[x * 0.45 for x in iris], 1)), (0.67, (0.8, 0.78, 0.74, 1))]:
        e = cr.elements.new(p); e.color = c
    L.new(add.outputs[0], ramp.inputs["Fac"]); L.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m

# ============================================================ head
class Head:
    """Sculpted quad-sphere head. All coordinates in head space (origin = skull centre, face toward -Y)."""
    U, V = 144, 108
    def __init__(self, P):
        self.P = P; U, V = self.U, self.V
        th = np.linspace(0, math.pi, V + 1)[1:-1]                      # ring polar angles (from +Z)
        ph = np.linspace(0, 2 * math.pi, U, endpoint=False) - math.pi / 2   # segment 0 faces -Y
        T, Pp = np.meshgrid(th, ph, indexing="ij")
        d = np.stack([np.sin(T) * np.cos(Pp), np.sin(T) * np.sin(Pp), np.cos(T)], -1).reshape(-1, 3)
        d = np.vstack([d, [[0, 0, 1], [0, 0, -1]]])
        self.dir = d
        self.co = self.shape(d)

    def shape(self, d):
        P = self.P; dx, dy, dz = d[:, 0], d[:, 1], d[:, 2]
        ax, ay, az = P["head_r"]
        x, y, z = dx * ax, dy * ay, dz * az
        z = np.where(dz > 0, z * (1 + 0.04 * dz), z * P["jaw_len"])
        y = np.where(dy > 0, y * (1.05 + 0.04 * np.clip(dz, 0, 1)), y)
        low = ss(-0.15, -0.95, dz)
        x = x * (1 - P["jaw_narrow"] * low)                              # narrower jaw / chin
        y = np.where(dy > 0, y * (1 - 0.45 * ss(-0.25, -0.9, dz)), y)    # tuck under the jaw toward the neck
        y = np.where(dy < 0, y * (1 - 0.14 * ss(0.35, 1.0, -dy)), y)     # flatter face plane
        p = np.stack([x, y, z], -1)
        nrm = p / np.linalg.norm(p, axis=1, keepdims=True)
        front = ss(0.0, -0.45, dy)
        disp = np.zeros(len(p))
        def g(cx, cz, sx, sz, A, sym=False):
            xx = np.abs(x) if sym else x
            return A * np.exp(-((xx - cx) ** 2 / sx ** 2 + (z - cz) ** 2 / sz ** 2))
        F = P["feat"]
        disp += g(0, F["nose_z"], 0.011, 0.026, F["nose"]) + g(0, F["nose_z"] - 0.022, 0.013, 0.011, F["nose_tip"])
        disp += g(0.014, F["nose_z"] - 0.026, 0.008, 0.007, 0.006, True)                 # nostril wings
        disp += g(0.033, 0.034, 0.028, 0.011, 0.006, True)                               # brow ridge
        disp += g(0.036, 0.012, 0.019, 0.015, -0.011, True)                              # eye sockets
        disp += g(0.056, -0.012, 0.024, 0.02, 0.008, True)                               # cheekbones
        zs = F["mouth_z"]
        disp += g(0, zs + 0.008, 0.024, 0.007, 0.006) + g(0, zs - 0.008, 0.021, 0.007, 0.007)   # lips
        disp += g(0, zs - 0.045, 0.024, 0.017, 0.011) - g(0, zs - 0.022, 0.02, 0.005, 0.002)      # chin, labiomental fold
        disp += g(0, zs + 0.02, 0.007, 0.006, -0.0015)                                  # philtrum
        p = p + nrm * (disp * front)[:, None]
        return p

    def build(self, name, mats):
        P = self.P; U, V = self.U, self.V; co = self.co
        nring = V - 1
        idx = lambda j, i: j * U + (i % U)
        top, bot = nring * U, nring * U + 1
        zs = P["feat"]["mouth_z"]; wm = P["mouth_w"]
        # find mouth ring band: boundary ring j_s whose front-centre z is closest to zs
        zc = np.array([co[idx(j, 0)][2] for j in range(nring)])
        js = int(np.argmin(np.abs(zc - zs)))
        # slit faces: band between ring js and js+1, |x| < wm on the front
        slit = set(i for i in range(-U // 4, U // 4) if abs(co[idx(js, i)][0]) < wm and abs(co[idx(js, i + 1)][0]) < wm)
        bm = bmesh.new(); vs = [bm.verts.new(c) for c in co]; bm.verts.ensure_lookup_table()
        faces = {}
        for j in range(nring - 1):
            for i in range(U):
                if j == js and (i % U if i % U < U // 2 else i % U - U) in slit: continue
                faces[(j, i)] = bm.faces.new((vs[idx(j, i)], vs[idx(j, i + 1)], vs[idx(j + 1, i + 1)], vs[idx(j + 1, i)]))
        for i in range(U):
            bm.faces.new((vs[top], vs[idx(0, i + 1)], vs[idx(0, i)])); bm.faces.new((vs[bot], vs[idx(nring - 1, i)], vs[idx(nring - 1, i + 1)]))
        sl = sorted(slit); i0, i1 = sl[0], sl[-1] + 1
        upper = [vs[idx(js, i)] for i in range(i0, i1 + 1)]; lower = [vs[idx(js + 1, i)] for i in range(i0, i1 + 1)]
        # close lips: bring the two edges together (tiny gap), weld corners
        for a, b in zip(upper[1:-1], lower[1:-1]):
            mid = (a.co + b.co) / 2; a.co = mid + Vector((0, 0, 0.0004)); b.co = mid - Vector((0, 0, 0.0004))
        for a, b in ((upper[0], lower[0]), (upper[-1], lower[-1])):
            a.co = (a.co + b.co) / 2
        bmesh.ops.weld_verts(bm, targetmap={lower[0]: upper[0], lower[-1]: upper[-1]})
        bm.verts.ensure_lookup_table()
        # mouth bag: loop = upper (L->R) + lower interior (R->L)
        loop = upper + list(reversed(lower[1:-1]))
        cen = sum((v.co for v in loop), Vector()) / len(loop)
        rings = [loop]
        for depth, sc in ((0.01, 0.92), (0.028, 0.75), (0.045, 0.45)):
            r = []
            for v in loop:
                off = v.co - cen
                r.append(bm.verts.new(cen + Vector((off.x * sc, depth, off.z * sc * 2.2 + (0.006 if off.z > 0 else -0.006) * (depth > 0.01)))))
            rings.append(r)
        bag_faces = []
        for a, b in zip(rings[:-1], rings[1:]):
            n = len(a)
            for k in range(n): bag_faces.append(bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k])))
        cv = bm.verts.new(cen + Vector((0, 0.05, 0)))
        last = rings[-1]
        for k in range(len(last)): bag_faces.append(bm.faces.new((last[k], last[(k + 1) % len(last)], cv)))
        for f in bag_faces: f.material_index = 1
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
        for m in mats: me.materials.append(m)
        o = obj(name, me); smooth(o)
        self.obj = o; self.js = js; self.mouth_c = cen.copy()
        return o

    # ---- per-vertex data ----
    def coords(self, o=None):
        o = o or self.obj; c = np.empty(len(o.data.vertices) * 3); o.data.vertices.foreach_get("co", c); return c.reshape(-1, 3)

    def add_shape_keys(self, o, jaw_w_fn):
        """Generic shape keys from vertex positions (head-space)."""
        P = self.P; c = self.coords(o); x, y, z = c[:, 0], c[:, 1], c[:, 2]
        mc = self.mouth_c; wm = P["mouth_w"]
        o.shape_key_add(name="Basis", from_mix=False)
        hinge = Vector((0, 0.025, -0.02))
        w = jaw_w_fn(c)
        def jaw(angle):
            a = math.radians(angle); ca, sa = math.cos(a), math.sin(a)
            yy, zz = y - hinge.y, z - hinge.z
            ny, nz = yy * ca - zz * sa, yy * sa + zz * ca      # rotate about X (positive = jaw down for front points)
            out = c.copy(); out[:, 1] = c[:, 1] + (ny + hinge.y - c[:, 1]) * w; out[:, 2] = c[:, 2] + (nz + hinge.z - c[:, 2]) * w
            return out
        dm = np.sqrt(((x - mc.x) / 0.05) ** 2 + ((z - mc.z) / 0.04) ** 2)
        near = np.exp(-dm ** 2 * 2.0) * ss(0.02, -0.06, y - mc.y + 0.02)
        def key(name, arr):
            k = o.shape_key_add(name=name, from_mix=False); k.data.foreach_set("co", arr.ravel()); k.slider_max = 1.0
        h = jaw(P["jaw_half"]); h[:, 2] += 0.0015 * near * (z > mc.z); key("Half", h)
        op = jaw(P["jaw_open"]); op[:, 2] += 0.003 * near * (z > mc.z); key("Open", op)
        O = jaw(P["jaw_open"] * 0.55); O[:, 0] = mc.x + (O[:, 0] - mc.x) * (1 - 0.38 * near); O[:, 1] -= 0.006 * near; key("O", O)
        W = c.copy(); W[:, 0] = mc.x + (x - mc.x) * (1 + 0.16 * near); W[:, 1] += 0.002 * near * (np.abs(x) > wm * 0.6); key("Wide", W)
        S = c.copy()
        for sgn in (-1, 1):
            cr = np.exp(-(((x - sgn * wm) / 0.022) ** 2 + ((z - mc.z) / 0.02) ** 2)) * ss(0.03, -0.06, y)
            S[:, 0] += sgn * 0.005 * cr; S[:, 2] += 0.008 * cr; S[:, 1] += 0.004 * cr
            ch = np.exp(-(((x - sgn * 0.052) / 0.025) ** 2 + ((z - (mc.z + 0.03)) / 0.02) ** 2)) * ss(0.02, -0.06, y)
            S[:, 2] += 0.004 * ch; S[:, 1] -= 0.002 * ch
        key("Smile", S)
        brow = np.exp(-((np.abs(x) - 0.033) ** 2 / 0.03 ** 2 + (z - 0.04) ** 2 / 0.018 ** 2)) * ss(0.0, -0.08, y)
        B = c.copy(); B[:, 2] += 0.006 * brow; key("BrowUp", B)
        Fr = c.copy(); inner = np.exp(-((np.abs(x) - 0.015) ** 2 / 0.015 ** 2 + (z - 0.035) ** 2 / 0.015 ** 2)) * ss(0.0, -0.08, y)
        Fr[:, 2] -= 0.004 * inner; Fr[:, 0] *= (1 - 0.08 * inner); key("BrowFrown", Fr)

    def jaw_weights(self, c):
        """Lower-jaw influence for head-space coords c (works for head, beard, teeth...)."""
        x, y, z = c[:, 0], c[:, 1], c[:, 2]; mc = self.mouth_c; wm = self.P["mouth_w"]
        below = z < mc.z - 0.0002
        ell = np.sqrt(np.clip(1 - (x / (wm * 1.05)) ** 2, 0, 1))
        zt = ss(mc.z - 0.003, mc.z - 0.035, z)
        w = np.where(below, np.maximum(ell * ss(mc.z + 0.002, mc.z - 0.0008, z), zt), 0.0)
        w *= 1 - ss(-0.01, 0.06, y)                    # fade out toward the back of the jaw
        return np.clip(w, 0, 1)

def color_attr(o, name, vals):
    a = o.data.color_attributes.new(name, 'FLOAT_COLOR', 'POINT')
    v = np.repeat(np.clip(vals, 0, 1)[:, None], 4, 1); v[:, 3] = 1; a.data.foreach_set("color", v.ravel())

def extract(src, name, keep_mask, mat, thick, parent, subsurf_lv=1, offset_out=0.0):
    """Copy src (keeps shape keys), delete verts not in keep_mask, solidify outward."""
    o = src.copy(); o.data = src.data.copy(); o.name = name; o.data.name = name; link(o)
    for m in list(o.modifiers): o.modifiers.remove(m)
    bm = bmesh.new(); bm.from_mesh(o.data); bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.where(~keep_mask)[0]], context='VERTS')
    bm.to_mesh(o.data); bm.free()
    o.data.materials.clear(); o.data.materials.append(mat)
    for p in o.data.polygons: p.material_index = 0
    s = o.modifiers.new("sol", "SOLIDIFY"); s.thickness = thick; s.offset = 1.0; s.use_even_offset = True; s.use_rim = True
    if subsurf_lv: subsurf(o, subsurf_lv)
    o.parent = parent
    return o

LOWCLUMP = dict(res=3, bevel_res=1) if LOW else {}

def hair_clump(name, pts, radii, mat, parent, res=6, bevel_res=4):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; cu.bevel_mode = 'ROUND'; cu.bevel_depth = 1.0; cu.bevel_resolution = bevel_res
    cu.resolution_u = res; cu.use_fill_caps = True
    sp = cu.splines.new('NURBS'); sp.points.add(len(pts) - 1); sp.use_endpoint_u = True; sp.order_u = 3
    for p, c, r in zip(sp.points, pts, radii): p.co = (c[0], c[1], c[2], 1); p.radius = r
    o = bpy.data.objects.new(name, cu); link(o); cu.materials.append(mat); o.parent = parent
    return o

def merge_curves_to_mesh(objs, name, parent):
    """Convert many curve objects into one mesh (fewer objects -> faster to load/render)."""
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in objs:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)); me.transform(o.matrix_basis)
        bm.from_mesh(me); bpy.data.meshes.remove(me)
    mat = objs[0].data.materials[0]
    for o in objs: bpy.data.objects.remove(o)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = obj(name, me, parent=parent); smooth(o); return o

# ============================================================ character
def ik2(S, W, a, b, pole):
    d = W - S; L = min(d.length, a + b - 1e-4); dn = d.normalized()
    x = (a * a - b * b + L * L) / (2 * L); h = math.sqrt(max(0, a * a - x * x))
    pv = (pole - dn * pole.dot(dn)).normalized()
    return S + dn * x + pv * h

def build_character(P, M):
    tag = P["tag"]; set_coll(coll(tag)); rnd = random.Random(P["seed"])
    if LOW:   # facets need a little value range to read on dark hair
        P = dict(P, hair_col=tuple(c * 1.25 for c in P["hair_col"]), beard_col=tuple(c * 1.3 for c in P["beard_col"]),
                 skin=tuple(c * 0.72 for c in P["skin"]))
    skin = skin_mat(f"{tag}_Skin", P); inner = pbr(f"{tag}_MouthInner", (0.12, 0.025, 0.025), rough=0.6)
    hairm = hair_mat(f"{tag}_Hair", P["hair_col"]); beardm = hair_mat(f"{tag}_Beard", P["beard_col"], scale=900, aniso_dir='Z', rough=0.55)
    top_m = P["top_mat"]; pants = pbr(f"{tag}_Pants", (0.02, 0.022, 0.03), rough=0.75)
    shoe = pbr(f"{tag}_Shoe", (0.06, 0.035, 0.02), rough=0.35, coat=0.3)
    root = empty(f"{tag}_Root", (0, 0, 0), size=0.25)
    for pr in PROPS: root[pr] = 0.0
    hips = empty(f"{tag}_Hips", (0, 0.06, 0.6), parent=root)
    spine = empty(f"{tag}_Spine", (0, 0, 0), parent=hips); spine["rx0"] = math.radians(P["lean0"]); spine.rotation_euler.x = spine["rx0"]
    # ---- torso (built in spine space)
    meta_mesh(f"{tag}_Torso", [
        {"s": (0.16, 0.115, 0.1), "co": (0, 0.03, 0.05)},
        {"s": (0.16, 0.118, 0.13), "co": (0, 0.01, 0.17)},
        {"s": (0.18, 0.115, 0.14), "co": (0, 0.015, 0.31)},
        {"t": "CAPSULE", "r": 0.07, "len": 0.13, "co": (0, 0.03, 0.42)},
        {"t": "BALL", "r": 0.06, "co": (0, 0.04, 0.46)},
    ], res=0.007, mat=top_m, parent=spine)
    capsule(f"{tag}_Neck", (0, 0.035, 0.43), (0, 0.025, 0.58), 0.047, mat=skin, parent=spine, r2=0.043)
    neck = empty(f"{tag}_NeckPiv", (0, 0.03, 0.53), parent=spine)
    headp = empty(f"{tag}_HeadPiv", (0, -0.01, 0.13), parent=neck, size=0.15)
    # ---- head
    Hd = Head(P); head = Hd.build(f"{tag}_Head", [skin, inner]); head.parent = headp
    c = Hd.coords(); x, y, z = c[:, 0], c[:, 1], c[:, 2]; mc = Hd.mouth_c; wm = P["mouth_w"]
    lipd = np.sqrt((x / (wm * 1.15)) ** 2 + ((z - mc.z) / 0.014) ** 2)
    lip = ss(1.1, 0.75, lipd) * (y < mc.y + 0.01)
    color_attr(head, "lip", lip)
    bz = P["beard_zone"]
    def beard_mask(c, grow=0.0):
        x, y, z = c[:, 0], c[:, 1], c[:, 2]
        ax_ = np.abs(x)
        line = bz["cheek"] + (bz["side_top"] - bz["cheek"]) * ss(0.045, 0.085, ax_) - 0.012 * ss(0.045, 0.02, ax_) + grow
        jaw = (z < line) & (y < bz["back"]) & (z > -0.3)
        side = np.zeros(len(x), bool)
        mous = (np.abs(x) < wm * 1.25) & (z > mc.z + 0.004) & (z < mc.z + 0.02 + grow) & (y < -0.05)
        lips = np.sqrt((x / (wm * 1.05)) ** 2 + ((z - mc.z) / 0.0105) ** 2) < 1.0
        neck_cut = (z < -0.13) & (y > 0.0)
        m = (jaw | side | mous) & ~lips & ~neck_cut
        return m
    bm_mask = beard_mask(c)
    stub = np.clip(beard_mask(c, 0.006).astype(float) * 0.6 + bm_mask * 0.4, 0, 1) * (1 - lip)
    color_attr(head, "stub", stub)
    fade = np.zeros(len(c))
    if P["fade"]:
        fade = ss(-0.01, 0.05, z) * (1 - ss(-0.06, -0.09, y)) * (1 - ss(0.07, 0.03, np.abs(x)) * ss(-0.03, -0.07, y))
        fade *= ~(np.abs(x) > 0.088) | (z > 0.0) | (y > 0.03)
    color_attr(head, "fade", np.clip(fade, 0, 1) * 0.85)
    Hd.add_shape_keys(head, Hd.jaw_weights)
    subsurf(head, 1)
    # beard / moustache shell (inherits shape keys)
    if bm_mask.sum() > 50:
        beard = extract(head, f"{tag}_Beard", bm_mask, beardm, P["beard_t"], headp, subsurf_lv=1)
        # fuller chin for Hez via displace along normals on the chin verts
        if P["beard_chin"] > 0:
            vg = beard.vertex_groups.new(name="chin")
            bc = Hd.coords(beard)
            for i, (bx, by, bzv) in enumerate(bc):
                wgt = float(ss(mc.z - 0.02, mc.z - 0.07, bzv) * (1 - ss(0.02, 0.07, abs(bx))))
                if wgt > 0.01: vg.add([i], wgt, 'REPLACE')
            dsp = beard.modifiers.new("chin", "DISPLACE"); dsp.vertex_group = "chin"; dsp.strength = P["beard_chin"]; dsp.mid_level = 0.0
            beard.modifiers.move(len(beard.modifiers) - 1, 0)
    # scalp shell under hair
    hl = P["hairline"]
    scalp_mask = (z > hl - 0.02 * ss(-0.05, 0.08, y) * 0 - np.where(y > 0.0, 0.1 * ss(0.0, 0.1, y), 0) - np.where(np.abs(x) > 0.08, 0.035, 0)) & ~((np.abs(x) > 0.088) & (z < 0.02) & (y > -0.05) & (y < 0.04))
    if not P["fade"]: extract(head, f"{tag}_Scalp", scalp_mask, hairm, 0.004, headp, subsurf_lv=1)
    # ---- eyes, lids, brows
    eye_r = P["eye_r"]; eyem = eye_mat(f"{tag}_Eye", eye_r, P["iris"])
    lidm = skin; lash = pbr(f"{tag}_Lash", (0.01, 0.008, 0.007), rough=0.5)
    R = {}
    for side, sx in (("L", 1), ("R", -1)):
        ex, ez = sx * P["eye_x"], P["eye_z"]
        ok, loc, nor, _ = head.ray_cast(Vector((ex, -0.5, ez)), Vector((0, 1, 0)))
        ey = (loc.y if ok else -0.09) + eye_r * 0.55
        piv = empty(f"{tag}_EyePiv{side}", (ex, ey, ez), parent=headp, size=0.02)
        sphere(f"{tag}_Eye{side}", eye_r, (0, 0, 0), mat=eyem, parent=piv, seg=48, rings=24)
        R["eye" + side] = piv
        for lid, zsign, open_a, close_a in (("Up", 1, -26, 14), ("Lo", -1, 32, 10)):
            rl = eye_r * 1.1
            bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=rl)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z * zsign < -0.0005 or v.co.y > rl * 0.5], context='VERTS')
            me = bpy.data.meshes.new(f"{tag}_Lid{lid}{side}"); bm.to_mesh(me); bm.free()
            me.materials.append(lidm); me.materials.append(lash)
            lo = obj(f"{tag}_Lid{lid}{side}", me, (ex, ey, ez), parent=headp); smooth(lo)
            for poly in me.polygons:
                cz = sum(me.vertices[v].co.z for v in poly.vertices) / len(poly.vertices)
                if abs(cz) < rl * 0.12: poly.material_index = 1          # lash line along the lid edge
            def rot(a):
                ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
                return [(v.co.x, v.co.y * ca - v.co.z * sa, v.co.y * sa + v.co.z * ca) for v in me.vertices]
            base = rot(open_a); clo = rot(close_a)
            for v, p in zip(me.vertices, base): v.co = p
            lo.shape_key_add(name="Basis"); k = lo.shape_key_add(name="Blink")
            for d_, p in zip(k.data, clo): d_.co = p
            sol = lo.modifiers.new("sol", "SOLIDIFY"); sol.thickness = 0.0025; sol.offset = 1
        # brow: tapered clump following the brow ridge
        pts, rad = [], []
        for t in np.linspace(0, 1, 6):
            bx = sx * (P["eye_x"] - 0.022 + 0.05 * t); bzz = ez + 0.026 + 0.008 * math.sin(math.pi * (0.2 + 0.8 * t)) - 0.004 * t
            ok, loc, nor, _ = head.ray_cast(Vector((bx, -0.5, bzz)), Vector((0, 1, 0)))
            pts.append(loc - Vector((0, 0.0015, 0)) if ok else Vector((bx, -0.09, bzz))); rad.append(P["brow_w"] * (1.5 if LOW else 1.0) * (1.0 - 0.6 * t ** 1.5))
        br = hair_clump(f"{tag}_BrowC{side}", pts, rad, hairm, headp, res=8)
        br.scale = (1, 0.55, 0.65); br.location = (0, -0.0005, 0)
        bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
        bme = bpy.data.meshes.new_from_object(br.evaluated_get(dg)); bme.transform(Matrix.Diagonal((1, 0.55, 0.65, 1)))
        # scale about the brow's own centre so it stays on the face
        cc = sum(pts, Vector()) / len(pts)
        bme.transform(Matrix.Translation(cc - Vector((cc.x, cc.y * 0.55, cc.z * 0.65))))
        bpy.data.objects.remove(br)
        bro = obj(f"{tag}_Brow{side}", bme, parent=headp); smooth(bro)
        bro.shape_key_add(name="Basis"); kb = bro.shape_key_add(name="BrowUp"); kf = bro.shape_key_add(name="BrowFrown")
        for i, v in enumerate(bme.vertices):
            kb.data[i].co = v.co + Vector((0, 0, 0.007 + 0.002 * (abs(v.co.x) - P["eye_x"]) / 0.03))
            inn = max(0.0, 1 - (abs(v.co.x) - (P["eye_x"] - 0.022)) / 0.05)
            kf.data[i].co = v.co + Vector((-sx * 0.002 * inn, 0, -0.005 * inn))
        R["brow" + side] = bro
    # ---- teeth + tongue (upper static, lower follows jaw)
    teeth = pbr(f"{tag}_Teeth", (0.85, 0.82, 0.74), rough=0.25, sss=0.1)
    tongue = pbr(f"{tag}_Tongue", (0.45, 0.1, 0.1), rough=0.4, sss=0.3)
    for nm, dz, m in (("TeethUp", 0.0045, teeth), ("TeethLo", -0.0055, teeth), ("Tongue", -0.009, tongue)):
        bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=12, radius=1)
        for v in bm.verts:
            a = v.co.x
            if nm == "Tongue": v.co = Vector((v.co.x * wm * 0.8, v.co.y * 0.022 + 0.022, v.co.z * 0.006))
            else: v.co = Vector((v.co.x * wm * 0.92, v.co.y * 0.006 + 0.011 + 0.012 * v.co.x ** 2, v.co.z * 0.0042))
            v.co += Vector((mc.x, mc.y, mc.z + dz))
        me = bpy.data.meshes.new(f"{tag}_{nm}"); bm.to_mesh(me); bm.free(); me.materials.append(m)
        t = obj(f"{tag}_{nm}", me, parent=headp); smooth(t)
        jw = (lambda cc: np.zeros(len(cc))) if nm == "TeethUp" else (lambda cc: np.ones(len(cc)))
        Hd.add_shape_keys(t, jw)
    # ---- ears
    for sx in (1, -1):
        e = sphere(f"{tag}_Ear{sx}", 1.0, (sx * (P["head_r"][0] - 0.004), 0.012, -0.012), scale=(0.011, 0.022, 0.03), rot=(0, sx * -12, sx * 18), mat=skin, parent=headp)
        sphere(f"{tag}_EarIn{sx}", 1.0, (sx * (P["head_r"][0] + 0.004), 0.012, -0.012), scale=(0.004, 0.015, 0.021), rot=(0, sx * -12, sx * 18), mat=pbr(f"{tag}_EarInM", tuple(v * 0.6 for v in P["skin"]), rough=0.6), parent=headp)
    # ---- hair
    build_hair(P, Hd, head, headp, hairm, rnd)
    mp = empty(f"{tag}_MouthPiv", tuple(mc), parent=headp, size=0.02)
    R.update(root=root, hips=hips, spine=spine, neck=neck, head=headp, headmesh=head, mouth=mp)
    # ---- arms + hands (rest pose solved by IK to rest on the table)
    bpy.context.view_layer.update()
    for side, s in (("L", 1), ("R", -1)):
        sh = empty(f"{tag}_Shoulder{side}", (s * 0.19, 0.03, 0.43), parent=spine)
        bpy.context.view_layer.update()
        S = sh.matrix_world.translation.copy()
        W = Vector((s * P["hand_x"], -P["hand_fwd"], build_studio.TABLE_H + 0.03))
        a, b = 0.29, 0.26
        E = ik2(S, W, a, b, Vector((s * 0.6, 0.3, -1.0)))
        # orient shoulder empty: -Y along the upper arm
        sh_rot = (E - S).to_track_quat('-Y', 'Z')
        mw = Matrix.Translation(S) @ sh_rot.to_matrix().to_4x4()
        sh.matrix_world = mw; bpy.context.view_layer.update()
        el = empty(f"{tag}_Elbow{side}"); el.matrix_world = Matrix.Translation(E) @ (W - E).to_track_quat('-Y', 'Z').to_matrix().to_4x4()
        parent_keep(el, sh)
        fwd_h = Vector((W.x * 0.0 - s * 0.25, -1.0, 0)).normalized()          # hands point forward, slightly inward
        wr = empty(f"{tag}_Wrist{side}"); wr.matrix_world = Matrix.Translation(W) @ fwd_h.to_track_quat('-Y', 'Z').to_matrix().to_4x4()
        parent_keep(wr, el); wr["r0"] = list(wr.rotation_euler)
        sl_r = P["sleeve_r"]
        ua = capsule(f"{tag}_UpperArm{side}", S, E, sl_r, mat=top_m, r2=sl_r * 0.88); parent_keep(ua, sh)
        sphere(f"{tag}_ElbowBall{side}", sl_r * 0.9, E, mat=top_m, parent=None); parent_keep(bpy.data.objects[f"{tag}_ElbowBall{side}"], el)
        fa = capsule(f"{tag}_Forearm{side}", E, W + (E - W).normalized() * 0.02, sl_r * 0.85, mat=top_m, r2=sl_r * 0.72); parent_keep(fa, el)
        cuff = cyl(f"{tag}_Cuff{side}", sl_r * 0.78, 0.035, (0, 0, 0), mat=top_m); cuff.matrix_world = Matrix.Translation(W + (E - W).normalized() * 0.03) @ (W - E).to_track_quat('Z', 'Y').to_matrix().to_4x4(); parent_keep(cuff, el)
        if P.get("watch") and side == "L":
            wt = torus(f"{tag}_WatchBand", sl_r * 0.62, 0.006, (0, 0, 0), mat=pbr(f"{tag}_WatchM", (0.02, 0.02, 0.02), rough=0.4))
            wt.matrix_world = Matrix.Translation(W + (E - W).normalized() * 0.005) @ (W - E).to_track_quat('Z', 'Y').to_matrix().to_4x4(); parent_keep(wt, el)
        hand = build_hand(f"{tag}_Hand{side}", s, skin)
        hand.parent = wr; hand.matrix_parent_inverse = Matrix.Identity(4); hand.location = (0, 0, 0)
        R["shoulder" + side] = sh; R["elbow" + side] = el; R["wrist" + side] = wr
    # ---- legs
    for side, s in (("L", 1), ("R", -1)):
        capsule(f"{tag}_Thigh{side}", (s * 0.09, 0.02, 0.02), (s * 0.11, -0.4, 0.03), 0.085, mat=pants, parent=hips, r2=0.07)
        capsule(f"{tag}_Shin{side}", (s * 0.11, -0.42, 0.01), (s * 0.12, -0.46, -0.5), 0.06, mat=pants, parent=hips, r2=0.05)
        sphere(f"{tag}_Shoe{side}", 0.055, (s * 0.12, -0.52, -0.56), scale=(0.85, 1.7, 0.6), mat=shoe, parent=hips)
    # ---- clothing details
    if P["shirt"]:
        for s in (1, -1):
            box(f"{tag}_Collar{s}", (0.065, 0.006, 0.045), (s * 0.038, -0.04, 0.475), rot=(-25, s * -20, s * 32), mat=top_m, bevel=0.003, parent=spine)
        torus(f"{tag}_CollarBand", 0.05, 0.008, (0, 0.03, 0.455), rot=(12, 0, 0), mat=top_m, parent=spine)
        box(f"{tag}_Placket", (0.022, 0.006, 0.34), (0, -0.112, 0.24), rot=(-6, 0, 0), mat=top_m, bevel=0.002, parent=spine)
        bm_ = pbr(f"{tag}_Btn", (0.05, 0.05, 0.05), rough=0.3)
        for i in range(4): cyl(f"{tag}_Btn{i}", 0.0055, 0.003, (0, -0.117, 0.38 - i * 0.09), rot=(84, 0, 0), mat=bm_, parent=spine, verts=12)
        box(f"{tag}_Pocket", (0.075, 0.005, 0.08), (0.08, -0.118, 0.33), rot=(-8, 0, 0), mat=top_m, bevel=0.002, parent=spine)
    else:
        torus(f"{tag}_NeckRib", 0.055, 0.013, (0, 0.03, 0.455), rot=(12, 0, 0), mat=top_m, parent=spine)
    if P.get("glasses"): build_glasses(P, headp, head)
    if P.get("headphones"): build_headphones(P, headp, M)
    # place the whole character
    root.location = P["root_loc"]; root.rotation_euler = (0, 0, math.radians(P["root_rot"]))
    # drivers: shape keys <- root custom props
    for o in bpy.data.objects:
        if o.name.startswith(tag + "_") and o.type == 'MESH' and o.data.shape_keys:
            for kb in o.data.shape_keys.key_blocks[1:]:
                pr = KEY2PROP.get(kb.name)
                if not pr: continue
                fc = kb.driver_add("value"); d = fc.driver; d.type = 'SUM'
                v = d.variables.new(); v.name = "v"; v.type = 'SINGLE_PROP'; v.targets[0].id = root; v.targets[0].data_path = f'["{pr}"]'
    return R

def build_hand(name, s, skin):
    """Hand in wrist space: fingers along -Y, palm down (-Z), thumb toward the body midline (-s * X)."""
    th = -s
    E = [{"s": (0.04, 0.046, 0.014), "co": (0, -0.045, 0.0)}, {"s": (0.032, 0.03, 0.016), "co": (0, -0.012, 0.002)}]
    fingers = [(0.024, 0.032, 0.0092), (0.008, 0.036, 0.0095), (-0.008, 0.034, 0.0092), (-0.023, 0.027, 0.0082)]
    for fx, flen, fr in fingers:
        fx = fx * (-th)                            # index finger next to the thumb
        p = Vector((fx, -0.082, -0.002)); ang = 0.0
        for k, (ln, bend) in enumerate(((flen, 8), (flen * 0.7, 22), (flen * 0.6, 18))):
            ang += bend; d = Vector((0, -math.cos(math.radians(ang)), -math.sin(math.radians(ang))))
            q = p + d * ln
            mid = (p + q) / 2
            rot = d.to_track_quat('X', 'Z').to_euler()
            E.append({"t": "CAPSULE", "r": fr * (1 - 0.1 * k), "len": ln / 2, "co": tuple(mid), "rot": tuple(math.degrees(a) for a in rot), "stiff": 2.5})
            p = q
    p = Vector((th * 0.028, -0.03, -0.006)); ang = 0
    for k, (ln, d) in enumerate(((0.03, Vector((th * 0.45, -0.85, -0.2))), (0.026, Vector((th * 0.2, -0.95, -0.2))))):
        d = d.normalized(); q = p + d * ln
        E.append({"t": "CAPSULE", "r": 0.011 - 0.001 * k, "len": ln / 2, "co": tuple((p + q) / 2), "rot": tuple(math.degrees(a) for a in d.to_track_quat('X', 'Z').to_euler()), "stiff": 2.5})
        p = q
    h = meta_mesh(name, E, res=0.0028, mat=skin)
    return h

def build_hair(P, Hd, head, headp, hairm, rnd):
    tag = P["tag"]; clumps = []
    def surf(d):
        d = Vector(d).normalized(); ok, loc, nor, _ = head.ray_cast(d * 0.5, -d)
        return (loc, nor) if ok else (d * 0.1, d)
    def sdir(az, el):          # az: 0 = front (-Y), +90 = left (+X); el: elevation from horizontal
        a, e = math.radians(az), math.radians(el)
        return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    if P["hair_style"] == "swept":
        n = 0
        for layer, (el0, cnt, lift) in enumerate(((50, 15, 1.1), (60, 13, 1.2), (70, 9, 1.15), (82, 5, 1.1))):
            if LOW: cnt = max(3, int(cnt * 0.6))
            for k in range(cnt):
                az0 = -78 + 156 * (k + 0.5) / cnt + rnd.uniform(-4, 4)
                pts, rad = [], []
                D0 = sdir(az0, el0); Dm = sdir(az0 * 0.55, 84); De = sdir(180 - az0 * 0.55, P["hair_back_el"])
                for t in np.linspace(0, 1, 9):
                    d = D0.lerp(Dm, t / 0.4) if t < 0.4 else Dm.lerp(De, (t - 0.4) / 0.6)
                    p, nrm = surf(d)
                    vol = P["hair_vol"] * lift * (0.35 + 0.65 * math.sin(math.pi * min(1, t * 1.15)) ** 0.7)
                    if t < 0.2: vol = -0.004 + (vol * 1.5 + 0.004) * (t / 0.2) ** 0.6   # rooted in the scalp, then lifts (pompadour)
                    az = az0 * (1 - t)
                    side = Vector((math.cos(math.radians(az)), math.sin(math.radians(az)), 0))
                    q = p + nrm * vol + side * P["hair_wave"] * math.sin(t * 9 + k * 1.3 + layer)
                    if t > 0.85: q += Vector((0, 0.01, 0.006)) * (t - 0.85) / 0.15
                    pts.append(q); rad.append(P["hair_r"] * (1.75 if LOW else 1) * (0.55 + 0.6 * math.sin(math.pi * min(1, t * 1.25 + 0.1))) * (1 - 0.65 * max(0, t - 0.75) / 0.25) * (min(1, 0.3 + t * 2.5) if LOW else 1))
                clumps.append(hair_clump(f"{tag}_HC{n}", pts[::2] if LOW else pts, rad[::2] if LOW else rad, hairm, headp, **LOWCLUMP)); n += 1
        # side sweeps over the ears + nape locks
        for sx in (1, -1):
            for k in (range(0, 6, 2) if LOW else range(6)):
                el = 26 + k * 6; pts, rad = [], []
                for t in np.linspace(0, 1, 7):
                    az = sx * (80 + 85 * t); e = el - 25 * t
                    p, nrm = surf(sdir(az, e)); q = p + nrm * (0.012 + 0.012 * math.sin(math.pi * t)) + Vector((0, 0, 0.004 * math.sin(t * 7 + k)))
                    pts.append(q); rad.append(P["hair_r"] * (1.5 if LOW else 0.8) * (1 - 0.6 * t))
                clumps.append(hair_clump(f"{tag}_HS{sx}{k}", pts, rad, hairm, headp, **LOWCLUMP))
        for k in (range(0, 9, 2) if LOW else range(9)):
            az = 180 + (k - 4) * 14; pts, rad = [], []
            for t in np.linspace(0, 1, 6):
                p, nrm = surf(sdir(az, 10 - 40 * t)); pts.append(p + nrm * (0.014 + 0.01 * t) + Vector((0, 0.01 * t, 0))); rad.append(P["hair_r"] * (1.4 if LOW else 0.75) * (1 - 0.7 * t))
            clumps.append(hair_clump(f"{tag}_HN{k}", pts, rad, hairm, headp, **LOWCLUMP))
    elif LOW:   # chunky faceted curls: squashed low-poly icospheres packed over the scalp
        bm = bmesh.new(); ga = math.pi * (3 - math.sqrt(5))
        for i in range(520):
            zz = 1 - 2 * (i + 0.5) / 520; r = math.sqrt(1 - zz * zz); a = ga * i
            p, nrm = surf(Vector((r * math.cos(a), r * math.sin(a), zz)))
            if p.z < P["hairline"] - 0.005 * (p.y > -0.05) or (p.y > 0.06 and p.z < 0.05) or (abs(p.x) > 0.07 and p.z < 0.06): continue
            if rnd.random() > 0.8: continue
            top = ss(0.03, 0.11, p.z)
            rr = (0.0085 + 0.007 * top) * rnd.uniform(0.85, 1.2)
            m = (Matrix.Translation(p + nrm * rr * 0.55) @ nrm.to_track_quat('Z', 'Y').to_matrix().to_4x4()
                 @ Matrix.Rotation(rnd.uniform(0, 6.3), 4, 'Z') @ Matrix.Diagonal((rr, rr * 0.85, rr * (0.75 + 0.5 * top), 1)))
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0, matrix=m)
        me = bpy.data.meshes.new(f"{tag}_HairClumps"); bm.to_mesh(me); bm.free(); me.materials.append(hairm)
        obj(f"{tag}_HairClumps", me, parent=headp); return
    else:   # short twists on top, fade on the sides (fade painted in the skin shader)
        n = 0; ga = math.pi * (3 - math.sqrt(5))
        for i in range(900):
            zz = 1 - 2 * (i + 0.5) / 900; r = math.sqrt(1 - zz * zz); a = ga * i
            d = Vector((r * math.cos(a), r * math.sin(a), zz))
            p, nrm = surf(d)
            if p.z < P["hairline"] - 0.005 * (p.y > -0.05) or (p.y > 0.06 and p.z < 0.05) or (abs(p.x) > 0.07 and p.z < 0.06): continue
            if rnd.random() > 0.85: continue
            top = ss(0.03, 0.11, p.z)
            L = (0.011 + 0.014 * top) * rnd.uniform(0.8, 1.2)
            up = (nrm + Vector((0, -0.35, 0.25))).normalized()
            curl = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), 0)).normalized() * 0.004
            pts = [p - nrm * 0.002, p + up * L * 0.4 + curl, p + up * L * 0.75 - curl, p + up * L + Vector((0, -0.004, 0))]
            rad = [0.0085, 0.0075, 0.005, 0.0016]
            clumps.append(hair_clump(f"{tag}_HT{n}", pts, rad, hairm, headp, res=4, bevel_res=2)); n += 1
    merge_curves_to_mesh(clumps, f"{tag}_HairClumps", headp)

def build_glasses(P, headp, head):
    tag = P["tag"]; gm = pbr(f"{tag}_GlassesMat", (0.008, 0.008, 0.008), rough=0.18, coat=1.0)
    ex, ez = P["eye_x"], P["eye_z"]
    ok, loc, nor, _ = head.ray_cast(Vector((ex, -0.5, ez)), Vector((0, 1, 0)))
    gy = (loc.y if ok else -0.1) - 0.016
    for s in (1, -1):
        w, h, rr = 0.05, 0.034, 0.008; pts = []
        for (qx, qz, a0) in [(w / 2 - rr, h / 2 - rr, 0), (-w / 2 + rr, h / 2 - rr, 90), (-w / 2 + rr, -h / 2 + rr, 180), (w / 2 - rr, -h / 2 + rr, 270)]:
            for k in range(5):
                a = math.radians(a0 + k * 22.5); pts.append((qx + rr * math.cos(a), 0, qz + rr * math.sin(a) + (0.003 if qz > 0 else 0)))
        o = curve_obj(f"{tag}_Rim{s}", pts, bevel=0.0032, loc=(s * ex, gy, ez + 0.002), mat=gm, closed=True, parent=headp)
        o.scale = (1, 1, 1); o.data.bevel_resolution = 2
        curve_obj(f"{tag}_Temple{s}", [(s * (ex + 0.026), gy, ez + 0.01), (s * (P["head_r"][0] + 0.006), gy + 0.04, ez + 0.012), (s * (P["head_r"][0] + 0.002), 0.03, ez - 0.005)], bevel=0.0025, mat=gm, parent=headp)
    curve_obj(f"{tag}_Bridge", [(-ex + 0.026, gy, ez + 0.006), (0, gy - 0.002, ez + 0.01), (ex - 0.026, gy, ez + 0.006)], bevel=0.0028, mat=gm, parent=headp, kind='NURBS')
    lm = pbr(f"{tag}_LensMat", (0.8, 0.85, 0.9), rough=0.02); lm.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.08
    lm.surface_render_method = 'BLENDED'
    for s in (1, -1): plane(f"{tag}_Lens{s}", 0.048, 0.034, (s * ex, gy + 0.001, ez + 0.003), rot=(90, 0, 0), mat=lm, parent=headp)

def build_headphones(P, headp, M):
    tag = P["tag"]; hp = M["rubber"]; ax = P["head_r"][0]
    pad = pbr(f"{tag}_Pad", (0.025, 0.025, 0.025), rough=0.8)
    torus(f"{tag}_HPBand", ax + 0.035, 0.009, (0, 0.012, 0.01), rot=(90, 0, 0), arc=180, mat=hp, parent=headp)
    for s in (1, -1):
        cyl(f"{tag}_HPCup{s}", 0.042, 0.032, (s * (ax + 0.032), 0.012, -0.005), rot=(0, 90, 0), mat=hp, parent=headp)
        cyl(f"{tag}_HPPad{s}", 0.038, 0.016, (s * (ax + 0.012), 0.012, -0.005), rot=(0, 90, 0), mat=pad, parent=headp)
        cyl(f"{tag}_HPYoke{s}", 0.006, 0.05, (s * (ax + 0.038), 0.012, 0.035), mat=M["black_metal"], parent=headp)

# ============================================================ entry point
def build(M, TY, TZ):
    set_coll(coll("Characters"))
    common = dict(head_r=(0.095, 0.107, 0.122), jaw_len=1.22, jaw_narrow=0.3, mouth_w=0.023, jaw_half=6, jaw_open=15,
                  eye_r=0.0205, eye_x=0.037, eye_z=0.012, lean0=4, hand_x=0.13, hand_fwd=0.36, sleeve_r=0.048)
    jotha = dict(common, tag="Jotha", seed=3, skin=(0.12, 0.054, 0.028), lip_col=(0.16, 0.06, 0.045), hair_col=(0.016, 0.009, 0.006),
                 beard_col=(0.014, 0.009, 0.006), iris=(0.11, 0.05, 0.016),
                 feat=dict(nose=0.024, nose_tip=0.011, nose_z=-0.012, mouth_z=-0.062),
                 beard_zone=dict(cheek=-0.052, back=0.03, side_top=-0.012), beard_t=0.0035, beard_chin=0.004,
                 hairline=0.068, fade=False, hair_style="swept", hair_vol=0.026, hair_r=0.016, hair_wave=0.006, hair_back_el=-5,
                 brow_w=0.0062, shirt=True, watch=True,
                 top_mat=pbr("JothaShirt", (0.012, 0.012, 0.013), rough=0.55, sheen=0.15))
    hez = dict(common, tag="Hez", seed=5, skin=(0.1, 0.045, 0.024), lip_col=(0.13, 0.05, 0.04), hair_col=(0.01, 0.007, 0.005),
               beard_col=(0.01, 0.007, 0.005), iris=(0.09, 0.042, 0.014), head_r=(0.097, 0.108, 0.12), jaw_narrow=0.25,
               feat=dict(nose=0.026, nose_tip=0.013, nose_z=-0.013, mouth_z=-0.062),
               beard_zone=dict(cheek=-0.04, back=0.035, side_top=0.0), beard_t=0.0075, beard_chin=0.012,
               hairline=0.06, fade=True, hair_style="twists", brow_w=0.0068, shirt=False, glasses=True, headphones=True,
               top_mat=knit_mat("HezSweater"))
    for P in (jotha, hez):
        P["root_loc"] = build_studio.LAYOUT[P["tag"]]["loc"]; P["root_rot"] = build_studio.LAYOUT[P["tag"]]["rot"]
    RJ = build_character(jotha, M); RH = build_character(hez, M)
    bpy.context.view_layer.update()
    for R, sgn in ((RJ, -1), (RH, 1)):
        mw = R["mouth"].matrix_world.translation.copy()
        fwd = (R["root"].matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized()
        tip = mw + fwd * 0.2 + Vector((0, 0, -0.15))
        base = Vector((sgn * 0.12, TY + 0.2, TZ))
        build_set.mic(M, R["root"].name.split("_")[0] + "Mic", base, tip, mw + Vector((0, 0, -0.02)))
    set_coll(None)
    return RJ, RH
