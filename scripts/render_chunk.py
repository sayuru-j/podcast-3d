"""Apply audio-driven performance to the CapLanthe scene and render a frame range (one chunk).

  blender -b scene/caplanthe.blend -P scripts/render_chunk.py -- --perf work/ep/perf.npz --start 0 --end 1440 \
          --out work/ep/chunks/c0000.mp4 [--samples 16] [--percent 100] [--still frame.png] [--res WxH] [--aspect 16x9|1x1|9x16]

Frames are 0-based in perf.npz and mapped to Blender frames 1..N. Only keys the requested range, so
memory/time per chunk is constant no matter how long the episode is."""
import bpy, sys, os, math, time
import numpy as np
from mathutils import Vector, Euler, Matrix, Quaternion

argv = sys.argv[sys.argv.index("--") + 1:]
def arg(k, d=None, t=str):
    return t(argv[argv.index(k) + 1]) if k in argv else d
PERF = arg("--perf"); START = arg("--start", 0, int); END = arg("--end", None, int)
PODCAST_FSTOP = 8.0    # director camera f-stop: deep focus, no bokeh
OUT = arg("--out"); SAMPLES = arg("--samples", 16, int); PCT = arg("--percent", 100, int); STILL = arg("--still")
# Desk performance knobs (defaults match the previous hard-coded softeners / full gesture).
JAW = float(arg("--jaw", 0.55, float)); GESTURE = float(arg("--gesture", 1.0, float))
LOOK_PARTNER = float(arg("--look-partner", 0.5, float)); BLINK_GAIN = float(arg("--blink", 1.0, float))
CEL = int(arg("--cel", 0, int) or 0)
MOOD = int(arg("--mood", 0, int) or 0)       # mood-light look (apply_moodlight.py); wins over --cel. Knobs: --mood-*
D = np.load(PERF, allow_pickle=False); FPS = int(D["fps"]); N = int(D["n"]); CAMS = [str(c) for c in D["cams"]]
END = min(N, END if END is not None else N)
s = bpy.context.scene; s.render.fps = FPS
fr = np.arange(START, END); bf = fr + 1                      # blender frame numbers
def ch(name): return D[name][START:END].astype(np.float64)

def fcurve(o, path, idx, values, interp='LINEAR'):
    ad = o.animation_data or o.animation_data_create()
    if ad.action is None: ad.action = bpy.data.actions.new(o.name + "_act")
    act = ad.action
    fc = act.fcurves.find(path, index=idx) or act.fcurves.new(path, index=idx)
    k0 = len(fc.keyframe_points); fc.keyframe_points.add(len(values))
    co = np.empty(2 * len(values)); co[0::2] = bf; co[1::2] = values
    pts = fc.keyframe_points
    # write only the new points
    allco = np.empty(2 * len(pts)); pts.foreach_get("co", allco); allco[2 * k0:] = co; pts.foreach_set("co", allco)
    ip = {'LINEAR': 1, 'CONSTANT': 0, 'BEZIER': 2}[interp]
    allip = np.empty(len(pts), dtype=np.int32); pts.foreach_get("interpolation", allip); allip[k0:] = ip; pts.foreach_set("interpolation", allip)
    fc.update()

def ob(name): return bpy.data.objects[name]
R = math.radians
bpy.context.view_layer.update()
heads = {t: ob(f"{t}_HeadPiv").matrix_world.translation.copy() for t in ("Jotha", "Hez")}
cam_objs = [ob(c) for c in CAMS]

# ------------------------------------------------------------ over-the-shoulder seating (in memory only)
# build_scene puts CamOTS_<subject> about 22 cm behind the listener's head, so the listener's head fills the
# frame. Re-seat it here instead (the scene file stays as built): shoulder height, about 0.95 m behind the
# listener and 0.35 m toward the subject, so the listener's head sits outside the 45 mm frame.
def seat_ots(cam, subj, listen):
    hl, hs = heads[listen], heads[subj]
    back = -(ob(f"{listen}_Root").matrix_world.to_3x3() @ Vector((0, -1, 0))); back.z = 0; back.normalize()
    toward = Vector((hs.x - hl.x, hs.y - hl.y, 0)).normalized()
    cam.location = Vector((hl.x, hl.y, hl.z + 0.25)) + back * 0.95 + toward * 0.35   # above the desk plant
    cam["target"] = list(hs + Vector((0, 0, -0.2)))
