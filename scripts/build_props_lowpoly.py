"""Low-poly prop pack (free CC0 / CC-BY models from poly.pizza, see SOURCES.md) replacing the procedural props.

Selected by CAPLANTHE_PROPS=lowpoly (default) | procedural.  The procedural props are still built, then moved
into the hidden collection 'ProceduralProps_fallback' (or kept, with CAPLANTHE_PROPS=procedural).
Every imported prop is joined into one object named LP_<name>, origin at bottom centre, scaled/placed to the
existing layout, recoloured to the episode palette and flat shaded.  Mics stay procedural (no free boom-arm
mic found); the VU meter housings/needles stay procedural because render_chunk.py drives the needles."""
import bpy, math, os
from mathutils import Vector, Matrix
from lib import *

PROPS = os.path.join(ROOT, "assets", "props")
# palette (linear RGB)
WOOD = (0.2, 0.072, 0.025); WOOD_DARK = (0.11, 0.04, 0.015)
BURGUNDY = (0.085, 0.008, 0.013); BURGUNDY_DARK = (0.045, 0.005, 0.008)
NEAR_BLACK = (0.008, 0.007, 0.007); WARM = (0.42, 0.19, 0.07); CREAM = (0.55, 0.36, 0.18)

def _mat(name, col, rough=0.7, metal=0.0):
    m = bpy.data.materials.get(name) or pbr(name, col, rough=rough, metal=metal)
    return m

def _base(m):
    try:
        b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); return tuple(b.inputs["Base Color"].default_value)[:3]
    except Exception:
        return (0.5, 0.5, 0.5)

def import_joined(name, rel):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(PROPS, rel))
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    meshes = [o for o in new if o.type == 'MESH']
    for o in meshes:
        mw = o.matrix_world.copy()
        if o.data.users > 1: o.data = o.data.copy()
        o.parent = None; o.data.transform(mw); o.matrix_world = Matrix.Identity(4)
    for o in new:
        if o.type != 'MESH': bpy.data.objects.remove(o)
    vl = bpy.context.view_layer
    for o in vl.objects: o.select_set(False)
    for o in meshes: o.select_set(True)
    vl.objects.active = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(active_object=meshes[0], selected_editable_objects=meshes, selected_objects=meshes):
            bpy.ops.object.join()
    o = meshes[0]; o.name = "LP_" + name; o.data.name = "LP_" + name
    for c in list(o.users_collection): c.objects.unlink(o)
    link(o)
    # origin at bottom centre
    vs = [v.co for v in o.data.vertices]
    mn = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs))); mx = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    o.data.transform(Matrix.Translation(-Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))))
    return o

def dims(o):
    vs = [v.co for v in o.data.vertices]
    return Vector((max(v.x for v in vs) - min(v.x for v in vs), max(v.y for v in vs) - min(v.y for v in vs), max(v.z for v in vs) - min(v.z for v in vs)))

def bake_rot(o, rx=0, ry=0, rz=0):
    o.data.transform(Matrix.Rotation(math.radians(rz), 4, 'Z') @ Matrix.Rotation(math.radians(ry), 4, 'Y') @ Matrix.Rotation(math.radians(rx), 4, 'X'))
    vs = [v.co for v in o.data.vertices]; mn = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs))); mx = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
    o.data.transform(Matrix.Translation(-Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))))

def recolor(o, fn, prefix):
    for i, m in enumerate(o.data.materials):
        if m is None: continue
        col, rough, metal = fn(_base(m), m.name)
        o.data.materials[i] = _mat(f"{prefix}_{i}", col, rough, metal)

def flat(o):
    o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))

def lum(c): return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def back_dir(o):
    """Horizontal direction (from centre) of the highest verts = chair backrest."""
    vs = [v.co for v in o.data.vertices]; zmax = max(v.z for v in vs)
    top = [v for v in vs if v.z > zmax * 0.85]
    c = sum(top, Vector()) / len(top); return Vector((c.x, c.y, 0))


# ---------------------------------------------------------------- tripod chair
CHAIR_BACK = 0.15          # seat centre sits this far behind the host root (pelvis is at 0.13)
TRIPOD = dict(seat_h=0.46, seat_r=0.235, seat_t=0.05, leg_top_r=0.13, leg_foot_r=0.31, leg_w=0.022,
              back_r=0.215, back_z=(0.70, 0.84), back_arc=110, back_t=0.028)

def _prism(bm, p0, p1, r0, r1, sides=6, rot0=0.0, cap0=False):
    ax = (p1 - p0).normalized(); ref = Vector((0, 0, 1)) if abs(ax.z) < 0.9 else Vector((1, 0, 0))
    u = ax.cross(ref).normalized(); v = ax.cross(u)
    rings = []
    for p, rr in ((p0, r0), (p1, r1)):
        rings.append([bm.verts.new(p + (u * math.cos(rot0 + 2 * math.pi * k / sides) + v * math.sin(rot0 + 2 * math.pi * k / sides)) * rr) for k in range(sides)])
    for k in range(sides):
        bm.faces.new((rings[0][k], rings[0][(k + 1) % sides], rings[1][(k + 1) % sides], rings[1][k]))
    if cap0: bm.faces.new(list(reversed(rings[0])))   # top end is buried in the seat
    bm.faces.new(rings[1])

