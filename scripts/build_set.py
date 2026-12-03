"""Procedurally build the CapLanthe vintage study set."""
import bpy, bmesh, math, random, os
from mathutils import Vector
from lib import *

RW, BACK, H = 4.3, 3.0, 3.5     # half width, back wall y, height
rnd = random.Random(42)

def materials():
    M = {}
    M["floor"] = tex_mat("Floor", "dark_wooden_planks", scale=0.5, tint=(0.55, 0.38, 0.28), rough_mul=0.8, bump=0.5, coat=0.15)
    M["panel"] = tex_mat("WallWood", "wood_table_001", scale=0.6, tint=(0.42, 0.22, 0.12), rough_mul=0.9, bump=0.3, coat=0.1)
    M["panel_dark"] = tex_mat("WallWoodDark", "wood_table_001", scale=0.6, tint=(0.22, 0.11, 0.06), rough_mul=0.8, bump=0.3, coat=0.2)
    M["trim"] = tex_mat("Trim", "wood_table_001", scale=1.5, tint=(0.30, 0.15, 0.07), rough_mul=0.7, bump=0.2, coat=0.3)
    M["brick"] = tex_mat("Brick", "red_brick_03", scale=0.7, tint=(0.5, 0.32, 0.26), bump=0.8)
    M["gold"] = pbr("Gold", (0.85, 0.58, 0.22), rough=0.28, metal=1.0)
    M["brass"] = pbr("Brass", (0.78, 0.55, 0.25), rough=0.35, metal=1.0)
    M["black"] = pbr("BlackMatte", (0.02, 0.02, 0.022), rough=0.45)
    M["black_metal"] = pbr("BlackMetal", (0.03, 0.03, 0.03), rough=0.3, metal=0.8)
    M["rubber"] = pbr("Rubber", (0.015, 0.015, 0.015), rough=0.7)
    M["paper"] = pbr("Paper", (0.85, 0.78, 0.62), rough=0.9)
    M["soot"] = pbr("Soot", (0.02, 0.015, 0.012), rough=0.95)
    M["log"] = tex_mat("Log", "rough_wood", scale=2.0, tint=(0.35, 0.22, 0.14), bump=1.0)
    M["green_glass"] = pbr("GreenGlass", (0.05, 0.35, 0.12), rough=0.15, emit=(0.2, 0.9, 0.35), emit_strength=0.6)
    M["lamp_glow"] = emission("LampGlow", (1.0, 0.75, 0.42), 25)
    M["leather_book"] = [pbr(f"Book{i}", c, rough=0.55, coat=0.1) for i, c in enumerate([
        (0.30, 0.04, 0.03), (0.22, 0.09, 0.04), (0.06, 0.13, 0.07), (0.05, 0.06, 0.14), (0.35, 0.19, 0.08),
        (0.04, 0.03, 0.03), (0.45, 0.30, 0.14), (0.16, 0.03, 0.05), (0.28, 0.14, 0.06)])]
    return M

def wall_panelling(M, x0, x1, y, facing=1, holes=()):
    """Back wall: base planks + raised wainscot frames + chair rail + crown. holes: list of (xa, xb, za, zb)."""
    # base wall split around holes (only supports holes on this wall)
    segs = [(x0, x1)]
    for (ha, hb, za, zb) in holes:
        box("WallAboveHole", (hb - ha, 0.1, H - zb), ((ha + hb) / 2, y + 0.05, (zb + H) / 2), mat=M["panel"])
        box("WallBelowHole", (hb - ha, 0.1, za), ((ha + hb) / 2, y + 0.05, za / 2), mat=M["panel"])
        new = []
        for (a, b) in segs:
            if hb <= a or ha >= b: new.append((a, b))
            else:
                if ha > a: new.append((a, ha))
                if hb < b: new.append((hb, b))
        segs = new
    for i, (a, b) in enumerate(segs):
        box(f"Wall{i}", (b - a, 0.1, H), ((a + b) / 2, y + 0.05, H / 2), mat=M["panel"])
    # wainscot panels (lower) and upper panels, skipping holes
    def free(xa, xb, za, zb):
        for (ha, hb, hza, hzb) in holes:
            if xa < hb and xb > ha and za < hzb and zb > hza: return False
        return True
    def frame(xa, xb, za, zb, t=0.035, d=0.025):
        cx, cz = (xa + xb) / 2, (za + zb) / 2
        box("PanelInset", (xb - xa - 2 * t, 0.012, zb - za - 2 * t), (cx, y - 0.006, cz), mat=M["panel_dark"])
        for (sx, sz, px, pz) in [(xb - xa, t, cx, za + t / 2), (xb - xa, t, cx, zb - t / 2), (t, zb - za, xa + t / 2, cz), (t, zb - za, xb - t / 2, cz)]:
            box("PanelFrame", (sx, d, sz), (px, y - d / 2, pz), mat=M["trim"], bevel=0.008)
    n = max(1, round((x1 - x0) / 0.75)); w = (x1 - x0) / n
    for i in range(n):
        xa, xb = x0 + i * w + 0.06, x0 + (i + 1) * w - 0.06
        if free(xa, xb, 0.15, 0.95): frame(xa, xb, 0.18, 0.9)
        if free(xa, xb, 1.15, 3.05): frame(xa, xb, 1.2, 3.0)
    box("ChairRail", (x1 - x0, 0.05, 0.07), ((x0 + x1) / 2, y - 0.025, 1.02), mat=M["trim"], bevel=0.01)
    box("Skirting", (x1 - x0, 0.04, 0.16), ((x0 + x1) / 2, y - 0.02, 0.08), mat=M["trim"], bevel=0.006)
    box("Crown", (x1 - x0, 0.09, 0.14), ((x0 + x1) / 2, y - 0.045, H - 0.07), mat=M["trim"], bevel=0.02)

