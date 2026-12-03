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

def build(TY, TZ, layout, table_h):
    set_coll(coll("PropsLowPoly"))
    out = {}
    # table: 1.5 x 0.83 m, 0.76 m high (narrower than the old 1.79 so seated hosts can rest their hands on it)
    t = import_joined("Table", "table/table.glb"); d = dims(t)
    t.scale = (1.5 / d.x, 0.834 / d.y, table_h / d.z); t.location = (0, TY, 0)
    recolor(t, lambda c, n: (WOOD, 0.65, 0.0), "LP_TableWood"); out["table"] = t
    # armchairs, backrest turned to +Y so the chair front is -Y (same convention as the old ArmChair_01)
    for tag, P in layout.items():
        a = import_joined(f"Chair{tag}", "armchair/armchair.glb")
        b = back_dir(a); ang = math.degrees(math.atan2(b.x, b.y))          # angle of back from +Y
        bake_rot(a, rz=ang)
        d = dims(a); s = 0.86 / d.x
        a.scale = (s, s, s * 1.05); r = math.radians(P["rot"]); back = 0.17                      # chair sits 0.17 m behind the host root, turned with it
        a.location = (P["loc"][0] - math.sin(r) * back, P["loc"][1] + math.cos(r) * back, 0); a.rotation_euler = (0, 0, r)
        recolor(a, lambda c, n: ((BURGUNDY if lum(c) > 0.004 else BURGUNDY_DARK), 0.6, 0.0), "LP_Burgundy"); out[tag] = a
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
    s = 0.19 / dims(h).x; h.scale = (s, s, s); h.location = (0.5, TY - 0.13, TZ); h.rotation_euler = (0, 0, math.radians(-20))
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
