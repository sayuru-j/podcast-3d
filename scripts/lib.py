"""Shared helpers: geometry + materials for the CapLanthe Blender build (Blender 4.2)."""
import bpy, bmesh, math, os, glob
from mathutils import Vector, Euler, Matrix

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
A = os.path.join(ROOT, "assets")

def coll(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    p = parent or bpy.context.scene.collection
    if c.name not in p.children: p.children.link(c)
    return c

_CUR = [None]
def set_coll(c): _CUR[0] = c
def link(ob):
    (_CUR[0] or bpy.context.scene.collection).objects.link(ob); return ob

def obj(name, me, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, parent=None):
    o = bpy.data.objects.new(name, me); link(o)
    o.location = loc; o.rotation_euler = [math.radians(a) for a in rot]
    if mat is not None:
        for m in (mat if isinstance(mat, (list, tuple)) else [mat]): me.materials.append(m)
    if parent: o.parent = parent
    return o

def box(name, size, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, bevel=0.0, parent=None, segs=2):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts: v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = obj(name, me, loc, rot, mat, parent)
    if bevel > 0:
        m = o.modifiers.new("bev", "BEVEL"); m.width = bevel; m.segments = segs; m.limit_method = 'ANGLE'
        smooth(o)
    return o

def cyl(name, r, h, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, verts=32, parent=None, r2=None, cap=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=h)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = obj(name, me, loc, rot, mat, parent); smooth(o); return o

def sphere(name, r, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), mat=None, parent=None, seg=32, rings=16):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=r)
    for v in bm.verts: v.co = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2]))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = obj(name, me, loc, rot, mat, parent); smooth(o); return o

def torus(name, R, r, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, parent=None, arc=360, seg=48, mseg=12):
    bm = bmesh.new(); verts = []
    n = seg if arc >= 360 else seg + 1
    for i in range(n):
        a = math.radians(arc) * i / seg
        ring = []
        for j in range(mseg):
            b = 2 * math.pi * j / mseg
            ring.append(bm.verts.new(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b))))
        verts.append(ring)
    rng = range(len(verts)) if arc >= 360 else range(len(verts) - 1)
    for i in rng:
        a, b = verts[i], verts[(i + 1) % len(verts)]
        for j in range(mseg): bm.faces.new((a[j], b[j], b[(j + 1) % mseg], a[(j + 1) % mseg]))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = obj(name, me, loc, rot, mat, parent); smooth(o); return o

def plane(name, w, h, loc=(0, 0, 0), rot=(90, 0, 0), mat=None, parent=None):
    """Plane in local XY (w x h); default rot stands it up facing -Y."""
    bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    uv = bm.loops.layers.uv.new()
    for v in bm.verts: v.co = Vector((v.co.x * w, v.co.y * h, 0))
    for f in bm.faces:
        for l in f.loops: l[uv].uv = (l.vert.co.x / w + 0.5, l.vert.co.y / h + 0.5)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    return obj(name, me, loc, rot, mat, parent)

def smooth(o):
    for p in o.data.polygons: p.use_smooth = True
def subsurf(o, lv=2):
    m = o.modifiers.new("sub", "SUBSURF"); m.levels = lv; m.render_levels = lv; return m

def curve_obj(name, pts, bevel=0.01, loc=(0, 0, 0), rot=(0, 0, 0), mat=None, parent=None, closed=False, kind='POLY', res=12):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = bevel; cu.bevel_resolution = 3
    cu.resolution_u = res
    sp = cu.splines.new(kind); sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts): p.co = (c[0], c[1], c[2], 1)
    sp.use_cyclic_u = closed
    if kind == 'NURBS': sp.use_endpoint_u = not closed; sp.order_u = 4
    o = bpy.data.objects.new(name, cu); link(o); o.location = loc; o.rotation_euler = [math.radians(a) for a in rot]
    if mat: cu.materials.append(mat)
    if parent: o.parent = parent
    return o

# ---------------- materials ----------------
def _new_mat(name):
    m = bpy.data.materials.new(name); m.use_nodes = True   # Blender suffixes duplicates (.001) - never delete existing
    return m, m.node_tree.nodes, m.node_tree.links, m.node_tree.nodes["Principled BSDF"]

def pbr(name, color, rough=0.5, metal=0.0, coat=0.0, sss=0.0, sss_radius=(1.0, 0.4, 0.25), sheen=0.0, emit=None, emit_strength=0.0, spec=0.5):
    m, N, L, b = _new_mat(name)
    b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal; b.inputs["Coat Weight"].default_value = coat
    b.inputs["Specular IOR Level"].default_value = spec
    if sss: b.inputs["Subsurface Weight"].default_value = sss; b.inputs["Subsurface Radius"].default_value = sss_radius; b.inputs["Subsurface Scale"].default_value = 0.05
    if sheen: b.inputs["Sheen Weight"].default_value = sheen
    if emit: b.inputs["Emission Color"].default_value = (*emit, 1); b.inputs["Emission Strength"].default_value = emit_strength
    m.diffuse_color = (*color, 1)
    return m