def room(M):
    set_coll(coll("Room"))
    box("Floor", (2 * RW + 1, 9, 0.1), (0, -1.5, -0.05), mat=M["floor"])
    box("Ceiling", (2 * RW + 1, 9, 0.1), (0, -1.5, H + 0.05), mat=M["panel_dark"])
    for i in range(6): box("Beam", (2 * RW, 0.18, 0.2), (0, BACK - 0.6 - i * 1.3, H - 0.1), mat=M["trim"])
    wall_panelling(M, -RW, RW, BACK, holes=[(-2.55, -1.25, 0.95, 2.95)])
    # side walls (simple)
    for s in (-1, 1):
        box("SideWall", (0.1, 8, H), (s * (RW + 0.05), -1.0, H / 2), mat=M["panel"])
        box("SideRail", (0.05, 8, 0.07), (s * RW, -1.0, 1.02), mat=M["trim"])
        box("SideSkirt", (0.04, 8, 0.16), (s * RW, -1.0, 0.08), mat=M["trim"])

def bookshelf(M):
    set_coll(coll("Bookshelf"))
    x0, x1, d, top = -4.25, -2.75, 0.42, 3.15
    y = BACK - d / 2
    box("ShelfBack", (x1 - x0, 0.03, top), ((x0 + x1) / 2, BACK - 0.015, top / 2), mat=M["panel_dark"])
    for x in (x0 + 0.03, x1 - 0.03, (x0 + x1) / 2):
        box("ShelfSide", (0.06 if x != (x0 + x1) / 2 else 0.04, d, top), (x, y, top / 2), mat=M["trim"], bevel=0.008)
    box("ShelfCrown", (x1 - x0 + 0.12, d + 0.08, 0.12), ((x0 + x1) / 2, y - 0.02, top + 0.06), mat=M["trim"], bevel=0.02)
    levels = [0.1, 0.62, 1.12, 1.6, 2.08, 2.58, 3.05]
    for z in levels: box("Shelf", (x1 - x0, d, 0.035), ((x0 + x1) / 2, y, z), mat=M["trim"], bevel=0.005)
    # books as one mesh
    bm = bmesh.new(); mats = M["leather_book"] + [M["gold"], M["paper"]]
    def add_box(cx, cy, cz, sx, sy, sz, rot, mi):
        r = bmesh.ops.create_cube(bm, size=1.0)
        for v in r["verts"]:
            p = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
            p.rotate(__import__("mathutils").Euler((0, rot, 0)))
            v.co = p + Vector((cx, cy, cz + sz / 2))
        for f in {f for v in r["verts"] for f in v.link_faces}: f.material_index = mi
    for zi, z in enumerate(levels[:-1]):
        for (ba, bb) in [(x0 + 0.06, (x0 + x1) / 2 - 0.02), ((x0 + x1) / 2 + 0.02, x1 - 0.06)]:
            x = ba + rnd.uniform(0, 0.03)
            while x < bb - 0.04:
                if rnd.random() < 0.06 and x < bb - 0.3:   # horizontal stack
                    for k in range(rnd.randint(2, 5)):
                        hh = rnd.uniform(0.035, 0.06); w = rnd.uniform(0.2, 0.26)
                        add_box(x + w / 2, y + 0.02, z + 0.018 + k * 0.05, w, rnd.uniform(0.16, 0.2), hh * 0.9, 0, rnd.randrange(9))
                    x += 0.28; continue
                w = rnd.uniform(0.028, 0.07); h = rnd.uniform(0.27, 0.42); dd = rnd.uniform(0.2, 0.3)
                if x + w > bb: break
                tilt = rnd.uniform(0.08, 0.25) if rnd.random() < 0.05 else 0
                mi = rnd.randrange(9)
                add_box(x + w / 2, y + 0.04 - (0.3 - dd) / 2, z + 0.018, w, dd, h, tilt, mi)
                # gold spine bands
                for bz in ([0.12, 0.85] if rnd.random() < 0.7 else [0.5]):
                    add_box(x + w / 2, y + 0.04 - (0.3 - dd) / 2 - dd / 2 - 0.001, z + 0.018 + h * bz, w * 0.98, 0.004, 0.012, tilt, 9)
                x += w + (0.002 if rnd.random() > 0.1 else rnd.uniform(0.01, 0.04))
    me = bpy.data.meshes.new("Books"); bm.to_mesh(me); bm.free()
    o = obj("Books", me, mat=mats)
    b = o.modifiers.new("bev", "BEVEL"); b.width = 0.004; b.segments = 1
    # encyclopedia set on top shelf + extra
    import_gltf(ph("book_encyclopedia_set_01"), "Encyclopedia", loc=(-3.1, BACK - 0.25, levels[6] + 0.02), rot=(0, 0, 0), scale=1.0)

