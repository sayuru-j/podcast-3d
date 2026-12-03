"""Meshy AI characters (Jotha + Hez) seated at the table.  CAPLANTHE_CHARS=meshy (default) | procedural.

assets/meshy/jotha.fbx (T-pose, white shirt) and hez.fbx (A-pose, black sweater) are Meshy rigs with 24
Mixamo-style bones.  We keep their baked textures and shading, parent each armature to <Tag>_Root (same LAYOUT
as before) and seat them with IK: arm IK -> <Tag>_WristL/R targets on the table, leg IK -> <Tag>_FootL/R targets
on the floor, hands aimed flat along the table.  Face: shape keys on the body mesh (Half/Open/O/Wide/Smile/
BrowUp/BrowFrown/Blink, see meshy_face.py) driven by the same <Tag>_Root custom props as the procedural rig.
Pipeline empties (<Tag>_HeadPiv, _MouthPiv, _NeckPiv, ...) are bone-parented so cameras/mics/gaze still work."""
import bpy, math, os
from mathutils import Vector, Matrix
from lib import *

MESHY = os.path.join(ROOT, "assets", "meshy")
PROPS = ["mouth_half", "mouth_open", "mouth_o", "mouth_wide", "smile", "brow_up", "brow_frown", "blink"]
import glob as _glob
def _sit(d):
    f = sorted(_glob.glob(os.path.join(MESHY, "seated", d, "*.fbx")))
    return os.path.relpath(f[0], MESHY) if f else None
# seated Mixamo 'Chair Sit Idle' exports (preferred) - fall back to the T/A-pose rigs
CFG = {
    "Jotha": dict(file=_sit("jotha_sit") or "jotha.fbx", base_fix=None, phase=0.0),
    "Hez": dict(file=_sit("hez_sit") or "hez.fbx", base_fix="seated/hez_sit/baseColor_label_fixed.png", phase=1.3),
}
# Upright part of the 60 fps Mixamo 'Chair Sit Idle' clip: it starts upright, leans deep forward (src ~90-530) and
# comes back; 641 == 1 (the clip loops), so src 575..641 -> 1..61 is ONE continuous upright range.  The old
# ((541,641),(1,81)) join closed the loop from src 80 (already leaning in) back to src 541 (still coming out):
# a ~20 deg one-frame pop on Hips/Spine/neck/Head every loop (Hez at Blender frame 101->102, Jotha 179->180).
IDLE_RANGE = (575, 61)      # src start (before the wrap) .. src end (after the wrap)
IDLE_XFADE = 24             # src frames crossfaded into the frames just before IDLE_RANGE[0] -> seamless loop close
IDLE_SPEED = float(os.environ.get("CAPLANTHE_IDLE_SPEED", "0.5"))   # 1 = real time; 0.5 = calmer, ~4.2 s loop (101 frames @ 24 fps)
SRC_FPS = 60.0; SRC_END = 641
# seated pose (root space: character faces -Y, its left is +X)
POSE = dict(reach=0.68, hand_fwd=0.18, hand_lat=0.10, shoulder_drop=18.0, back=0.13, hip_above_seat=0.04, hip_above_seat_sit=0.1, max_butt=0.50, lean=22, wrist=(0.19, -0.37, 0.035), elbow_pole=(0.55, 0.25, 0.55),
            foot=(0.13, -0.36, 0.09), knee_pole=(0.13, -1.2, 0.9), arm_pole_angle=-90, leg_pole_angle=-90)

def seat_height(loc):
    dg = bpy.context.evaluated_depsgraph_get()
    hit, p, n, i, o, m = bpy.context.scene.ray_cast(dg, Vector((loc[0], loc[1], 2.5)), Vector((0, 0, -1)))
    return p.z if hit else 0.45

def empty(name, loc, parent, size=0.04):
    e = bpy.data.objects.new(name, None); link(e); e.empty_display_size = size; e.parent = parent; e.location = loc
    return e

