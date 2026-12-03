"""Episode-1 look: dark fluted wall, teal side columns, burnt-orange floor light,
wooden table, two boom mics, mixer, mug, books, notebooks, headphones."""
import bpy, bmesh, math, random, os
from mathutils import Vector
from lib import *
import build_set

rnd = random.Random(11)
TABLE_H = 0.76
CHAIR_ROT = float(os.environ.get("CAPLANTHE_CHAIR_ROT", "20"))   # deg: 0 = facing camera, 90 = side-on. 20 = toe-in, hosts in 3/4 to camera
CHAIR_X = float(os.environ.get("CAPLANTHE_CHAIR_X", "0.95"))
LAYOUT = {  # character root position / facing (deg about Z; 0 = facing -Y, + turns toward +X)
    "Jotha": dict(loc=(-CHAIR_X, 0.05, 0), rot=CHAIR_ROT),   # natural podcast 3/4: turned toward Hez and the camera
    "Hez": dict(loc=(CHAIR_X, 0.05, 0), rot=-CHAIR_ROT),
}

def cove(M):
    set_coll(coll("Cove"))
    # flat floor with enough albedo for the burnt-orange light to read. The wall is the slat mesh.
    m = pbr("CovePaper", (0.09, 0.075, 0.065), rough=0.94, spec=0.08)
    return box("Cove", (20.0, 22.0, 0.04), (0.0, -1.2, -0.02), mat=m)

def slats(M):
    """Vertical flutes the wide camera can see. A dark backer fills the gaps."""
    set_coll(coll("Slats"))
    wall_y = 4.55
    box("SlatsBack", (16.0, 0.05, 5.0), (0.0, wall_y + 0.16, 2.45), mat=pbr("SlatBack", (0.012, 0.016, 0.020), rough=0.9, spec=0.1))
    bm = bmesh.new()
    pitch, count = 0.11, 130
    x0 = -count * pitch / 2
    for i in range(count):
        g = bmesh.ops.create_cube(bm, size=1.0); vs = g["verts"]
        bmesh.ops.scale(bm, vec=(0.048, 0.14, 4.8), verts=vs)
        bmesh.ops.translate(bm, vec=(x0 + i * pitch, wall_y, 2.4), verts=vs)
    me = bpy.data.meshes.new("Slats"); bm.to_mesh(me); bm.free()
    return obj("Slats", me, mat=pbr("SlatWall", (0.040, 0.050, 0.060), rough=0.75, spec=0.18))