def window(M):
    set_coll(coll("Window"))
    xa, xb, za, zb = -2.55, -1.25, 0.95, 2.95; cx = (xa + xb) / 2; w, h = xb - xa, zb - za
    t = 0.08
    for (sx, sz, px, pz) in [(w + 2 * t, t, cx, za - t / 2), (w + 2 * t, t, cx, zb + t / 2), (t, h, xa - t / 2, (za + zb) / 2), (t, h, xb + t / 2, (za + zb) / 2)]:
        box("WinFrame", (sx, 0.2, sz), (px, BACK, pz), mat=M["trim"], bevel=0.01)
    box("Mullion", (0.035, 0.08, h), (cx, BACK + 0.05, (za + zb) / 2), mat=M["trim"])
    for zz in (za + h / 3, za + 2 * h / 3): box("Transom", (w, 0.08, 0.035), (cx, BACK + 0.05, zz), mat=M["trim"])
    box("Sill", (w + 0.35, 0.32, 0.05), (cx, BACK - 0.1, za - 0.06), mat=M["trim"], bevel=0.01)
    # rainy glass
    m = bpy.data.materials.new("RainGlass"); m.use_nodes = True; N = m.node_tree.nodes; L = m.node_tree.links; b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord"); mp = N.new("ShaderNodeMapping"); L.new(tc.outputs["Object"], mp.inputs["Vector"])
    mp.inputs["Scale"].default_value = (60, 60, 6)
    drv = mp.inputs["Location"].driver_add("default_value", 2).driver; drv.expression = "frame*0.09"
    nz = N.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 1.0; nz.inputs["Detail"].default_value = 1
    L.new(mp.outputs["Vector"], nz.inputs["Vector"])
    vo = N.new("ShaderNodeTexVoronoi"); vo.inputs["Scale"].default_value = 140; L.new(tc.outputs["Object"], vo.inputs["Vector"])
    ramp = N.new("ShaderNodeValToRGB"); ramp.color_ramp.elements[0].position = 0.68; ramp.color_ramp.elements[1].position = 0.74
    L.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    ramp2 = N.new("ShaderNodeValToRGB"); ramp2.color_ramp.elements[0].position = 0.0; ramp2.color_ramp.elements[0].color = (1, 1, 1, 1)
    ramp2.color_ramp.elements[1].position = 0.05; ramp2.color_ramp.elements[1].color = (0, 0, 0, 1)
    L.new(vo.outputs["Distance"], ramp2.inputs["Fac"])
    add = N.new("ShaderNodeMath"); add.operation = 'MAXIMUM'; L.new(ramp.outputs["Color"], add.inputs[0]); L.new(ramp2.outputs["Color"], add.inputs[1])
    b.inputs["Base Color"].default_value = (0.6, 0.7, 0.9, 1); b.inputs["Roughness"].default_value = 0.05
    mul = N.new("ShaderNodeMath"); mul.operation = 'MULTIPLY_ADD'; mul.inputs[1].default_value = 0.35; mul.inputs[2].default_value = 0.12
    L.new(add.outputs[0], mul.inputs[0]); L.new(mul.outputs[0], b.inputs["Alpha"])
    b.inputs["Emission Color"].default_value = (0.55, 0.65, 0.95, 1)
    es = N.new("ShaderNodeMath"); es.operation = 'MULTIPLY'; es.inputs[1].default_value = 0.35; L.new(add.outputs[0], es.inputs[0]); L.new(es.outputs[0], b.inputs["Emission Strength"])
    m.surface_render_method = 'BLENDED'
    plane("Glass", w, h, (cx, BACK + 0.06, (za + zb) / 2), mat=m)
    # outside city
    city = image_mat("CityDusk", os.path.join(A, "images", "city_dusk.png"), emit=1.6, rough=1)
    plane("City", 5.0, 5.7, (cx - 0.2, BACK + 2.8, 1.6), mat=city)
    # cool window light
    lw = light("WindowLight", 'AREA', 60, (0.55, 0.65, 1.0), (cx, BACK + 0.3, 2.0), rot=(-90 + 0, 0, 0), size=1.3)
    lw.rotation_euler = (math.radians(100), 0, 0)
    # sill props: banker's lamp + magnifier
    base = cyl("BankerBase", 0.08, 0.025, (cx - 0.3, BACK - 0.12, za - 0.022), mat=M["brass"])
    cyl("BankerStem", 0.012, 0.3, (cx - 0.3, BACK - 0.12, za + 0.13), mat=M["brass"])
    shade = cyl("BankerShade", 0.07, 0.34, (cx - 0.3, BACK - 0.15, za + 0.29), rot=(0, 90, 0), mat=M["green_glass"], verts=24)
    shade.scale = (1, 1.0, 1); sk = shade.modifiers.new("sol", "SOLIDIFY"); sk.thickness = 0.005
    light("BankerLight", 'POINT', 12, kelvin(2600), (cx - 0.3, BACK - 0.16, za + 0.24), size=0.05)
    torus("MagRing", 0.055, 0.006, (cx + 0.3, BACK - 0.12, za - 0.025), rot=(0, 0, 20), mat=M["brass"])
    cyl("MagHandle", 0.01, 0.13, (cx + 0.3 - 0.11, BACK - 0.16, za - 0.025), rot=(90, 0, 70), mat=M["trim"])
    # framed pictures leaning on the floor near the bookshelf
    import_gltf(ph("fancy_picture_frame_01"), "FloorFrame1", loc=(-2.3, BACK - 0.22, 0.0), rot=(-10, 0, 0), scale=1.0)
    import_gltf(ph("fancy_picture_frame_02"), "FloorFrame2", loc=(-1.6, BACK - 0.3, 0.0), rot=(-12, 0, 8), scale=0.75)