def bone_child(name, arm, bone, world_pos):
    e = bpy.data.objects.new(name, None); link(e); e.empty_display_size = 0.03
    bpy.context.view_layer.update()
    e.parent = arm; e.parent_type = 'BONE'; e.parent_bone = bone
    pb = arm.pose.bones[bone]
    bone_mw = arm.matrix_world @ pb.matrix @ Matrix.Translation((0, pb.bone.length, 0))   # BONE parenting is relative to the tail
    e.matrix_parent_inverse = bone_mw.inverted(); e.matrix_world = Matrix.Translation(world_pos)
    return e

def import_char(tag, cfg):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=os.path.join(MESHY, cfg["file"]))
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == 'ARMATURE'); body = next(o for o in new if o.type == 'MESH')
    for o in new:
        if o.type == 'MESH' and o.animation_data: o.animation_data_clear()
    arm.name = f"{tag}_Rig"; arm.data.name = f"{tag}_RigData"; body.name = f"{tag}_Body"; body.data.name = f"{tag}_BodyMesh"
    for o in new:
        for c in list(o.users_collection): c.objects.unlink(o)
        link(o)
    fdir = os.path.dirname(os.path.join(MESHY, cfg["file"]))
    ext = {}                                    # Meshy's loose texture files next to the FBX (keeps the .blend small)
    for fn in os.listdir(fdir):
        if not fn.lower().endswith(".png") or "fixed" in fn: continue
        low = fn.lower()
        kind = "normal" if "_normal" in low else "roughness" if "_roughness" in low else "metallic" if "_metallic" in low else "basecolor"
        ext[kind] = os.path.join(fdir, fn)
    for m in body.data.materials:
        m.name = f"{tag}_Meshy"
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image:
                low = n.image.name.lower(); kind = next((k for k in ("normal", "roughness", "metallic") if k in low), "basecolor")
                if kind in ext:
                    old = n.image; cs = old.colorspace_settings.name
                    n.image = bpy.data.images.load(ext[kind], check_existing=True); n.image.colorspace_settings.name = cs
                    if old.users == 0: bpy.data.images.remove(old)
        for n in m.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image:
                n.image.name = f"{tag}_{n.image.name}"
                if cfg["base_fix"] and "baseColor" in n.image.name and os.path.exists(os.path.join(MESHY, cfg["base_fix"])):
                    n.image = bpy.data.images.load(os.path.join(MESHY, cfg["base_fix"])); n.image.name = f"{tag}_baseColor_fixed"
    return arm, body

def _src_time(u):
    """Continuous loop parameter u (src frames from IDLE_RANGE[0]) -> src frame, wrapping SRC_END -> 1."""
    a0 = IDLE_RANGE[0]; t = a0 + u
    return t - (SRC_END - 1) if t >= SRC_END else t