def tripod_chair(name):
    """Faceted tripod chair, origin at floor under the seat centre, front = -Y.
    Round 10-sided seat (0.47 m dia, top 0.46 m), three splayed tapered legs (one at the back that carries the
    backrest post, two at the front corners), and a modest curved backrest (no arms) so the legs read clearly."""
    import bmesh
    T = TRIPOD; bm = bmesh.new(); H = T["seat_h"]; R = T["seat_r"]; n = 10
    # seat: top ring, rounded rim, smaller underside
    def ring(z, rr, off=math.pi / n): return [bm.verts.new((rr * math.cos(off + 2 * math.pi * k / n), rr * math.sin(off + 2 * math.pi * k / n), z)) for k in range(n)]
    top = ring(H, R * 0.93); rim = ring(H - 0.016, R); bot = ring(H - T["seat_t"], R * 0.86)
    bm.faces.new(top)
    for a_, b_ in ((top, rim), (rim, bot)):
        for k in range(n): bm.faces.new((a_[(k + 1) % n], a_[k], b_[k], b_[(k + 1) % n]))
    bm.faces.new(list(reversed(bot)))
    seat_mat = len(bm.faces)
    # legs: back (+Y) and two front legs at +-60 deg from -Y
    zt = H - T["seat_t"] + 0.005
    for ang in (90, 90 + 120, 90 - 120):
        c = Vector((math.cos(math.radians(ang)), math.sin(math.radians(ang)), 0))
        _prism(bm, c * T["leg_top_r"] + Vector((0, 0, zt)), c * T["leg_foot_r"] + Vector((0, 0, 0.0)), T["leg_w"] * 1.15, T["leg_w"] * 0.8)
    # backrest post (from the back of the seat) and curved backrest panel
    b0, b1 = T["back_z"]
    _prism(bm, Vector((0, R * 0.62, H - 0.03)), Vector((0, T["back_r"] + 0.012, b0 + 0.04)), 0.02, 0.018)
    legs_end = len(bm.faces)
    segs = 5; half = math.radians(T["back_arc"] / 2); vs = []
    for k in range(segs + 1):
        a_ = math.pi / 2 - half + 2 * half * k / segs
        col = []
        for rr in (T["back_r"], T["back_r"] + T["back_t"]):
            for z in (b0, b1):
                tilt = (z - b0) * 0.18          # top leans back a little
                col.append(bm.verts.new(((rr + tilt) * math.cos(a_), (rr + tilt) * math.sin(a_), z)))
        vs.append(col)   # [inner-lo, inner-hi, outer-lo, outer-hi]
    for k in range(segs):
        A, B = vs[k], vs[k + 1]
        bm.faces.new((A[0], B[0], B[1], A[1])); bm.faces.new((A[2], A[3], B[3], B[2]))
        bm.faces.new((A[1], B[1], B[3], A[3])); bm.faces.new((A[0], A[2], B[2], B[0]))
    for C, rev in ((vs[0], False), (vs[-1], True)):
        f = (C[0], C[1], C[3], C[2]); bm.faces.new(tuple(reversed(f)) if rev else f)
    dz = min(v.co.z for v in bm.verts)          # tilted leg ends dip a few mm under z=0: lift so the feet touch the floor exactly
    for v in bm.verts: v.co.z -= dz
    bm.normal_update(); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.faces.ensure_lookup_table()
    for i, f in enumerate(bm.faces): f.material_index = 1 if seat_mat <= i < legs_end else 0
    me = bpy.data.meshes.new("LP_" + name); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new("LP_" + name, me); link(o)
    me.materials.append(_mat("LP_ChairRed", BURGUNDY, 0.6)); me.materials.append(_mat("LP_ChairLegWood", WOOD_DARK, 0.55))
    return o