def plaque(M):
    set_coll(coll("Plaque"))
    cz = 2.2; W, Hh = 2.2, 0.72; y = BACK - 0.04
    p = box("PlaqueBoard", (W, 0.06, Hh), (0, y - 0.03, cz), mat=M["panel_dark"], bevel=0.02, segs=3)
    box("PlaqueBack", (W + 0.16, 0.03, Hh + 0.16), (0, y - 0.005, cz), mat=M["trim"], bevel=0.03, segs=3)
    # gold border (rounded rect curve)
    pts = []; rr = 0.07
    for (qx, qz, a0) in [(W / 2 - 0.1, Hh / 2 - 0.08, 0), (-W / 2 + 0.1, Hh / 2 - 0.08, 90), (-W / 2 + 0.1, -Hh / 2 + 0.08, 180), (W / 2 - 0.1, -Hh / 2 + 0.08, 270)]:
        for k in range(7):
            a = math.radians(a0 + k * 15); pts.append((qx - rr + rr * math.cos(a) + (rr if qx > 0 else -rr) * 0 , 0, qz + rr * math.sin(a)))
    curve_obj("PlaqueBorder", pts, bevel=0.012, loc=(0, y - 0.065, cz), mat=M["gold"], closed=True)
    curve_obj("PlaqueBorder2", [(x * 1.04, yy, z * 1.12) for (x, yy, z) in pts], bevel=0.006, loc=(0, y - 0.065, cz), mat=M["gold"], closed=True)
    # text
    cu = bpy.data.curves.new("CapText", 'FONT'); cu.body = "CAPLANTHE"
    cu.font = bpy.data.fonts.load(os.path.join(A, "fonts", "CinzelDecorative-Bold.ttf"))
    cu.size = 0.3; cu.extrude = 0.012; cu.bevel_depth = 0.004; cu.align_x = 'CENTER'; cu.align_y = 'CENTER'; cu.space_character = 1.05
    t = bpy.data.objects.new("CapText", cu); link(t); t.location = (0, y - 0.07, cz); t.rotation_euler = (math.radians(90), 0, 0)
    cu.materials.append(M["gold"])
    # filigree: spirals at both ends + top crest
    def spiral(cx, cz2, s, flip=1, turns=1.6, name="Fil"):
        pts = []
        for i in range(40):
            tt = i / 39; a = tt * turns * 2 * math.pi; r = s * (1 - tt * 0.85)
            pts.append((cx + flip * r * math.cos(a), 0, cz2 + r * math.sin(a)))
        curve_obj(name, pts, bevel=0.007, loc=(0, y - 0.065, cz), mat=M["gold"], kind='NURBS')
    for f in (-1, 1):
        spiral(f * 0.96, 0.12, 0.09, flip=f); spiral(f * 0.96, -0.12, 0.09, flip=f)
        curve_obj("FilLine", [(f * 0.55, 0, -0.27), (f * 0.75, 0, -0.24), (f * 0.9, 0, -0.29)], bevel=0.005, loc=(0, y - 0.065, cz), mat=M["gold"], kind='NURBS')
        curve_obj("FilLineT", [(f * 0.55, 0, 0.27), (f * 0.75, 0, 0.24), (f * 0.9, 0, 0.29)], bevel=0.005, loc=(0, y - 0.065, cz), mat=M["gold"], kind='NURBS')
    # crest on top
    box("CrestBoard", (0.6, 0.05, 0.16), (0, y - 0.03, cz + Hh / 2 + 0.1), mat=M["panel_dark"], bevel=0.04, segs=4)
    for f in (-1, 1): spiral(f * 0.12, Hh / 2 + 0.1, 0.06, flip=-f)
    sphere("CrestGem", 0.03, (0, y - 0.07, cz + Hh / 2 + 0.11), mat=M["gold"])
    # brass picture light above
    cyl("PicLightBar", 0.035, 0.7, (0, y - 0.22, cz + Hh / 2 + 0.34), rot=(0, 90, 0), mat=M["brass"])
    cyl("PicLightArm", 0.012, 0.25, (0, y - 0.1, cz + Hh / 2 + 0.3), rot=(70, 0, 0), mat=M["brass"])
    sl = light("PictureLight", 'SPOT', 120, kelvin(2700), (0, y - 0.3, cz + Hh / 2 + 0.3), spot=80, blend=0.8, size=0.15)
    look_at(sl, (0, y, cz - 0.1))
    sl.data.spot_size = math.radians(85)