def make_idle(arm, tag, fps, phase_s):
    """Rebuild the sit-idle take as a seamless loop of its single continuous upright range, resampled at every scene
    frame and put on an NLA track (cycled), so render_chunk's head nods/look-at can COMBINE on top as the active action.
    Loop close: the last IDLE_XFADE src frames blend (smoothstep) into the src frames just before the start, so the
    final key equals the first; quaternion signs are kept continuous per bone (no q/-q flips)."""
    ad = arm.animation_data; src = ad.action if ad else None
    if src is None: return None
    act = bpy.data.actions.new(f"{tag}_SitIdle")
    L = (SRC_END - IDLE_RANGE[0]) + (IDLE_RANGE[1] - 1)            # loop length in src frames
    step = SRC_FPS / fps * IDLE_SPEED                              # src frames per scene frame
    n = max(2, int(round(L / step))); step = L / n                 # whole number of scene frames per loop
    K = IDLE_XFADE
    def sample(fc, u):
        v = fc.evaluate(_src_time(u))
        if u > L - K:                                              # crossfade into the pre-start frames
            x = (u - (L - K)) / K; w = x * x * (3 - 2 * x)
            v = (1 - w) * v + w * fc.evaluate(IDLE_RANGE[0] - (L - u))
        return v
    groups = {}
    for fc in src.fcurves:
        if not fc.data_path.startswith("pose.bones"): continue        # drop object-level transforms
        groups.setdefault(fc.data_path, {})[fc.array_index] = fc
    for path, comps in groups.items():
        idx = sorted(comps)
        vals = [[sample(comps[i], j * step) for i in idx] for j in range(n)]
        vals.append(list(vals[0]))                                     # closing key == first key
        if path.endswith("rotation_quaternion") and len(idx) == 4:
            for j in range(1, len(vals)):                              # sign continuity
                if sum(p * q for p, q in zip(vals[j - 1], vals[j])) < 0: vals[j] = [-x for x in vals[j]]
            if sum(p * q for p, q in zip(vals[-2], vals[0])) < 0: print("IDLE warn: loop-close sign", tag, path)
            vals[-1] = list(vals[0])
        grp = comps[idx[0]].group.name if comps[idx[0]].group else ""
        for k, i in enumerate(idx):
            nf = act.fcurves.new(path, index=i, action_group=grp)
            nf.keyframe_points.add(n + 1)
            co = []
            for j in range(n + 1): co += [float(j), vals[j][k]]
            nf.keyframe_points.foreach_set("co", co)
            nf.keyframe_points.foreach_set("interpolation", [1] * (n + 1))   # LINEAR
            nf.modifiers.new('CYCLES'); nf.update()
    ad.action = None
    tr = ad.nla_tracks.new(); tr.name = "SitIdle"
    off = (phase_s * fps) % n
    st = tr.strips.new("SitIdle", -n * 4, act)
    st.action_frame_start = off; st.action_frame_end = off + 400000; st.frame_end = st.frame_start + 400000
    st.blend_type = 'REPLACE'; st.extrapolation = 'HOLD'
    ad.action_blend_type = 'COMBINE'        # active action (head nods/turns from render_chunk) is layered on top
    bpy.data.actions.remove(src)
    print(f"IDLE {tag}: src {IDLE_RANGE[0]}..{SRC_END}->1..{IDLE_RANGE[1]} ({L} src fr), {n} scene fr/loop @ {fps} fps, speed {IDLE_SPEED}, phase {off:.1f}")
    return act

def ik(arm, bone, target, pole, chain, pole_angle):
    c = arm.pose.bones[bone].constraints.new('IK'); c.target = target; c.pole_target = pole
    c.chain_count = chain; c.pole_angle = math.radians(pole_angle); c.use_stretch = False
    return c

def _deformed_verts(body):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg); mw = ev.matrix_world
    me = ev.to_mesh(); vs = [mw @ v.co for v in me.vertices]; ev.to_mesh_clear()
    return vs

_SHOE_CACHE = {}
def _shoe_ids(body, B):
    """Vertex indices whose strongest skin weight is this side's Foot or ToeBase bone = the shoe (cached)."""
    key = (body.name, B)
    if key not in _SHOE_CACHE:
        vg = {g.index: g.name for g in body.vertex_groups}; names = {f"{B}Foot", f"{B}ToeBase"}; ids = []
        for v in body.data.vertices:
            if v.groups:
                w = max(v.groups, key=lambda g: g.weight)
                if vg.get(w.group) in names: ids.append(v.index)
        _SHOE_CACHE[key] = ids
    return _SHOE_CACHE[key]