for t in ("Jotha", "Hez"):
    seat_ots(ob(f"CamOTS_{t}"), t, "Hez" if t == "Jotha" else "Jotha")
bpy.context.view_layer.update()

# ------------------------------------------------------------ director camera
dc = bpy.data.objects.get("DirectorCam")
if dc is None:
    dc = bpy.data.objects.new("DirectorCam", bpy.data.cameras.new("DirectorCam")); s.collection.objects.link(dc)
dc.data.sensor_width = 36; dc.data.clip_start = 0.05; dc.data.dof.use_dof = True; dc.rotation_mode = 'XYZ'
ci = D["cam.index"][START:END]; prog = ch("cam.progress"); mv = D["cam.move"][START:END]; pun = ch("cam.punch"); shot = D["shot.id"][START:END]
n = len(fr); LOC = np.zeros((n, 3)); ROT = np.zeros((n, 3)); LENS = np.zeros(n); FOC = np.zeros(n); FST = np.zeros(n)
t = fr / FPS
rng = np.random.default_rng(0)
def hnoise(tt, f, ph): return np.sin(tt * f + ph) * 0.6 + np.sin(tt * f * 2.3 + ph * 1.7) * 0.4
for i in range(n):
    c = cam_objs[ci[i]]; base = c.matrix_world.translation.copy(); tgt = Vector(c["target"])
    name = CAMS[ci[i]]; subj = name.split("_")[-1]
    p = prog[i]; e = p * p * (3 - 2 * p)
    loc = base.copy(); fwd = (tgt - base).normalized(); right = fwd.cross(Vector((0, 0, 1))).normalized()
    if mv[i] == 1: loc = base + (tgt - base) * (0.10 * e)                       # slow push-in
    elif mv[i] == 2: loc = base + right * (0.12 * (e - 0.5))                     # lateral drift
    sid = int(shot[i]); ph = sid * 1.37
    look = tgt.copy()                                                        # locked-off: no handheld float
    lens = c.data.lens * (1.0 + 0.10 * float(pun[i]))                         # mild punch-in when the EDL marks a punch
    q = (look - loc).to_track_quat('-Z', 'Y').to_euler()
    LOC[i] = loc; ROT[i] = (q.x, q.y, q.z); LENS[i] = lens
    focus = heads[subj] if subj in heads else tgt
    FOC[i] = (focus - loc).length; FST[i] = PODCAST_FSTOP                    # deep focus: both hosts and the desk stay sharp
# unwrap euler angles to avoid flips
ASPECT = (arg("--aspect", "16x9") or "16x9").lower()
if ASPECT in ("1x1", "9x16"):
    ROT[:, 0] -= R(1) * (2.0 if ASPECT == "1x1" else 4.0)    # mild X-euler offset for the vertical/square crop (written with the ROT keys below)
ROT = np.unwrap(ROT, axis=0)
for k in range(3): fcurve(dc, "location", k, LOC[:, k], 'LINEAR'); fcurve(dc, "rotation_euler", k, ROT[:, k], 'LINEAR')
for path, vals in (("lens", LENS), ("dof.focus_distance", FOC), ("dof.aperture_fstop", FST)):
    fcurve(dc.data, path, 0, vals, 'LINEAR')
# hard cuts: make the key at each cut constant from the previous frame
for fc in list(dc.animation_data.action.fcurves) + list(dc.data.animation_data.action.fcurves):
    kp = fc.keyframe_points
    for i in range(1, n):
        if shot[i] != shot[i - 1]:
            kp[len(kp) - n + i - 1].interpolation = 'CONSTANT'
s.camera = dc

# ------------------------------------------------------------ characters
def rest(o, key, val):
    if key not in o: o[key] = val
    return o[key]