def wall_right(M):
    set_coll(coll("WallRight"))
    y = BACK - 0.03
    # world map framed
    mp = image_mat("WorldMap", os.path.join(A, "images", "world_map.jpg"), rough=0.75)
    plane("Map", 1.15, 0.97, (1.72, y - 0.04, 2.05), mat=mp)
    for (sx, sz, px, pz) in [(1.31, 0.08, 1.72, 2.05 + 0.525), (1.31, 0.08, 1.72, 2.05 - 0.525), (0.08, 1.13, 1.72 - 0.615, 2.05), (0.08, 1.13, 1.72 + 0.615, 2.05)]:
        box("MapFrame", (sx, 0.05, sz), (px, y - 0.04, pz), mat=M["gold"], bevel=0.015, segs=3)
    # clippings and notes (pinned)
    items = [("news_ceylon.png", 0.34, 0.45, 0.98, 1.38, -4), ("news_2.png", 0.3, 0.37, 1.42, 1.32, 5), ("note_1.png", 0.17, 0.17, 2.0, 1.36, 8),
             ("note_2.png", 0.16, 0.16, 2.48, 1.6, -6), ("news_3.png", 0.27, 0.35, 2.45, 2.2, 3), ("note_3.png", 0.15, 0.15, 2.5, 2.62, -10),
             ("note_1.png", 0.15, 0.15, 0.95, 2.62, 12)]
    for i, (f, w, h, x, z, r) in enumerate(items):
        m = image_mat(f"Clip{i}", os.path.join(A, "images", f), rough=0.85)
        plane(f"Clip{i}", w, h, (x, y - 0.065 - i * 0.001, z), rot=(90, r, 0), mat=m)
        sphere(f"Pin{i}", 0.01, (x, y - 0.075, z + h / 2 - 0.025), mat=pbr(f"PinMat{i}", rnd.choice([(0.7, 0.05, 0.03), (0.8, 0.6, 0.1), (0.1, 0.2, 0.6)]), rough=0.3))
    # red string between clips (conspiracy-board fun)
    curve_obj("String", [(0.98, y - 0.08, 1.58), (1.42, y - 0.08, 1.48), (2.0, y - 0.08, 1.42), (2.45, y - 0.08, 2.35)], bevel=0.002, mat=pbr("RedString", (0.6, 0.02, 0.02), rough=0.6))