def _sole_z(verts, arm, B, body=None):
    """Lowest point of the shoe mesh (skin-weighted to Foot/ToeBase) after pose + IK.  The old version took the
    verts nearest the ankle/toe bone tails, which sit INSIDE the shoe, so the sole was never found and the shoes
    ended up 9-12 cm under the floor."""
    if body is not None:
        zs = sorted(verts[i].z for i in _shoe_ids(body, B))
        if zs: return zs[max(0, int((len(zs) - 1) * 0.01))]
    head = arm.matrix_world @ arm.pose.bones[f"{B}Foot"].head
    toe = arm.matrix_world @ arm.pose.bones[f"{B}ToeBase"].tail
    ranked = sorted(verts, key=lambda v: min((v - head).length, (v - toe).length))[:50]
    zs = sorted(v.z for v in ranked)
    return zs[max(0, int((len(zs) - 1) * 0.08))]

def _pelvis_underside(arm, verts):
    """Low edge of the pelvis mesh. Hez's sits ~15 cm under the hip bone, Jotha's ~6 cm."""
    hip = arm.matrix_world @ arm.pose.bones["Hips"].head
    zs = sorted(v.z for v in verts if (v - hip).length < 0.16 and v.z < hip.z - 0.02)
    if not zs:
        return None
    return zs[max(0, int((len(zs) - 1) * 0.08))]