for tag in ("Jotha", "Hez"):
    other = "Hez" if tag == "Jotha" else "Jotha"
    g = lambda k: ch(f"{tag}.{k}")
    op, wd, bl, br, sm = g("mouth_open"), g("mouth_wide"), g("blink"), g("brow"), g("smile")
    bl = np.clip(bl * BLINK_GAIN, 0, 1)
    root = ob(f"{tag}_Root")
    v2 = "mouth_open" in root.keys()
    if v2:
        # shape-key rig: custom props on the root drive Half/Open/O/Wide/Smile/BrowUp/Blink on every face mesh
        # JAW (desk knob, default 0.55) softens the baked ~16° Open key on CU/MCU.
        jaw = np.clip(op * JAW, 0, 1)
        half = np.clip(jaw / 0.5, 0, 1) * (1 - np.clip((jaw - 0.5) / 0.5, 0, 1))
        full = np.clip((jaw - 0.5) / 0.5, 0, 1)
        for prop, vals in (("mouth_half", half), ("mouth_open", full), ("mouth_o", jaw * (1 - wd) * 0.7), ("mouth_wide", op * wd * 0.6),
                           ("smile", np.clip(sm * 0.7, 0, 1)), ("brow_up", np.clip(br, 0, 1)), ("brow_frown", np.zeros(n)), ("blink", bl)):
            fcurve(root, f'["{prop}"]', 0, vals)
    else:
        mp = ob(f"{tag}_MouthPiv")
        fcurve(mp, "scale", 0, 0.82 + 0.28 * wd - 0.12 * op * (1 - wd) + 0.1 * sm)
        fcurve(mp, "scale", 2, 0.12 + JAW * op * (1 - 0.3 * wd))
        fcurve(mp, "scale", 1, np.ones(n))
        fcurve(ob(f"{tag}_JawPiv"), "rotation_euler", 0, R(1) * (7.0 * JAW) * op)
        for side in ("L", "R"):
            fcurve(ob(f"{tag}_LidPivUp{side}"), "rotation_euler", 0, R(1) * (-22 + 104 * bl - 8 * br))
            fcurve(ob(f"{tag}_LidPivLo{side}"), "rotation_euler", 0, R(1) * (28 - 18 * bl))
            bp = ob(f"{tag}_BrowPiv{side}"); z0 = rest(bp, "z0", bp.location.z)
            fcurve(bp, "location", 2, z0 + 0.009 * br)
    # gaze target: other host's head, blended toward the active camera when glancing
    neck = ob(f"{tag}_NeckPiv"); hp = ob(f"{tag}_HeadPiv")
    inv = neck.matrix_world.inverted(); hw = hp.matrix_world.translation
    gl = g("glance"); other_h = heads[other]
    yaw = np.zeros(n); pitch = np.zeros(n)
    for i in range(n):
        tw = other_h.lerp(Vector(LOC[i]), float(gl[i]))
        d = inv.to_3x3() @ (tw - hw)
        yaw[i] = math.atan2(d.x, -d.y); pitch[i] = -math.atan2(d.z, math.hypot(d.x, d.y))
    hx, hy, hz = g("head_x"), g("head_y"), g("head_z")
    head_yaw = 0.55 * yaw; head_pitch = 0.4 * pitch
    rig = bpy.data.objects.get(f"{tag}_Rig")
    if rig is not None:
        # Meshy rig: head nod/turn as a quaternion layered (COMBINE) on the sit-idle NLA loop; face via root props above
        # + seeded random look-at (gaze.py): chest/neck/head turn to the co-host's face for 2-5 s holds, else camera/forward
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import gaze
        if f"{tag}.look" in D.files:
            look = ch(f"{tag}.look")
        else:   # older perf.npz: derive the same kind of schedule from mouth activity + the episode seed
            seed = int(D["seed"]) if "seed" in D.files else 7; hi = 0 if tag == "Jotha" else 1
            sp_s = gaze.speaking_from_mouth(D[f"{tag}.mouth_open"], FPS); sp_o = gaze.speaking_from_mouth(D[f"{other}.mouth_open"], FPS)
            look = (gaze.look_schedule(sp_s, sp_o, FPS, seed, hi, partner_bias=LOOK_PARTNER) * (1 - D[f"{tag}.glance"]))[START:END]
        look = gaze.bias_look(look, LOOK_PARTNER)
        noise = np.stack([R(1) * hx * 0.8, R(1) * hz * 0.8, R(1) * hy * 0.6], axis=1)
        s.frame_set(START + 1); bpy.context.view_layer.update()
        qd = gaze.look_quats(rig, root, heads[other], look, noise)
        for bone, qs in qd.items():
            for k in range(4): fcurve(rig, f'pose.bones["{bone}"].rotation_quaternion', k, qs[:, k])
        sp_lean = g("lean")
        for side, gg in (("R", g("gesture_r")), ("L", g("gesture_l"))):
            wt = bpy.data.objects.get(f"{tag}_Wrist{side}")
            if wt is None: continue
            gg = gg * GESTURE
            z0 = rest(wt, "z0", wt.location.z); y0 = rest(wt, "y0", wt.location.y)
            fcurve(wt, "location", 2, z0 + 0.07 * gg); fcurve(wt, "location", 1, y0 + 0.03 * gg)
        continue
    fcurve(hp, "rotation_euler", 0, head_pitch + R(1) * hx)
    fcurve(hp, "rotation_euler", 1, R(1) * hy)
    fcurve(hp, "rotation_euler", 2, head_yaw + R(1) * hz)
    for side in ("L", "R"):
        e = ob(f"{tag}_EyePiv{side}")
        fcurve(e, "rotation_euler", 0, np.clip(pitch - head_pitch - R(1) * hx, -0.5, 0.5) + R(1) * g("saccade_x") * 0.5)
        fcurve(e, "rotation_euler", 2, np.clip(yaw - head_yaw - R(1) * hz, -0.6, 0.6) + R(1) * g("saccade_z") * 0.5)
    sp = ob(f"{tag}_Spine"); b = g("breath"); lean = g("lean")
    fcurve(sp, "rotation_euler", 0, sp.get("rx0", 0.0) + R(1) * lean * (0.6 if v2 else 1.0))
    fcurve(sp, "scale", 0, 1 + 0.01 * b); fcurve(sp, "scale", 1, 1 + 0.012 * b); fcurve(sp, "scale", 2, 1 + 0.008 * b)
    grr, gll, shr, wob = g("gesture_r") * GESTURE, g("gesture_l") * GESTURE, g("shrug") * GESTURE, g("hand_wobble")
    for side, gg, sgn in (("R", grr, -1), ("L", gll, 1)):
        sh = ob(f"{tag}_Shoulder{side}"); el = ob(f"{tag}_Elbow{side}"); w = ob(f"{tag}_Wrist{side}")
        z0 = rest(sh, "z0", sh.location.z)
        s0 = rest(sh, "r0", list(sh.rotation_euler)); e0 = rest(el, "r0", list(el.rotation_euler)); w0 = rest(w, "r0", list(w.rotation_euler))
        fcurve(sh, "location", 2, z0 + 0.025 * shr)
        if v2:   # empties are oriented: -Y along the bone, X = hinge axis
            fcurve(sh, "rotation_euler", 0, s0[0] + R(1) * (-14 * gg))
            fcurve(sh, "rotation_euler", 1, np.full(n, s0[1])); fcurve(sh, "rotation_euler", 2, np.full(n, s0[2]))
            fcurve(el, "rotation_euler", 0, e0[0] + R(1) * (-48 * gg - 4 * shr + 4 * gg * wob))
            fcurve(el, "rotation_euler", 1, e0[1] + R(1) * (sgn * 10 * gg * wob))
            fcurve(el, "rotation_euler", 2, np.full(n, e0[2]))
            fcurve(w, "rotation_euler", 0, w0[0] + R(1) * (-25 * gg + 6 * shr))
            fcurve(w, "rotation_euler", 1, w0[1] + R(1) * (sgn * -45 * gg))
            fcurve(w, "rotation_euler", 2, np.full(n, w0[2]))
        else:
            fcurve(sh, "rotation_euler", 0, R(1) * (-18 * gg))
            fcurve(sh, "rotation_euler", 1, R(1) * (sgn * 10 * gg))
            fcurve(el, "rotation_euler", 0, R(1) * (-62 * gg - 4 * shr + 3 * gg * wob))
            fcurve(el, "rotation_euler", 2, R(1) * (sgn * -18 * gg + 8 * gg * wob))
            fcurve(w, "rotation_euler", 1, w0[1] + R(1) * (sgn * 35 * gg))
            fcurve(w, "rotation_euler", 0, w0[0] + R(1) * (20 * gg + 10 * shr))