def tex_mat(name, folder, scale=1.0, tint=(1, 1, 1), rough_mul=1.0, bump=0.4, coat=0.0, hue_sat=None, value=1.0):
    """Box-projected Poly Haven texture set using object coordinates (meshes are built in metres)."""
    m, N, L, b = _new_mat(name)
    d = os.path.join(A, "textures", folder)
    tc = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (scale,) * 3
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    def img(fn, cs):
        n = N.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(os.path.join(d, fn), check_existing=True)
        n.image.colorspace_settings.name = cs; n.projection = 'BOX'; n.projection_blend = 0.25
        L.new(mp.outputs["Vector"], n.inputs["Vector"]); return n
    di = img("diff.jpg", "sRGB")
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs["Factor"].default_value = 1
    L.new(di.outputs["Color"], mix.inputs["A"]); mix.inputs["B"].default_value = (*tint, 1)
    out = mix.outputs["Result"]
    if hue_sat or value != 1.0:
        hs = N.new("ShaderNodeHueSaturation"); h, s = hue_sat or (0.5, 1.0)
        hs.inputs["Hue"].default_value = h; hs.inputs["Saturation"].default_value = s; hs.inputs["Value"].default_value = value
        L.new(out, hs.inputs["Color"]); out = hs.outputs["Color"]
    L.new(out, b.inputs["Base Color"])
    if os.path.exists(os.path.join(d, "rough.jpg")):
        r = img("rough.jpg", "Non-Color"); mm = N.new("ShaderNodeMath"); mm.operation = 'MULTIPLY'; mm.inputs[1].default_value = rough_mul
        L.new(r.outputs["Color"], mm.inputs[0]); L.new(mm.outputs[0], b.inputs["Roughness"])
    if os.path.exists(os.path.join(d, "nor.jpg")) and bump > 0:
        n = img("nor.jpg", "Non-Color"); nm = N.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = bump
        L.new(n.outputs["Color"], nm.inputs["Color"]); L.new(nm.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Coat Weight"].default_value = coat
    m.diffuse_color = (*tint, 1)
    return m

def image_mat(name, path, rough=0.7, emit=0.0, alpha=False, tint=(1, 1, 1), metal=0.0, nonrepeat=True):
    m, N, L, b = _new_mat(name)
    t = N.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(path, check_existing=True)
    if nonrepeat: t.extension = 'EXTEND'
    mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs["Factor"].default_value = 1
    L.new(t.outputs["Color"], mix.inputs["A"]); mix.inputs["B"].default_value = (*tint, 1)
    L.new(mix.outputs["Result"], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    if emit:
        L.new(mix.outputs["Result"], b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = emit
    if alpha:
        L.new(t.outputs["Alpha"], b.inputs["Alpha"])
    return m

def emission(name, color, strength):
    m, N, L, b = _new_mat(name)
    N.remove(b); e = N.new("ShaderNodeEmission"); e.inputs["Color"].default_value = (*color, 1); e.inputs["Strength"].default_value = strength
    L.new(e.outputs[0], N["Material Output"].inputs["Surface"]); return m

def import_gltf(path, name, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, parent=None):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(name, None); link(root)
    for o in new:
        for c in o.users_collection: c.objects.unlink(o)
        link(o)
        if o.parent is None: o.parent = root
    root.location = loc; root.rotation_euler = [math.radians(a) for a in rot]; root.scale = (scale,) * 3
    if parent: root.parent = parent
    return root, new

def ph(model):
    return glob.glob(os.path.join(A, "models", model, "*.gltf"))[0]

def light(name, kind, energy, color, loc, rot=(0, 0, 0), size=0.5, spot=45, blend=0.5, shadow=True, parent=None):
    ld = bpy.data.lights.new(name, kind); ld.energy = energy; ld.color = color
    if kind == 'AREA': ld.size = size; ld.shape = 'DISK'
    elif kind in ('POINT', 'SPOT'): ld.shadow_soft_size = size
    if kind == 'SPOT': ld.spot_size = math.radians(spot); ld.spot_blend = blend
    ld.use_shadow = shadow
    o = bpy.data.objects.new(name, ld); link(o); o.location = loc; o.rotation_euler = [math.radians(a) for a in rot]
    if parent: o.parent = parent
    return o

def look_at(o, target):
    d = Vector(target) - o.matrix_world.translation if o.parent else Vector(target) - Vector(o.location)
    o.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

def kelvin(t):
    """Approximate blackbody RGB (linear-ish) for colour temperature."""
    t /= 100.0
    r = 255 if t <= 66 else 329.7 * ((t - 60) ** -0.1332)
    g = 99.47 * math.log(t) - 161.1 if t <= 66 else 288.1 * ((t - 60) ** -0.0755)
    b = 255 if t >= 66 else (0 if t <= 19 else 138.5 * math.log(t - 10) - 305.0)
    c = [max(0, min(255, x)) / 255 for x in (r, g, b)]
    return tuple(x ** 2.2 for x in c)