def fireplace(M):
    set_coll(coll("Fireplace"))
    cx, y = 3.25, BACK; W, Hh, D = 1.55, 1.25, 0.45
    box("FPLeft", (0.32, D, Hh), (cx - W / 2 + 0.16, y - D / 2, Hh / 2), mat=M["brick"])
    box("FPRight", (0.32, D, Hh), (cx + W / 2 - 0.16, y - D / 2, Hh / 2), mat=M["brick"])
    box("FPTop", (W, D, 0.3), (cx, y - D / 2, Hh - 0.15), mat=M["brick"])
    box("FPInner", (W - 0.64, 0.05, Hh - 0.3), (cx, y - 0.04, (Hh - 0.3) / 2), mat=M["soot"])
    box("FPFloor", (W + 0.3, D + 0.25, 0.06), (cx, y - D / 2 - 0.1, 0.03), mat=M["brick"])
    box("Mantel", (W + 0.25, D + 0.12, 0.08), (cx, y - D / 2 - 0.03, Hh + 0.04), mat=M["trim"], bevel=0.015, segs=2)
    box("Chimney", (W - 0.2, 0.25, H - Hh), (cx, y - 0.125, Hh + (H - Hh) / 2), mat=M["brick"])
    # logs
    for i, (dx, rz, z) in enumerate([(-0.12, 15, 0.1), (0.12, -12, 0.1), (0, 90, 0.18)]):
        cyl(f"Log{i}", 0.06, 0.5, (cx + dx, y - 0.22, z), rot=(0, 90, rz), mat=M["log"], verts=12)
    # flames: animated emissive noise on crossed planes
    m = bpy.data.materials.new("Flame"); m.use_nodes = True; N = m.node_tree.nodes; L = m.node_tree.links
    N.remove(N["Principled BSDF"]); out = N["Material Output"]
    tc = N.new("ShaderNodeTexCoord"); nz = N.new("ShaderNodeTexNoise"); nz.noise_dimensions = '4D'
    nz.inputs["Scale"].default_value = 3.5; nz.inputs["Detail"].default_value = 4
    d = nz.inputs["W"].driver_add("default_value").driver; d.expression = "frame*0.06"
    mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (1, 1, 0.5)
    d2 = mp.inputs["Location"].driver_add("default_value", 1).driver; d2.expression = "-frame*0.03"
    L.new(tc.outputs["UV"], mp.inputs["Vector"]); L.new(mp.outputs["Vector"], nz.inputs["Vector"])
    sep = N.new("ShaderNodeSeparateXYZ"); L.new(tc.outputs["UV"], sep.inputs[0])
    # mask: teardrop - fade with height and from sides
    g = N.new("ShaderNodeMath"); g.operation = 'SUBTRACT'; g.inputs[0].default_value = 1.0; L.new(sep.outputs["Y"], g.inputs[1])
    sx = N.new("ShaderNodeMath"); sx.operation = 'SUBTRACT'; sx.inputs[1].default_value = 0.5; L.new(sep.outputs["X"], sx.inputs[0])
    ab = N.new("ShaderNodeMath"); ab.operation = 'ABSOLUTE'; L.new(sx.outputs[0], ab.inputs[0])
    side = N.new("ShaderNodeMath"); side.operation = 'MULTIPLY_ADD'; side.inputs[1].default_value = -2.2; side.inputs[2].default_value = 1.0
    L.new(ab.outputs[0], side.inputs[0])
    m1 = N.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'; L.new(g.outputs[0], m1.inputs[0]); L.new(side.outputs[0], m1.inputs[1])
    m2 = N.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'; L.new(m1.outputs[0], m2.inputs[0]); L.new(nz.outputs["Fac"], m2.inputs[1])
    m3 = N.new("ShaderNodeMath"); m3.operation = 'MULTIPLY'; m3.inputs[1].default_value = 2.6; L.new(m2.outputs[0], m3.inputs[0])
    ramp = N.new("ShaderNodeValToRGB"); cr = ramp.color_ramp
    cr.elements[0].position = 0.25; cr.elements[0].color = (0, 0, 0, 0)
    cr.elements[1].position = 1.0; cr.elements[1].color = (1.0, 0.75, 0.3, 1)
    e = cr.elements.new(0.45); e.color = (0.9, 0.18, 0.02, 1); e2 = cr.elements.new(0.7); e2.color = (1.0, 0.5, 0.08, 1)
    L.new(m3.outputs[0], ramp.inputs["Fac"])
    em = N.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = 7; L.new(ramp.outputs["Color"], em.inputs["Color"])
    tr = N.new("ShaderNodeBsdfTransparent"); mx = N.new("ShaderNodeMixShader")
    th = N.new("ShaderNodeMath"); th.operation = 'GREATER_THAN'; th.inputs[1].default_value = 0.3; L.new(m3.outputs[0], th.inputs[0])
    L.new(th.outputs[0], mx.inputs[0]); L.new(tr.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2]); L.new(mx.outputs[0], out.inputs["Surface"])
    m.surface_render_method = 'DITHERED'
    for i, rz in enumerate([0, 60, 120]):
        f = plane(f"Flame{i}", 0.55, 0.6, (cx, y - 0.22, 0.42), rot=(90, 0, rz), mat=m)
    fl = light("FireLight", 'POINT', 260, kelvin(1700), (cx, y - 0.45, 0.45), size=0.3)
    fl.data.color = (1.0, 0.42, 0.12)
    # flicker
    for path, base, amp in [("energy", 260, 90)]:
        fc = fl.data.driver_add(path).driver; fc.expression = f"{base}+{amp}*(0.5*sin(frame*0.37)+0.3*sin(frame*1.13+1.0)+0.2*sin(frame*2.71+2.0))"
    # mantel props
    import_gltf(ph("mantel_clock_01"), "MantelClock", loc=(cx - 0.3, y - 0.22, Hh + 0.08), rot=(0, 0, 0), scale=1.0)
    import_gltf(ph("brass_candleholders"), "Candles", loc=(cx + 0.45, y - 0.2, Hh + 0.08), rot=(0, 0, 0), scale=0.45)
    lamp, parts = import_gltf(ph("desk_lamp_arm_01"), "BrassDeskLamp", loc=(cx + 0.15, y - 0.2, Hh + 0.08), rot=(0, 0, 200), scale=0.75)
    for p in parts:
        if p.type == 'MESH': p.data.materials.clear(); p.data.materials.append(M["brass"])
    light("DeskLampLight", 'POINT', 15, kelvin(2600), (cx + 0.15, y - 0.55, Hh + 0.5), size=0.05)
    import_gltf(ph("fancy_picture_frame_02"), "MantelPicture", loc=(cx - 0.05, y - 0.22, Hh + 0.08), rot=(-8, 0, 0), scale=0.6)