# VU needles follow each host's level
for i, tag in enumerate(("Jotha", "Hez")):
    pv = bpy.data.objects.get(f"VUPivot{i}")
    if pv:
        lv = np.clip(ch(f"{tag}.mouth_open") * 1.2, 0, 1)
        fcurve(pv, "rotation_euler", 2, R(1) * (45 - 90 * lv))

# ------------------------------------------------------------ spider-verse cel / mood-light look (optional)
if "--cel" in argv or "--mood" in argv:
    _scripts = os.path.dirname(os.path.abspath(__file__))
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    if "--mood" in argv:
        # cel and mood light are mutually exclusive: mood wins and turns cel off; --mood 0 restores the realistic look
        from apply_moodlight import apply_looks
        apply_looks(cel=(CEL == 1) if "--cel" in argv else None, mood=(MOOD == 1))
    else:
        from apply_cel import apply_cel
        apply_cel(CEL == 1)

# ------------------------------------------------------------ render speed options (all optional, off by default here)
FAST = int(arg("--fast", 0, int) or 0)      # Eevee: <=16 samples, no raytracing, hard shadows
LEAN = int(arg("--lean", 0, int) or 0)      # no motion blur, small shadow maps, capped at 1080p
RATE = (arg("--rate", "full") or "full").lower()   # full | twos (characters held 2 frames) | half (12 fps: every other frame)
FRAMES_DIR = arg("--frames-dir")            # PNG sequence (resumable) instead of a chunk movie
ENGINE_CYCLES = os.environ.get("CAPLANTHE_ENGINE", "").lower() == "cycles"