def _cushion_top(ch):
    """Median of the upward seat-pan faces. Skips the backrest crown and the armrest tops."""
    mw = ch.matrix_world; nmat = mw.to_3x3(); zs = []
    for poly in ch.data.polygons:
        n = (nmat @ poly.normal).normalized()
        if n.z < 0.85:
            continue
        z = (mw @ poly.center).z
        if 0.36 < z < 0.62:
            zs.append(z)
    if not zs:
        return None
    zs.sort()
    return zs[len(zs) // 2]

def _fit_chair(tag, arm, body):
    """Drop the cushion until it sits just under the pelvis. Never raise it (that drives it into the thighs)."""
    ch = bpy.data.objects.get(f"LP_Chair{tag}")
    if ch is None:
        return
    bpy.context.view_layer.update()
    butt = _pelvis_underside(arm, _deformed_verts(body)); seat = _cushion_top(ch)
    if butt is None or not seat:
        print("CHAIRFIT", tag, "skip", butt, seat); return
    target = butt - 0.01
    if os.environ.get("CAPLANTHE_CHAIR", "tripod") != "armchair" and abs(target - seat) > 0.005:
        # tripod: the small round seat can come up to meet the pelvis too (no wide cushion to bury the thighs)
        target = min(target, seat + 0.08)
        ch.scale.z *= target / seat
        print(f"CHAIRFIT {tag} butt={butt:.3f} seat={seat:.3f} -> {target:.3f} (tripod)")
    elif target < seat - 0.005:
        ch.scale.z *= target / seat
        print(f"CHAIRFIT {tag} butt={butt:.3f} seat={seat:.3f} -> {target:.3f}")
    else:
        print(f"CHAIRFIT {tag} butt={butt:.3f} seat={seat:.3f} clear")

def _plant_feet(tag, root, arm, body):
    """Leg IK so each shoe sole rests on the floor. Hips stay put — the sit has enough knee bend to reach."""
    bpy.context.view_layer.update()
    verts = _deformed_verts(body)
    targets = {}
    for side, B in (("L", "Left"), ("R", "Right")):
        tail = arm.matrix_world @ arm.pose.bones[f"{B}Leg"].tail
        sole = _sole_z(verts, arm, B, body)
        target = Vector((tail.x, tail.y, tail.z - (sole - 0.004)))
        ft = empty(f"{tag}_Foot{side}", root.matrix_world.inverted() @ target, root)
        hip_w = arm.matrix_world @ arm.pose.bones[f"{B}UpLeg"].head
        knee_w = arm.matrix_world @ arm.pose.bones[f"{B}Leg"].head
        kd = knee_w - (hip_w + tail) / 2
        if kd.length < 1e-5:
            kd = root.matrix_world.to_3x3() @ Vector((0, -1, 0.2))
        pole = empty(f"{tag}_KneePole{side}", root.matrix_world.inverted() @ (knee_w + kd.normalized() * 0.5), root)
        ik(arm, f"{B}Leg", ft, pole, 2, POSE["leg_pole_angle"])
        targets[side] = (ft, B)
    # the foot bone pitches as the shin reaches, so correct a few times until each sole touches the floor (~3 mm)
    for _ in range(4):
        bpy.context.view_layer.update()
        verts = _deformed_verts(body); moved = 0.0
        for side, (ft, B) in targets.items():
            err = _sole_z(verts, arm, B, body) - 0.003
            if abs(err) > 0.0007: ft.location.z -= err; moved += abs(err)
        if moved < 0.001: break
    # hold the planted foot/toe orientation in world space: the sit-idle clip pitches the feet, which pushed the toes
    # 2-3 cm through the floor on some frames (min-z check over the whole loop)
    bpy.context.view_layer.update()
    for side, (ft, B) in targets.items():
        for bn in (f"{B}Foot", f"{B}ToeBase"):
            pb = arm.pose.bones[bn]; e = empty(f"{tag}_{bn}_Hold", (0, 0, 0), root, 0.03)
            e.matrix_world = arm.matrix_world @ pb.matrix; e.scale = (1, 1, 1)
            c = pb.constraints.new('COPY_ROTATION'); c.target = e; c.target_space = 'WORLD'; c.owner_space = 'WORLD'
    bpy.context.view_layer.update()
    verts = _deformed_verts(body)
    for side, (ft, B) in targets.items():
        sole = _sole_z(verts, arm, B, body)
        tail = arm.matrix_world @ arm.pose.bones[f"{B}Leg"].tail
        print(f"FOOT {tag} {side} shoe_sole={sole:.4f} ankle_err={(tail - ft.matrix_world.translation).length:.3f} body_minz={min(v.z for v in verts):.4f}")

def _on_table(p, tag):
    """Clamp a world point onto this host's half of the table top."""
    z = p.z
    x0, x1 = (-0.68, -0.08) if tag == "Jotha" else (0.08, 0.68)
    return Vector((min(x1, max(x0, p.x)), min(0.28, max(-0.34, p.y)), z))

def _hand_local(tag, root, arm, side, B, table_h):
    """Wrist on the table, in front of this shoulder, inside the arm's reach."""
    up = arm.pose.bones[f"{B}Arm"]; fa = arm.pose.bones[f"{B}ForeArm"]
    sh = arm.matrix_world @ up.head
    reach = ((arm.matrix_world @ up.tail) - sh).length + ((arm.matrix_world @ fa.tail) - (arm.matrix_world @ fa.head)).length
    budget = reach * POSE["reach"]
    fwd = (root.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
    lat = (root.matrix_world.to_3x3() @ Vector((1 if side == "L" else -1, 0, 0))).normalized()
    z = table_h + POSE["wrist"][2]
    natural = _on_table(sh + fwd * POSE["hand_fwd"] + lat * POSE["hand_lat"], tag); natural.z = z
    if (natural - sh).length <= budget:
        aim = natural
    else:
        aim = None; best = 1e9
        for ix in range(-8, 9):
            for iy in range(-5, 6):
                p = _on_table(Vector((ix * 0.08, iy * 0.06, z)), tag)
                if (p - sh).length <= budget and (p - natural).length < best:
                    best = (p - natural).length; aim = p
        if aim is None:
            aim = natural
    aim.z = z
    d = aim - sh
    if d.length > budget:
        room = budget * budget - d.z * d.z
        horiz = math.hypot(d.x, d.y)
        if room <= 0 or horiz < 1e-6:
            aim = Vector((sh.x, sh.y, z))          # can't reach this height in that direction
        else:
            sc = math.sqrt(room) / horiz
            aim = Vector((sh.x + d.x * sc, sh.y + d.y * sc, z))
    print(f"HAND {tag} {side} dist={(aim - sh).length:.3f} budget={budget:.3f} at=({aim.x:.2f},{aim.y:.2f})")
    return root.matrix_world.inverted() @ aim

def _drop_shoulders(arm, deg):
    """Rest the clavicles down/back: rotate each Shoulder bone about whichever local axis lowers the arm root."""
    if not deg:
        return
    for B in ("Left", "Right"):
        sh = arm.pose.bones[f"{B}Shoulder"]; arm_b = arm.pose.bones[f"{B}Arm"]
        sh.rotation_mode = 'XYZ'; best = None
        sh.rotation_euler = (0, 0, 0); bpy.context.view_layer.update(); bpy.context.view_layer.update(); z0 = (arm.matrix_world @ arm_b.head).z
        for ax in (0, 1, 2):
            for sg in (1, -1):
                e = [0.0, 0.0, 0.0]; e[ax] = math.radians(deg) * sg
                sh.rotation_euler = e; bpy.context.view_layer.update()
                dz = (arm.matrix_world @ arm_b.head).z - z0
                if best is None or dz < best[0]:
                    best = (dz, tuple(e))
        sh.rotation_euler = best[1]; bpy.context.view_layer.update()
        print(f"SHOULDER {arm.name} {B} drop dz={best[0]:+.3f} rot={tuple(round(math.degrees(x)) for x in best[1])}")

def build(TY, TZ, layout, table_h, M=None):
    import build_set
    set_coll(coll("Characters"))
    out = {}
    for tag, cfg in CFG.items():
        L = layout[tag]
        root = bpy.data.objects.new(f"{tag}_Root", None); link(root); root.empty_display_size = 0.25
        root.location = L["loc"]; root.rotation_euler = (0, 0, math.radians(L["rot"]))
        for p in PROPS: root[p] = 0.0
        bpy.context.view_layer.update()
        try:
            from build_props_lowpoly import CHAIR_BACK as _cb
        except Exception:
            _cb = 0.24
        S = seat_height((L["loc"][0] - math.sin(math.radians(L["rot"])) * _cb, L["loc"][1] + math.cos(math.radians(L["rot"])) * _cb))
        print("SEAT", tag, S)
        fps = bpy.context.scene.render.fps     # read BEFORE the FBX import: the importer switches the scene to the file's 60 fps
        arm, body = import_char(tag, cfg)
        bpy.context.scene.render.fps = fps; bpy.context.scene.render.fps_base = 1.0
        arm.parent = root
        seated = make_idle(arm, tag, fps, cfg["phase"]) is not None and "seated" in cfg["file"]
        if not seated and arm.animation_data: arm.animation_data_clear()
        for pb in arm.pose.bones:
            if not seated: pb.rotation_mode = 'XYZ'
        if seated:
            bpy.context.scene.frame_set(1); bpy.context.view_layer.update()
            RI = root.matrix_world.inverted()
            hips = RI @ (arm.matrix_world @ arm.pose.bones["Hips"].head)
            feet = min((RI @ (arm.matrix_world @ arm.pose.bones[b].tail)).z for b in ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"))
            arm.location = arm.location + Vector((-hips.x, POSE["back"] - hips.y, 0.03 - feet))   # centre on the chair; soles are planted afterwards
            bpy.context.view_layer.update()
            butt = _pelvis_underside(arm, _deformed_verts(body))
            if butt and butt > POSE["max_butt"]:      # long-legged sit (Jotha) -> lower the hips, leg IK bends the knees more
                arm.location.z -= butt - POSE["max_butt"]; bpy.context.view_layer.update()
                print(f"HIPDROP {tag} {butt - POSE['max_butt']:.3f}")
            _fit_chair(tag, arm, body)          # Hez's pelvis hangs lower on the bone than Jotha's — a fixed hip offset sinks him
            _plant_feet(tag, root, arm, body)
            _drop_shoulders(arm, POSE["shoulder_drop"])
        else:
            hipj = arm.data.bones["LeftUpLeg"].head_local.z * arm.scale.z
            arm.location = (0, POSE["back"], S + POSE["hip_above_seat"] - hipj)
            arm.pose.bones["Spine02"].rotation_euler.x = math.radians(POSE["lean"])
            arm.pose.bones["neck"].rotation_euler.x = math.radians(-POSE["lean"] * 0.5)
            arm.pose.bones["Head"].rotation_euler.x = math.radians(-POSE["lean"] * 0.4)
        for side, sx in (("L", 1), ("R", -1)):
            B = "Left" if side == "L" else "Right"
            w = POSE["wrist"]
            hand = _hand_local(tag, root, arm, side, B, table_h) if seated else (sx * w[0], w[1], table_h + w[2])
            wt = empty(f"{tag}_Wrist{side}", hand, root)
            if seated:   # elbow hangs down, a little out and back from the shoulder -> relaxed bend
                shw = arm.matrix_world @ arm.pose.bones[f"{B}Arm"].head
                lat = (root.matrix_world.to_3x3() @ Vector((sx, 0, 0))).normalized(); fw = (root.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
                pw = shw + lat * 0.22 - fw * 0.15 + Vector((0, 0, -0.55))
                pole = empty(f"{tag}_ElbowPole{side}", root.matrix_world.inverted() @ pw, root)
            else:
                ep = POSE["elbow_pole"]; pole = empty(f"{tag}_ElbowPole{side}", (sx * ep[0], ep[1], ep[2]), root)
            ik(arm, f"{B}ForeArm", wt, pole, 2, POSE["arm_pole_angle"])
            aim = empty(f"{tag}_HandAim{side}", (0, -0.25, -0.03), wt)
            dt = arm.pose.bones[f"{B}Hand"].constraints.new('DAMPED_TRACK'); dt.target = aim; dt.track_axis = 'TRACK_Y'
            if not seated:      # seated soles are planted by _plant_feet
                f = POSE["foot"]; ft = empty(f"{tag}_Foot{side}", (sx * f[0], f[1], f[2]), root)
                kp = POSE["knee_pole"]; kpo = empty(f"{tag}_KneePole{side}", (sx * kp[0], kp[1], kp[2]), root)
                ik(arm, f"{B}Leg", ft, kpo, 2, POSE["leg_pole_angle"])
        bpy.context.view_layer.update()
        # pipeline reference empties, bone-parented
        mw = arm.matrix_world
        hb = arm.pose.bones["Head"]; head_c = mw @ (hb.head + (hb.tail - hb.head) * 0.45)
        fwd = (root.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized()
        refs = {"HeadPiv": ("Head", head_c), "NeckPiv": ("neck", mw @ arm.pose.bones["neck"].head),
                "Spine": ("Spine01", mw @ arm.pose.bones["Spine01"].head), "Hips": ("Hips", mw @ arm.pose.bones["Hips"].head),
                "MouthPiv": ("Head", head_c + fwd * 0.12 + Vector((0, 0, -0.07)))}
        for k, (b, pos) in refs.items(): bone_child(f"{tag}_{k}", arm, b, pos)
        out[tag] = dict(root=root, arm=arm, body=body)
    try:
        import meshy_face
        for tag, R in out.items(): meshy_face.add(tag, R["root"], R["arm"], R["body"])
    except ImportError:
        print("meshy_face missing - no face rig")
    bpy.context.view_layer.update()
    if M is not None:
        for tag, sgn in (("Jotha", -1), ("Hez", 1)):
            R = out[tag]; mw = bpy.data.objects[f"{tag}_MouthPiv"].matrix_world.translation.copy()
            fwd = (R["root"].matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))).normalized()
            build_set.mic(M, tag + "Mic", Vector((sgn * 0.12, TY + 0.2, TZ)), mw + fwd * 0.2 + Vector((0, 0, -0.2)), mw + Vector((0, 0, -0.03)))
    set_coll(None)
    return out