def build(TY, TZ, layout, table_h):
    set_coll(coll("PropsLowPoly"))
    out = {}
    # table: 1.5 x 0.83 m, 0.76 m high (narrower than the old 1.79 so seated hosts can rest their hands on it)
    t = import_joined("Table", "table/table.glb"); d = dims(t)
    t.scale = (1.5 / d.x, 0.834 / d.y, table_h / d.z); t.location = (0, TY, 0)
    recolor(t, lambda c, n: (WOOD, 0.65, 0.0), "LP_TableWood"); out["table"] = t
    # tripod chairs (procedural low-poly, replaces the bulky armchair so the hosts' legs stay visible)
    CHAIR_STYLE = os.environ.get("CAPLANTHE_CHAIR", "tripod")
    for tag, P in layout.items():
        r = math.radians(P["rot"])
        if CHAIR_STYLE == "armchair":     # old boxy poly.pizza armchair (fallback)
            a = import_joined(f"Chair{tag}", "armchair/armchair.glb")
            b = back_dir(a); ang = math.degrees(math.atan2(b.x, b.y)); bake_rot(a, rz=ang)
            d = dims(a); s = 0.86 / d.x; a.scale = (s, s, s * 1.05); back = 0.24
            recolor(a, lambda c, n: ((BURGUNDY if lum(c) > 0.004 else BURGUNDY_DARK), 0.6, 0.0), "LP_Burgundy")
        else:
            a = tripod_chair(f"Chair{tag}"); back = CHAIR_BACK
        a.location = (P["loc"][0] - math.sin(r) * back, P["loc"][1] + math.cos(r) * back, 0); a.rotation_euler = (0, 0, r)
        out[tag] = a
    # mixer: small desk console between the hosts, warm body, dark controls
    m = import_joined("Mixer", "mixer/mixer.glb"); d = dims(m)
    if d.y > d.x: bake_rot(m, rz=90); d = dims(m)
    s = 0.40 / d.x; m.scale = (s, s, s); m.location = (0, TY + 0.04, TZ)
    recolor(m, lambda c, n: ((NEAR_BLACK, 0.5, 0.0) if lum(c) < 0.08 else (CREAM, 0.6, 0.0) if lum(c) > 0.5 else (WARM, 0.6, 0.0)), "LP_Mixer"); out["mixer"] = m
    # mug (handle toward +X), cream glaze
    g = import_joined("Mug", "mug/mug.glb"); s = 0.095 / dims(g).z; g.scale = (s, s, s); g.location = (0.3, TY + 0.15, TZ); g.rotation_euler = (0, 0, math.radians(200))
    recolor(g, lambda c, n: ((0.75, 0.33, 0.12), 0.55, 0.0), "LP_Mug"); out["mug"] = g
    # book stack (keeps its own clean colours, slightly warmed)
    k = import_joined("Books", "books/books.glb"); s = 0.28 / max(dims(k).x, dims(k).y); k.scale = (s, s, s)
    k.location = (-0.42, TY + 0.14, TZ); k.rotation_euler = (0, 0, math.radians(12))
    recolor(k, lambda c, n: (tuple(min(1, x * 0.9 + 0.01) for x in c), 0.7, 0.0), "LP_Book"); out["books"] = k
    # legal pads / notebooks in front of each host
    for i, (x, rz) in enumerate(((-0.42, 14), (0.2, -10))):
        nb = import_joined(f"Notebook{i}", "notebook/notebook.glb"); d = dims(nb); s = 0.30 / max(d.x, d.y)
        nb.scale = (s, s, s); nb.location = (x, TY - 0.17, TZ); nb.rotation_euler = (0, 0, math.radians(rz + (90 if d.x > d.y else 0)))
        recolor(nb, lambda c, n: (c, 0.75, 0.0), f"LP_Note{i}"); out[f"notebook{i}"] = nb
    # headphones lying on the table, near-black
    h = import_joined("Headphones", "headphones/headphones.glb"); bake_rot(h, rx=90)
    s = 0.19 / dims(h).x; h.scale = (s, s, s); h.location = (0.40, TY - 0.02, TZ); h.rotation_euler = (0, 0, math.radians(-20))
    recolor(h, lambda c, n: ((NEAR_BLACK if lum(c) < 0.3 else (0.03, 0.028, 0.026)), 0.55, 0.0), "LP_HP"); out["headphones"] = h
    # small plant on the back corner of the table
    p = import_joined("Plant", "plant/plant.glb"); s = 0.34 / dims(p).z; p.scale = (s, s, s); p.location = (0.6, TY + 0.27, TZ)
    recolor(p, lambda c, n: (c, 0.7, 0.0), "LP_Plant"); out["plant"] = p
    for o in out.values(): flat(o)
    return out

PROCEDURAL = ("Table", "WoodenTable_01", "Mixer", "MixerTop", "Knob", "BigKnob", "RedBtn", "StackBook", "Journal", "Notebook", "NBCover", "Pen",
              "Mug", "Coffee", "MugHandle", "TableHeadphones", "HPBand", "HPCup", "ChairJotha", "ChairHez", "ArmChair_01")

def hide_procedural():
    fb = coll("ProceduralProps_fallback")
    names = [o for o in bpy.data.objects if not o.name.startswith("LP_") and any(o.name == p or o.name.startswith(p + ".") or (o.name.startswith(p) and o.name[len(p):].isdigit()) for p in PROCEDURAL)]
    # include children of hidden roots
    allo = set(names)
    for o in names: allo.update(o.children_recursive)
    for o in allo:
        for c in list(o.users_collection): c.objects.unlink(o)
        fb.objects.link(o); o.hide_render = True; o.hide_viewport = True
    fb.hide_render = True; fb.hide_viewport = True
    return fb