def table_and_props(M):
    set_coll(coll("TableProps"))
    TY = 0.35
    import_gltf(ph("WoodenTable_01"), "Table", loc=(0, TY, 0), rot=(0, 0, 0), scale=1.0)
    TZ = 0.55 + 0.005
    # rug
    rug = image_mat("Rug", os.path.join(A, "images", "rug.png"), rough=0.95, tint=(0.55, 0.45, 0.45))
    r = plane("Rug", 4.0, 2.75, (0, 0.3, 0.004), rot=(0, 0, 0), mat=rug)
    sol = r.modifiers.new("sol", "SOLIDIFY"); sol.thickness = 0.012
    # mixer with VU meters
    mx = box("Mixer", (0.42, 0.26, 0.06), (0, TY - 0.03, TZ + 0.03), mat=pbr("MixerBody", (0.08, 0.06, 0.05), rough=0.4), bevel=0.008)
    box("MixerTop", (0.4, 0.2, 0.012), (0, TY - 0.02, TZ + 0.066), rot=(-8, 0, 0), mat=pbr("MixerPanel", (0.55, 0.45, 0.32), rough=0.35, metal=0.6))
    vu = image_mat("VU", os.path.join(A, "images", "vu.png"), emit=1.2, rough=0.3)
    for i, x in enumerate((-0.09, 0.09)):
        box(f"VUHousing{i}", (0.14, 0.05, 0.1), (x, TY + 0.06, TZ + 0.11), rot=(-15, 0, 0), mat=M["trim"], bevel=0.006)
        plane(f"VUFace{i}", 0.11, 0.07, (x, TY + 0.033, TZ + 0.115), rot=(75, 0, 0), mat=vu)
        pv = bpy.data.objects.new(f"VUPivot{i}", None); link(pv); pv.location = (x, TY + 0.03, TZ + 0.088); pv.rotation_euler = (math.radians(75), 0, 0)
        nd = box(f"VUNeedle{i}", (0.0018, 0.05, 0.0018), (0, 0.025, 0.004), mat=M["black"], parent=pv)
        pv["rest"] = 40.0; pv.rotation_mode = 'XYZ'
    for i in range(8):
        cyl(f"Knob{i}", 0.01, 0.015, (-0.16 + i * 0.045, TY - 0.07, TZ + 0.075), mat=M["black"], verts=12)
        box(f"Fader{i}", (0.012, 0.02, 0.012), (-0.16 + i * 0.045, TY - 0.11, TZ + 0.065), mat=pbr("FaderCap", (0.8, 0.75, 0.6), rough=0.3))
    # stacked books
    for i in range(4):
        box(f"StackBook{i}", (0.24 - i * 0.015, 0.17, 0.04), (0.42 + rnd.uniform(-0.01, 0.01), TY + 0.12, TZ + 0.02 + i * 0.042), rot=(0, 0, rnd.uniform(-8, 8)),
            mat=M["leather_book"][i * 2], bevel=0.004)
    # open notebooks
    nb = image_mat("Notebook", os.path.join(A, "images", "notebook.png"), rough=0.9)
    for i, (x, rz) in enumerate([(-0.5, 12), (0.5, -15)]):
        p = plane(f"Notebook{i}", 0.34, 0.24, (x, TY - 0.12, TZ + 0.006), rot=(0, 0, rz), mat=nb)
        box(f"NBCover{i}", (0.36, 0.25, 0.006), (x, TY - 0.12, TZ + 0.002), rot=(0, 0, rz), mat=M["leather_book"][1])
        cyl(f"Pen{i}", 0.005, 0.15, (x + 0.12, TY - 0.13, TZ + 0.012), rot=(0, 90, rz + 30), mat=M["black_metal"], verts=10)
    box("Journal", (0.16, 0.22, 0.03), (-0.3, TY + 0.15, TZ + 0.015), rot=(0, 0, 25), mat=pbr("JournalLeather", (0.25, 0.12, 0.05), rough=0.5), bevel=0.006)
    # table headphones (Jotha's)
    hp_root = bpy.data.objects.new("TableHeadphones", None); link(hp_root); hp_root.location = (0.18, TY + 0.15, TZ + 0.03); hp_root.rotation_euler = (math.radians(90), 0, math.radians(20))
    torus("HPBand", 0.085, 0.009, (0, 0.0, 0), rot=(0, 0, 0), arc=180, mat=M["rubber"], parent=hp_root)
    for s in (-1, 1): cyl("HPCup", 0.042, 0.035, (s * 0.085, -0.01, 0), rot=(0, 90, 0), mat=M["rubber"], parent=hp_root)
    return TY, TZ

def mic(M, name, base, tip, aim):
    """Boom-arm broadcast mic: clamp at base (on table edge), two arm segments, mic body at tip pointing to aim."""
    set_coll(coll("Mics"))
    base = Vector(base); tip = Vector(tip); aim = Vector(aim)
    cyl(name + "Clamp", 0.025, 0.08, base, mat=M["black_metal"])
    elbow = (base + tip) / 2 + Vector((0, 0, 0.28))
    for i, (a, b) in enumerate([(base + Vector((0, 0, 0.04)), elbow), (elbow, tip)]):
        d = b - a; c = cyl(f"{name}Arm{i}", 0.01, d.length, (a + b) / 2, mat=M["black_metal"], verts=10)
        c.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
        c2 = cyl(f"{name}ArmB{i}", 0.006, d.length * 0.95, (a + b) / 2 + Vector((0, 0, 0.025)), mat=M["black_metal"], verts=8)
        c2.rotation_euler = c.rotation_euler
    sphere(name + "Elbow", 0.02, elbow, mat=M["black_metal"])
    d = aim - tip; body = cyl(name + "Body", 0.032, 0.17, tip + d.normalized() * 0.06, mat=pbr(name + "MicMat", (0.03, 0.03, 0.03), rough=0.35, metal=0.5))
    body.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    g = sphere(name + "Grille", 0.034, tip + d.normalized() * 0.15, mat=pbr(name + "Grille", (0.05, 0.05, 0.05), rough=0.5, metal=0.7))
    g.scale = (1, 1, 1.0)
    torus(name + "Shock", 0.05, 0.004, tip + d.normalized() * 0.04, mat=M["black_metal"]).rotation_euler = body.rotation_euler

