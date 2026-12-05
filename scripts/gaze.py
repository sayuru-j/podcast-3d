"""Seeded random look-at for the hosts: when each host looks at the other host's face vs. at the camera/forward.

look_schedule() is pure numpy (used by analyze_audio.py -> perf.npz channel '<Host>.look', and as a fallback
by render_chunk.py for older perf files).  1.0 = turned to the co-host's face, 0.0 = camera/forward (as before).
Holds last 2-5 s (co-host) / 2.5-5.5 s (camera), with ~0.8 s eased head turns (peak ~6 deg/frame at 24 fps), never per-frame jitter.
The listener looks at the talker more often (~65 % of decisions), the talker less (~35 %); same seed -> same episode.

look_quats() (Blender side) turns that 0..1 channel into per-bone quaternions for the Meshy rig: the yaw needed
to face the co-host is split chest (Spine02) 20 % / neck 30 % / head 45 %, each a rotation about world Z
expressed in that bone's local space, so it COMBINEs on top of the sit-idle NLA without breaking the seated pose
(hands are IK-pinned to the table, feet to the floor)."""
import math, random
import numpy as np

SPLIT = (("Spine02", 0.20), ("neck", 0.30), ("Head", 0.45))
PITCH_SPLIT = (("neck", 0.4), ("Head", 0.6))

def look_schedule(sp_self, sp_other, fps, seed, host_index, ease_s=0.8, partner_bias=0.5):
    """partner_bias 0..1: 0.5 = default host-look odds; higher = more partner holds; lower = more camera/forward."""
    n = len(sp_self); r = random.Random(seed * 131 + 17 + host_index)
    sp_self = np.asarray(sp_self, bool); sp_other = np.asarray(sp_other, bool)
    b = max(0.0, min(1.0, float(partner_bias)))
    # Scale the three decision odds around the defaults, then clamp.
    def p_for(listening, talking):
        base = 0.65 if listening else 0.35 if talking else 0.45
        return max(0.05, min(0.95, base + (b - 0.5) * 0.7))
    step = np.zeros(n, np.float32); f = int(r.uniform(0.5, 2.5) * fps); state = 0
    step[:f] = 0
    while f < n:
        talking = sp_self[min(f, n - 1)]; listening = sp_other[min(f, n - 1)] and not talking
        p_host = p_for(listening, talking)
        state = 1 if (r.random() < p_host and state == 0) or (state == 1 and r.random() < 0.25) else 0
        d = int((r.uniform(2.0, 5.0) if state else r.uniform(2.5, 5.5)) * fps)
        step[f:f + d] = state; f += d
    w = max(1, int(ease_s * fps)); k = np.sin(np.linspace(0, math.pi, w + 2)[1:-1]) ** 2; k /= k.sum()
    pad = np.concatenate([np.full(w, step[0]), step, np.full(w, step[-1])])
    return np.clip(np.convolve(pad, k, mode="same")[w:w + n], 0, 1).astype(np.float32)


def bias_look(look, partner):
    """Re-weight an existing 0..1 look channel without rewriting perf.npz. partner 0.5 = identity."""
    look = np.asarray(look, np.float64)
    p = max(0.0, min(1.0, float(partner)))
    if p >= 0.5:
        t = (p - 0.5) * 2.0
        return np.clip(look + (1.0 - look) * t, 0, 1)
    t = (0.5 - p) * 2.0
    return np.clip(look * (1.0 - t), 0, 1)

def speaking_from_mouth(mouth_open, fps):
    """Fallback VAD for perf files without a look channel: mouth activity, held 0.6 s."""
    m = np.asarray(mouth_open) > 0.06; h = int(0.6 * fps); out = m.copy()
    idx = np.flatnonzero(m)
    for i in idx: out[i:i + h] = True
    return out

def target_yaw_pitch(rig, root, other_head):
    """Yaw (rad, about world Z, + = counter-clockwise from above) and pitch from this host's forward to the co-host's head."""
    from mathutils import Vector
    hb = rig.pose.bones["Head"]; hw = rig.matrix_world @ hb.head
    fwd = root.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))
    d = other_head - hw
    yaw = math.atan2(fwd.x * d.y - fwd.y * d.x, fwd.x * d.x + fwd.y * d.y)
    pitch = math.atan2(d.z, math.hypot(d.x, d.y))
    return yaw, pitch

def _local_axis(rig, bone, world_axis):
    pb = rig.pose.bones[bone]; m = (rig.matrix_world @ pb.matrix).to_3x3().normalized()
    return (m.inverted() @ world_axis).normalized()

def look_quats(rig, root, other_head, look, head_noise=None):
    """-> {bone: (n,4) quaternion array}.  head_noise: optional (n,3) local Euler XYZ (rad) layered on the head."""
    from mathutils import Vector, Quaternion, Euler
    look = np.asarray(look, np.float64); n = len(look)
    yaw, pitch = target_yaw_pitch(rig, root, other_head)
    up = Vector((0, 0, 1))
    fwd = root.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0))
    side = fwd.cross(up).normalized()            # pitch axis (approx.)
    out = {}
    for bone, wy in SPLIT:
        ax = _local_axis(rig, bone, up); axp = _local_axis(rig, bone, side)
        wp = dict(PITCH_SPLIT).get(bone, 0.0)
        q = np.zeros((n, 4))
        for i in range(n):
            qq = Quaternion(ax, wy * yaw * look[i]) @ Quaternion(axp, -wp * pitch * look[i])
            if bone == "Head" and head_noise is not None:
                qq = qq @ Euler(tuple(head_noise[i]), 'XYZ').to_quaternion()
            q[i] = tuple(qq)
        out[bone] = q
    return out
