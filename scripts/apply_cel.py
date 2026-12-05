"""Toggle a Spider-Verse–style cel look on the current blend (compositor + view).

  blender -b scene/caplanthe.blend -P scripts/apply_cel.py -- --cel 0|1

Off (default) restores a passthrough compositor and the previous view transform.
On builds a posterize + ink-line + mild chromatic stack named CaplantheCel_*.
"""
import bpy, sys

NODE_PREFIX = "CaplantheCel_"
STATE_KEY = "caplanthe_cel"


def arg(flag, default=None, cast=str):
    if flag not in sys.argv:
        return default
    i = sys.argv.index(flag)
    if i + 1 >= len(sys.argv):
        return default
    return cast(sys.argv[i + 1])


def _purge_cel_nodes(nt):
    for n in list(nt.nodes):
        if n.name.startswith(NODE_PREFIX):
            nt.nodes.remove(n)


def _ensure_io(nt):
    rl = next((n for n in nt.nodes if n.type == "R_LAYERS"), None)
    if rl is None:
        rl = nt.nodes.new("CompositorNodeRLayers")
        rl.location = (-900, 200)
    comp = next((n for n in nt.nodes if n.type == "COMPOSITE"), None)
    if comp is None:
        comp = nt.nodes.new("CompositorNodeComposite")
        comp.location = (900, 200)
    viewer = next((n for n in nt.nodes if n.type == "VIEWER"), None)
    return rl, comp, viewer


def _clear_input_links(nt, node):
    for sock in node.inputs:
        for link in list(sock.links):
            nt.links.remove(link)


def _disable_cel(scene):
    scene.use_nodes = True
    nt = scene.node_tree
    _purge_cel_nodes(nt)
    rl, comp, viewer = _ensure_io(nt)
    _clear_input_links(nt, comp)
    nt.links.new(rl.outputs["Image"], comp.inputs["Image"])
    if viewer is not None:
        _clear_input_links(nt, viewer)
        nt.links.new(rl.outputs["Image"], viewer.inputs["Image"])
    prev = scene.get(STATE_KEY + "_view")
    if prev:
        try:
            scene.view_settings.view_transform = prev
        except TypeError:
            pass
    if STATE_KEY + "_view" in scene:
        del scene[STATE_KEY + "_view"]
    scene[STATE_KEY] = 0
    # Soften EEVEE shadows again when leaving cel.
    eevee = getattr(scene, "eevee", None)
    if eevee is not None and hasattr(eevee, "shadow_ray_count"):
        pass
    print("CEL off")


def _math(nt, op, a=None, b=0.0, loc=(0, 0), name="Math"):
    n = nt.nodes.new("CompositorNodeMath")
    n.name = NODE_PREFIX + name
    n.operation = op
    n.location = loc
    if a is not None:
        nt.links.new(a, n.inputs[0])
    n.inputs[1].default_value = float(b)
    return n