def table_and_props(M):
    set_coll(coll("TableProps"))
    TY = 0.0
    root, parts = import_gltf(ph("WoodenTable_01"), "Table", loc=(0, TY, 0), scale=1.0)
    root.scale = (1.0, 1.25, TABLE_H / 0.549)
    for p in parts:
        if p.type == 'MESH':
            for i, m in enumerate(p.data.materials): p.data.materials[i] = tint_material(m, (0.42, 0.26, 0.17))
    TZ = TABLE_H + 0.004
    dark = pbr("MixerBody", (0.07, 0.05, 0.04), rough=0.4, coat=0.2)
    box("Mixer", (0.40, 0.24, 0.07), (0, TY + 0.06, TZ + 0.035), mat=dark, bevel=0.008)
    box("MixerTop", (0.37, 0.18, 0.012), (0, TY + 0.06, TZ + 0.072), rot=(-6, 0, 0), mat=pbr("MixerPanel", (0.55, 0.45, 0.32), rough=0.35, metal=0.6))
    vu = image_mat("VU", os.path.join(A, "images", "vu.png"), emit=1.5, rough=0.3)
    for i, x in enumerate((-0.07, 0.07)):
        box(f"VUHousing{i}", (0.12, 0.04, 0.085), (x, TY + 0.115, TZ + 0.115), rot=(-12, 0, 0), mat=M["trim"], bevel=0.006)
        plane(f"VUFace{i}", 0.095, 0.06, (x, TY + 0.093, TZ + 0.118), rot=(78, 0, 0), mat=vu)
        pv = bpy.data.objects.new(f"VUPivot{i}", None); link(pv); pv.location = (x, TY + 0.09, TZ + 0.093); pv.rotation_euler = (math.radians(78), 0, 0)
        box(f"VUNeedle{i}", (0.0018, 0.045, 0.0018), (0, 0.0225, 0.004), mat=M["black"], parent=pv)
    for i in range(6):
        cyl(f"Knob{i}", 0.011, 0.016, (-0.13 + i * 0.052, TY + 0.02, TZ + 0.08), mat=M["black"], verts=12)
    for i in range(3):
        cyl(f"BigKnob{i}", 0.016, 0.02, (-0.05 + i * 0.05, TY + 0.115, TZ + 0.17), rot=(78, 0, 0), mat=pbr("KnobCream", (0.8, 0.75, 0.62), rough=0.3), verts=16) if False else None
    cyl("RedBtn", 0.008, 0.01, (0.15, TY + 0.0, TZ + 0.08), mat=pbr("RedBtnM", (0.6, 0.03, 0.02), rough=0.3, emit=(1, 0.1, 0.05), emit_strength=0.5), verts=12)
    # book stack (left of mixer) and leather journal
    for i in range(4):
        box(f"StackBook{i}", (0.24 - i * 0.012, 0.17, 0.04), (-0.38 + rnd.uniform(-0.01, 0.01), TY + 0.15, TZ + 0.02 + i * 0.041),
            rot=(0, 0, rnd.uniform(-7, 7)), mat=M["leather_book"][[0, 1, 7, 4][i]], bevel=0.004)
    box("Journal", (0.24, 0.17, 0.035), (-0.42, TY - 0.15, TZ + 0.018), rot=(0, 0, -8), mat=pbr("JournalLeather", (0.2, 0.07, 0.035), rough=0.45, coat=0.2), bevel=0.006)
    nb = image_mat("Notebook", os.path.join(A, "images", "notebook.png"), rough=0.9)
    for i, (x, rz) in enumerate([(-0.25, 8), (0.32, -10)]):
        plane(f"Notebook{i}", 0.3, 0.21, (x, TY - 0.05 + 0.03 * i, TZ + 0.007), rot=(0, 0, rz), mat=nb)
        box(f"NBCover{i}", (0.32, 0.22, 0.006), (x, TY - 0.05 + 0.03 * i, TZ + 0.003), rot=(0, 0, rz), mat=M["leather_book"][1])
        cyl(f"Pen{i}", 0.005, 0.14, (x + 0.1, TY - 0.06 + 0.03 * i, TZ + 0.014), rot=(0, 90, rz + 30), mat=M["black_metal"], verts=10)
    # coffee mug
    mug = pbr("Mug", (0.12, 0.07, 0.045), rough=0.25, coat=0.5)
    cyl("Mug", 0.04, 0.095, (0.3, TY + 0.15, TZ + 0.048), mat=mug, verts=28)
    cyl("Coffee", 0.036, 0.002, (0.3, TY + 0.15, TZ + 0.088), mat=pbr("CoffeeM", (0.03, 0.012, 0.005), rough=0.05), verts=28)
    torus("MugHandle", 0.026, 0.007, (0.345, TY + 0.15, TZ + 0.05), rot=(90, 0, 0), mat=mug)
    # headphones on table (near Hez)
    hp = bpy.data.objects.new("TableHeadphones", None); link(hp); hp.location = (0.45, TY - 0.17, TZ + 0.045); hp.rotation_euler = (math.radians(80), 0, math.radians(-15))
    torus("HPBand", 0.085, 0.01, (0, 0, 0), arc=180, mat=M["rubber"], parent=hp)
    for sg in (-1, 1):
        cyl("HPCup", 0.045, 0.04, (sg * 0.088, -0.0, 0), rot=(0, 90, 0), mat=M["rubber"], parent=hp)
    return TY, TZ

