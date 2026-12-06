"""Set the studio light energies, exposure, cove tint, desk props and optional cel look on the current blend.

    blender -b scene/caplanthe.blend -P scripts/apply_look_knobs.py -- --key 420 --graze 2400 --sides 700 --amber 700 --exposure 0 \
            [--cove 0..1] [--props 0|1] [--cel 0|1] [--mood 0|1 [--mood-sun-color R,G,B ...]]

--cove   0 = warm brown, 1 = cool gray-blue. Tints the 'CovePaper' material base colour and the world background
         (only when given; each is skipped if absent).
--props  0 hides the desk clutter (mug, books/LP_Books, notebooks, headphones, plant, and the procedural
         StackBook/Notebook stand-ins); 1 shows it again. Chairs, mics, hosts, cameras, lights, Cove, Slats
         and Table are never touched.
--cel    1 enables Spider-Verse–style cel shading in the compositor; 0 turns it off (default).
--mood   1 enables the mood-light look (scripts/apply_moodlight.py, tuned with --mood-* flags); 0 turns it off (default).
         It replaces --cel when both are 1.
"""
import bpy, sys, re, os

def arg(flag, default, cast=float):
    if flag not in sys.argv:
        return default
    return cast(sys.argv[sys.argv.index(flag) + 1])

ENERGY = {
    "KeySoft": arg("--key", 420.0),
    "WallGraze": arg("--graze", 2400.0),
    "WallSideL": arg("--sides", 700.0),
    "WallSideR": arg("--sides", 700.0),
    "UnderDesk": arg("--amber", 700.0),
}
scene = bpy.context.scene
scene.view_settings.exposure = arg("--exposure", 0.0)
missing = []
for name, energy in ENERGY.items():
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "LIGHT":
        missing.append(name)
        continue
    obj.data.energy = energy
    print(f"LOOK {name} {energy:.0f}")
print(f"LOOK exposure {scene.view_settings.exposure:.2f}")
if missing:
    print("LOOK missing " + " ".join(missing))

# ------------------------------------------------------------ cove tint
WARM = (0.090, 0.075, 0.065)      # warm brown (the build_studio CovePaper colour)
COOL = (0.065, 0.082, 0.105)      # cool gray-blue, similar luminance
COVE = arg("--cove", None)
if COVE is not None:
    k = min(1.0, max(0.0, COVE))
    col = tuple(WARM[i] + (COOL[i] - WARM[i]) * k for i in range(3))
    mat = bpy.data.materials.get("CovePaper")
    if mat is not None:
        mat.diffuse_color = (*col, 1.0)
        if mat.use_nodes:
            for node in mat.node_tree.nodes:
                if node.type == 'BSDF_PRINCIPLED':
                    node.inputs["Base Color"].default_value = (*col, 1.0)
        print(f"LOOK CovePaper cove={k:.2f}")
    else:
        print("LOOK missing CovePaper")
    world = scene.world
    if world is not None and world.use_nodes:
        # Dream presets drive Background.Color from a ramp; leave that link alone.
        if any(n.name.startswith("CaplantheBG_") for n in world.node_tree.nodes):
            print(f"LOOK World cove={k:.2f} (dream gradient kept)")
        else:
            bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
            if bg is not None:
                # keep the world's brightness: remember its original level once, then re-tint it
                if "knob_bg_lum" not in world:
                    c0 = bg.inputs["Color"].default_value
                    world["knob_bg_lum"] = 0.2126 * c0[0] + 0.7152 * c0[1] + 0.0722 * c0[2]
                lum = float(world["knob_bg_lum"])
                wl = 0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]
                bg.inputs["Color"].default_value = (*(c / wl * lum for c in col), 1.0)
                print(f"LOOK World cove={k:.2f}")

# ------------------------------------------------------------ props
PROPS = arg("--props", None, int)
# Prefixes: low-poly books are LP_Books; notebooks are LP_Notebook0 / LP_Notebook1.
CLUTTER_PREFIXES = (
    "Mug", "MugHandle", "Notebook", "NBCover", "StackBook", "Headphones", "Journal", "Pen", "Books",
    "LP_Mug", "LP_Book", "LP_Books", "LP_Note", "LP_Notebook", "LP_Plant", "LP_Headphones", "LP_HP",
)
def is_clutter(name):
    base = re.sub(r"\.\d+$", "", name)
    for p in CLUTTER_PREFIXES:
        if base == p or base.startswith(p) and (len(base) == len(p) or not base[len(p)].isalpha()):
            return True
    return False
if PROPS is not None:
    changed = []
    for o in bpy.data.objects:
        if is_clutter(o.name):
            hide = not PROPS
            o.hide_render = hide; o.hide_viewport = hide
            changed.append(o.name)
    print(f"LOOK props {'shown' if PROPS else 'hidden'}: {len(changed)} objects")

# ------------------------------------------------------------ spider-verse cel / mood-light look
CEL = arg("--cel", None, int)
MOOD = arg("--mood", None, int)       # mood-light look (apply_moodlight.py, knobs --mood-*); wins over --cel
if CEL is not None or MOOD is not None:
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    if MOOD is not None:
        from apply_moodlight import apply_looks
        apply_looks(cel=None if CEL is None else int(CEL) == 1, mood=int(MOOD) == 1)
    else:
        from apply_cel import apply_cel
        apply_cel(int(CEL) == 1)

bpy.ops.wm.save_mainfile()
print("LOOK saved")