def chairs(M):
    set_coll(coll("Chairs"))
    out = []
    for name, x, rz in [("ChairJotha", -1.42, 58), ("ChairHez", 1.42, -58)]:
        root, parts = import_gltf(ph("ArmChair_01"), name, loc=(x, 0.15, 0), rot=(0, 0, rz), scale=1.12)
        for p in parts:
            if p.type != 'MESH': continue
            for i, ms in enumerate(p.data.materials):
                nm = burgundy(ms); p.data.materials[i] = nm
        out.append(root)
    return out

_BURG = {}
def burgundy(src):
    """Turn the grey upholstery of Poly Haven ArmChair_01 into burgundy leather, keep the dark wood."""
    if src.name in _BURG: return _BURG[src.name]
    m = src.copy(); m.name = src.name + "_Burgundy"; N = m.node_tree.nodes; L = m.node_tree.links
    b = [n for n in N if n.type == 'BSDF_PRINCIPLED'][0]
    link_in = b.inputs["Base Color"].links
    if link_in:
        srcsock = link_in[0].from_socket
        sep = N.new("ShaderNodeRGBToBW"); L.new(srcsock, sep.inputs[0])
        mask = N.new("ShaderNodeMapRange"); mask.inputs["From Min"].default_value = 0.08; mask.inputs["From Max"].default_value = 0.18
        L.new(sep.outputs[0], mask.inputs["Value"])
        tint = N.new("ShaderNodeMix"); tint.data_type = 'RGBA'; tint.blend_type = 'MULTIPLY'; tint.inputs["Factor"].default_value = 1
        L.new(srcsock, tint.inputs["A"]); tint.inputs["B"].default_value = (0.2, 0.018, 0.024, 1)
        mix = N.new("ShaderNodeMix"); mix.data_type = 'RGBA'
        L.new(mask.outputs["Result"], mix.inputs["Factor"]); L.new(srcsock, mix.inputs["A"]); L.new(tint.outputs["Result"], mix.inputs["B"])
        L.new(mix.outputs["Result"], b.inputs["Base Color"])
        # leather sheen: lower roughness on upholstery
        rr = N.new("ShaderNodeMapRange"); rr.inputs["To Min"].default_value = 0.6; rr.inputs["To Max"].default_value = 0.38
        L.new(mask.outputs["Result"], rr.inputs["Value"]); L.new(rr.outputs["Result"], b.inputs["Roughness"])
        b.inputs["Coat Weight"].default_value = 0.2
    _BURG[src.name] = m; return m

def props_misc(M):
    set_coll(coll("Misc"))
    import_gltf(ph("potted_plant_02"), "Plant", loc=(-3.75, 0.9, 0), rot=(0, 0, 30), scale=1.25)
    import_gltf(ph("vintage_oil_lamp"), "OilLamp", loc=(1.0, BACK - 0.35, 0), scale=0.0001)  # placeholder (hidden)

def lighting(M):
    set_coll(coll("Lights"))
    w = bpy.context.scene.world or bpy.data.worlds.new("World"); bpy.context.scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]; bg.inputs["Color"].default_value = (0.02, 0.012, 0.008, 1); bg.inputs["Strength"].default_value = 1.0
    k = light("KeyLight", 'AREA', 650, kelvin(3000), (-1.0, -3.2, 3.0), size=2.2); look_at(k, (0, 0.4, 1.0))
    f = light("FillLight", 'AREA', 180, kelvin(3600), (2.4, -3.4, 1.8), size=3.0); look_at(f, (0, 0.5, 1.0)); f.data.specular_factor = 0.0
    k.data.specular_factor = 0.5
    r1 = light("RimJotha", 'SPOT', 220, kelvin(2600), (-2.4, 2.4, 2.6), spot=40, size=0.3); look_at(r1, (-1.4, 0.15, 1.1))
    r2 = light("RimHez", 'SPOT', 220, kelvin(2600), (2.4, 2.4, 2.6), spot=40, size=0.3); look_at(r2, (1.4, 0.15, 1.1))
    cl = light("CeilingWarm", 'AREA', 120, kelvin(2500), (0, 0.5, 3.3), size=3.0); cl.rotation_euler = (0, 0, 0)
    sh = light("ShelfGlow", 'AREA', 60, kelvin(2500), (-3.5, 1.8, 2.8), size=1.2); look_at(sh, (-3.5, 3.0, 1.6))
    tl = light("TableGlow", 'POINT', 30, kelvin(2400), (0, 0.35, 1.05), size=0.2)

def build():
    M = materials()
    room(M); bookshelf(M); window(M); plaque(M); wall_right(M); fireplace(M)
    TY, TZ = table_and_props(M); chairs(M); props_misc(M); lighting(M)
    return M, TY, TZ