def odd_start(f):
    """First blender frame >= f that is rendered when the rate is 12 fps (odd frames; the even one repeats it)."""
    return f if f % 2 == 1 else f + 1

def step_characters():
    """Characters on twos: a Stepped modifier holds every f-curve of everything but the camera for two frames.
    Odd frames carry the value, the even frame repeats it, so it matches the 12 fps mode exactly. The camera keeps
    full 24 fps motion. Rig NLA loops (idle breathing) are stepped too."""
    cam_names = {o.name for o in bpy.data.objects if o.type == 'CAMERA'}
    seen = set()
    def hold(action):
        if action is None or action.name in seen:
            return
        seen.add(action.name)
        for fc in action.fcurves:
            if any(m.type == 'STEPPED' for m in fc.modifiers):
                continue
            m = fc.modifiers.new('STEPPED')
            m.frame_step = 2.0; m.frame_offset = 1.0
            m.use_frame_start = False; m.use_frame_end = False
    for o in bpy.data.objects:
        if o.name in cam_names:
            continue
        ad = o.animation_data
        if ad is None:
            continue
        hold(ad.action)
        for tr in ad.nla_tracks:
            for st in tr.strips:
                hold(st.action)
    for data in (bpy.data.shape_keys, bpy.data.materials):
        for d in data:
            ad = d.animation_data
            if ad is not None:
                hold(ad.action)

def cap_1080(w, h):
    """Fit inside 1920x1080 (or 1080x1920 for tall frames) keeping the aspect ratio, even sizes."""
    long_cap, short_cap = 1920, 1080
    f = min(1.0, long_cap / max(w, h), short_cap / min(w, h))
    if f >= 1.0:
        return w, h
    return max(2, int(w * f) // 2 * 2), max(2, int(h * f) // 2 * 2)

if FAST and not ENGINE_CYCLES:
    SAMPLES = min(16, SAMPLES)
    for name, val in (("use_raytracing", False), ("use_soft_shadows", False)):
        try:
            setattr(s.eevee, name, val)
        except Exception as ex:
            print("FAST skip", name, ex)
if LEAN:
    s.render.use_motion_blur = False
    for name, val in (("use_motion_blur", False), ("use_motion_blur_next", False)):
        for holder in (s.eevee, getattr(s, "cycles", None)):
            if holder is not None and hasattr(holder, name):
                try:
                    setattr(holder, name, val)
                except Exception:
                    pass
    for name, val in (("shadow_resolution_scale", 0.5), ("shadow_cube_size", '256'), ("shadow_cascade_size", '512')):
        try:
            setattr(s.eevee, name, val)
        except Exception as ex:
            print("LEAN skip", name, ex)
if RATE == "twos" and not STILL:
    step_characters()

# ------------------------------------------------------------ render
s.frame_start = START + 1; s.frame_end = END
if RATE == "half" and not STILL:
    s.frame_start = odd_start(START + 1); s.frame_step = 2
s.eevee.taa_render_samples = SAMPLES; s.render.resolution_percentage = PCT
if os.environ.get("CAPLANTHE_ENGINE", "").lower() == "cycles":
    # RTX path for a test render. OptiX on Turing, CUDA if OptiX has no devices. Default stays Eevee.
    s.render.engine = 'CYCLES'
    s.cycles.device = 'GPU'; s.cycles.samples = SAMPLES; s.cycles.use_denoising = True
    prefs = bpy.context.preferences.addons['cycles'].preferences
    picked = None
    for dtype in ('OPTIX', 'CUDA'):
        try:
            prefs.compute_device_type = dtype
        except Exception as ex:
            print("CYCLES_GPU skip", dtype, ex); continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == dtype]
        if not gpus:
            continue
        for d in prefs.devices:
            d.use = d.type == dtype
        picked = dtype
        print("CYCLES_GPU", dtype, [d.name for d in gpus])
        break
    if picked is None:
        s.cycles.device = 'CPU'; print("CYCLES_GPU NONE")
    else:
        s.cycles.denoiser = 'OPTIX' if picked == 'OPTIX' else 'OPENIMAGEDENOISE'