def tint_material(src, tint):
    m = src.copy(); m.name = src.name + "_tint"; N, L = m.node_tree.nodes, m.node_tree.links
    b = [n for n in N if n.type == 'BSDF_PRINCIPLED'][0]
    if b.inputs["Base Color"].links:
        so = b.inputs["Base Color"].links[0].from_socket
        mx = N.new("ShaderNodeMix"); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs["Factor"].default_value = 1
        L.new(so, mx.inputs["A"]); mx.inputs["B"].default_value = (*tint, 1); L.new(mx.outputs["Result"], b.inputs["Base Color"])
    return m

def chairs(M):
    set_coll(coll("Chairs"))
    for tag, P in LAYOUT.items():
        root, parts = import_gltf(ph("ArmChair_01"), "Chair" + tag, loc=(P["loc"][0] * 1.08, P["loc"][1], 0), rot=(0, 0, P["rot"]), scale=1.1)
        for p in parts:
            if p.type != 'MESH': continue
            for i, ms in enumerate(p.data.materials): p.data.materials[i] = build_set.burgundy(ms)

def lighting(M):
    set_coll(coll("Lights"))
    w = bpy.context.scene.world or bpy.data.worlds.new("World"); bpy.context.scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]; bg.inputs["Color"].default_value = (0.006, 0.010, 0.014, 1); bg.inputs["Strength"].default_value = 0.035
    # key from the front, with a real shadow, so the faces and the table have form
    key = light("KeyLight", 'AREA', 260, (1.0, 0.52, 0.26), (0.35, -4.4, 2.35), size=1.4, shadow=True)
    look_at(key, (0.0, 0.05, 1.0)); key.data.specular_factor = 0.25
    # burnt-orange pool on the floor in front of the table; the table blocks it toward the wall
    floor = light("FloorOrange", 'SPOT', 1500, (1.0, 0.18, 0.02), (0.0, -3.2, 2.0), spot=78, blend=0.62, size=0.9, shadow=True)
    look_at(floor, (0.0, -0.6, 0.0)); floor.data.specular_factor = 0.02
    # dark blue-gray so every flute reads. The brighter teal is only the two upper corners.
    wash = light("WallCenter", 'AREA', 70, (0.12, 0.22, 0.30), (0.0, 2.0, 3.4), size=7.0, shadow=False)
    look_at(wash, (0.0, 4.55, 2.5)); wash.data.specular_factor = 0.0
    teal = (0.06, 0.55, 0.68)
    for tag, sx in (("L", -1), ("R", 1)):
        col = light(f"TealWall{tag}", 'SPOT', 1600, teal, (sx * 3.3, 2.6, 4.9), spot=40, blend=0.86, size=0.5, shadow=False)
        look_at(col, (sx * 2.5, 4.55, 3.2))
        rim = light(f"Rim{tag}", 'SPOT', 90, (0.15, 0.45, 0.52), (sx * 2.0, 1.4, 1.9), spot=36, blend=0.6, size=0.25, shadow=False)
        look_at(rim, (sx * 0.95, 0.05, 1.15))
    fill = light("FillLight", 'AREA', 35, (0.50, 0.60, 0.68), (-2.4, -3.6, 1.55), size=2.2, shadow=False)
    look_at(fill, (0.2, 0.05, 1.05)); fill.data.specular_factor = 0.0

def build():
    M = build_set.materials()
    cove(M); slats(M); TY, TZ = table_and_props(M); chairs(M); lighting(M)
    if os.environ.get("CAPLANTHE_PROPS", "lowpoly") == "lowpoly":   # free low-poly prop pack; procedural props kept hidden as fallback
        import build_props_lowpoly as bp
        bp.build(TY, TABLE_H, LAYOUT, TABLE_H); bp.hide_procedural()
    return M, TY, TZ
