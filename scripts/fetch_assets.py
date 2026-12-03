"""Download CC0 assets from Poly Haven (https://polyhaven.com, CC0 licence) into assets/."""
import json, os, urllib.request, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
MODELS = ["ArmChair_01", "WoodenTable_01", "book_encyclopedia_set_01", "decorative_book_set_01",
          "mantel_clock_01", "fancy_picture_frame_01", "fancy_picture_frame_02", "standing_picture_frame_01",
          "standing_picture_frame_02", "vintage_oil_lamp", "desk_lamp_arm_01", "wooden_bookshelf_worn",
          "vintage_radio_transceiver", "potted_plant_02", "brass_candleholders", "Rockingchair_01",
          "vintage_cabinet_01", "chinese_armchair", "GreenChair_01", "mid_century_lounge_chair"]
TEXTURES = ["dark_wooden_planks", "red_brick_03", "wood_table_001", "fabric_pattern_07", "brown_planks_09",
            "worn_planks", "rough_wood"]
HDRIS = ["dikhololo_night", "potsdamer_platz"]
def get(url, dst):
    if os.path.exists(dst): return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "caplanthe-poc"})
    with urllib.request.urlopen(req) as r, open(dst, "wb") as f: f.write(r.read())
def api(asset):
    req = urllib.request.Request(f"https://api.polyhaven.com/files/{asset}", headers={"User-Agent": "caplanthe-poc"})
    return json.load(urllib.request.urlopen(req))
which = sys.argv[1:] or ["models", "textures", "hdris"]
if "models" in which:
    for m in MODELS:
        try:
            g = api(m)["gltf"]["1k"]["gltf"]; d = os.path.join(ROOT, "models", m)
            get(g["url"], os.path.join(d, m + ".gltf"))
            for rel, inc in g["include"].items(): get(inc["url"], os.path.join(d, rel))
            print("ok", m)
        except Exception as e: print("FAIL", m, e)
if "textures" in which:
    for t in TEXTURES:
        try:
            f = api(t); d = os.path.join(ROOT, "textures", t)
            for key, name in [("Diffuse", "diff"), ("nor_gl", "nor"), ("Rough", "rough")]:
                if key in f: get(f[key]["1k"]["jpg"]["url"], os.path.join(d, f"{name}.jpg"))
            print("ok", t)
        except Exception as e: print("FAIL", t, e)
if "hdris" in which:
    for h in HDRIS:
        try:
            f = api(h); get(f["hdri"]["2k"]["hdr"]["url"], os.path.join(ROOT, "hdri", h + ".hdr")); print("ok", h)
        except Exception as e: print("FAIL", h, e)