RES = arg("--res")
if RES:
    s.render.resolution_x, s.render.resolution_y = map(int, RES.lower().split("x")); s.render.resolution_percentage = 100
if LEAN:
    # the 1080p cap applies to the size actually rendered (resolution x percentage)
    ew = s.render.resolution_x * s.render.resolution_percentage // 100
    eh = s.render.resolution_y * s.render.resolution_percentage // 100
    cw, chh = cap_1080(ew, eh)
    if (cw, chh) != (ew, eh):
        s.render.resolution_x, s.render.resolution_y = cw, chh; s.render.resolution_percentage = 100
        print(f"LEAN capped {ew}x{eh} -> {cw}x{chh}")
if ASPECT in ("1x1", "9x16"):
    # landscape cameras are kept; only the sensor fit changes: square fits the vertical axis, tall keeps the
    # landscape horizontal field of view so both hosts stay in frame
    dc.data.sensor_fit = 'VERTICAL' if ASPECT == "1x1" else 'HORIZONTAL'
TIMES = []
def pre(scene, *a): TIMES.append(time.time())
bpy.app.handlers.render_pre.append(pre)
if STILL:
    fr_still = arg("--frame", START, int)
    s.frame_set(fr_still + 1); s.render.filepath = STILL; bpy.ops.render.render(write_still=True)
else:
    if s.frame_start > s.frame_end:
        print("CHUNK_DONE frames=0 seconds=0.0 per_frame=0.00"); sys.exit(0)
    t0 = time.time()
    if FRAMES_DIR:
        # PNG sequence: a crashed chunk resumes because frames already on disk are skipped (no overwrite, no placeholder).
        fdir = os.path.abspath(FRAMES_DIR)
        os.makedirs(fdir, exist_ok=True)
        s.render.image_settings.file_format = 'PNG'
        s.render.image_settings.color_mode = 'RGB'
        s.render.image_settings.color_depth = '8'
        s.render.image_settings.compression = 15
        s.render.filepath = os.path.join(fdir, "f_")      # absolute: a relative path lands in the drive root
        s.render.use_file_extension = True
        s.render.use_overwrite = False; s.render.use_placeholder = False
    else:
        out_abs = os.path.abspath(OUT)
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)
        s.render.image_settings.file_format = 'FFMPEG'
        s.render.ffmpeg.format = 'MPEG4'; s.render.ffmpeg.codec = 'H264'; s.render.ffmpeg.constant_rate_factor = 'HIGH'
        s.render.ffmpeg.ffmpeg_preset = 'GOOD'; s.render.ffmpeg.gopsize = FPS; s.render.ffmpeg.audio_codec = 'NONE'
        # A relative path is not opened by the ffmpeg writer in this Blender build, so the chunk file never appears.
        s.render.filepath = out_abs; s.render.use_file_extension = False
    bpy.ops.render.render(animation=True); el = time.time() - t0
    print(f"CHUNK_DONE frames={END - START} seconds={el:.1f} per_frame={el / max(1, END - START):.2f}")