def _enable_cel(scene):
    scene.use_nodes = True
    nt = scene.node_tree
    _purge_cel_nodes(nt)
    rl, comp, viewer = _ensure_io(nt)
    _clear_input_links(nt, comp)
    if viewer is not None:
        _clear_input_links(nt, viewer)

    if STATE_KEY + "_view" not in scene:
        scene[STATE_KEY + "_view"] = scene.view_settings.view_transform
    try:
        scene.view_settings.view_transform = "Standard"
    except TypeError:
        pass
    scene.view_settings.look = "None"

    # --- posterize value in HSV (comic flat bands) ---------------------------------
    sep = nt.nodes.new("CompositorNodeSeparateColor")
    sep.name = NODE_PREFIX + "SepHSV"
    sep.mode = "HSV"
    sep.location = (-620, 220)
    nt.links.new(rl.outputs["Image"], sep.inputs["Image"])

    levels = 6.0
    mul = _math(nt, "MULTIPLY", sep.outputs["Blue"], levels, (-420, 40), "VMul")  # V is Blue in HSV mode
    rnd = _math(nt, "ROUND", mul.outputs["Value"], 0.0, (-240, 40), "VRound")
    div = _math(nt, "DIVIDE", rnd.outputs["Value"], levels, (-60, 40), "VDiv")

    # Lift midtones so hosts stay readable after banding: V * 0.88 + 0.10
    lift = nt.nodes.new("CompositorNodeMath")
    lift.name = NODE_PREFIX + "VLift"
    lift.operation = "MULTIPLY_ADD"
    lift.location = (100, 40)
    nt.links.new(div.outputs["Value"], lift.inputs[0])
    lift.inputs[1].default_value = 0.88
    lift.inputs[2].default_value = 0.10

    sat_boost = _math(nt, "MULTIPLY", sep.outputs["Green"], 1.20, (-420, 200), "SBoost")
    sat_clip = _math(nt, "MINIMUM", sat_boost.outputs["Value"], 1.0, (-240, 200), "SClip")

    comb = nt.nodes.new("CompositorNodeCombineColor")
    comb.name = NODE_PREFIX + "CombHSV"
    comb.mode = "HSV"
    comb.location = (280, 220)
    nt.links.new(sep.outputs["Red"], comb.inputs["Red"])          # H
    nt.links.new(sat_clip.outputs["Value"], comb.inputs["Green"])  # S
    nt.links.new(lift.outputs["Value"], comb.inputs["Blue"])       # V

    # --- thin ink lines from Sobel (multiply, not a full black replace) -------------
    bw = nt.nodes.new("CompositorNodeRGBToBW")
    bw.name = NODE_PREFIX + "BW"
    bw.location = (-620, -80)
    nt.links.new(rl.outputs["Image"], bw.inputs["Image"])

    sobel = nt.nodes.new("CompositorNodeFilter")
    sobel.name = NODE_PREFIX + "Sobel"
    sobel.filter_type = "SOBEL"
    sobel.location = (-420, -80)
    sobel.inputs["Fac"].default_value = 0.85
    nt.links.new(bw.outputs["Val"], sobel.inputs["Image"])

    edge_mul = _math(nt, "MULTIPLY", sobel.outputs["Image"], 2.4, (-220, -80), "EdgeMul")
    edge_gt = _math(nt, "GREATER_THAN", edge_mul.outputs["Value"], 0.38, (-40, -80), "EdgeGate")
    edge_amt = _math(nt, "MULTIPLY", edge_gt.outputs["Value"], 0.70, (120, -80), "EdgeAmt")

    line_mix = nt.nodes.new("CompositorNodeMixRGB")
    line_mix.name = NODE_PREFIX + "LineMix"
    line_mix.blend_type = "MULTIPLY"
    line_mix.location = (480, 160)
    nt.links.new(comb.outputs["Image"], line_mix.inputs[1])
    line_mix.inputs[2].default_value = (0.12, 0.11, 0.14, 1.0)
    nt.links.new(edge_amt.outputs["Value"], line_mix.inputs["Fac"])

    # --- mild RGB split (comic print mis-register) ---------------------------------
    sep_rgb = nt.nodes.new("CompositorNodeSeparateColor")
    sep_rgb.name = NODE_PREFIX + "SepRGB"
    sep_rgb.mode = "RGB"
    sep_rgb.location = (680, 160)
    nt.links.new(line_mix.outputs["Image"], sep_rgb.inputs["Image"])

    tr_r = nt.nodes.new("CompositorNodeTranslate")
    tr_r.name = NODE_PREFIX + "ShiftR"
    tr_r.location = (880, 260)
    tr_r.inputs["X"].default_value = 0.8
    tr_r.inputs["Y"].default_value = 0.0
    nt.links.new(sep_rgb.outputs["Red"], tr_r.inputs["Image"])

    tr_b = nt.nodes.new("CompositorNodeTranslate")
    tr_b.name = NODE_PREFIX + "ShiftB"
    tr_b.location = (880, 40)
    tr_b.inputs["X"].default_value = -0.8
    tr_b.inputs["Y"].default_value = 0.3
    nt.links.new(sep_rgb.outputs["Blue"], tr_b.inputs["Image"])

    comb_rgb = nt.nodes.new("CompositorNodeCombineColor")
    comb_rgb.name = NODE_PREFIX + "CombRGB"
    comb_rgb.mode = "RGB"
    comb_rgb.location = (1100, 160)
    nt.links.new(tr_r.outputs["Image"], comb_rgb.inputs["Red"])
    nt.links.new(sep_rgb.outputs["Green"], comb_rgb.inputs["Green"])
    nt.links.new(tr_b.outputs["Image"], comb_rgb.inputs["Blue"])

    sat = nt.nodes.new("CompositorNodeHueSat")
    sat.name = NODE_PREFIX + "Pop"
    sat.location = (1300, 160)
    sat.inputs["Saturation"].default_value = 1.12
    sat.inputs["Value"].default_value = 1.06
    nt.links.new(comb_rgb.outputs["Image"], sat.inputs["Image"])

    nt.links.new(sat.outputs["Image"], comp.inputs["Image"])
    if viewer is not None:
        nt.links.new(sat.outputs["Image"], viewer.inputs["Image"])

    scene[STATE_KEY] = 1
    print("CEL on (spider-verse)")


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
