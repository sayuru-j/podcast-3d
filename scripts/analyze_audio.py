#!/usr/bin/env python3
"""Audio -> performance data for the CapLanthe pipeline (pure Python + numpy, no Blender needed).

  python3 scripts/analyze_audio.py --jotha J.wav --hez H.wav --out work/ep01 [--fps 24] [--seed 7]

Writes <out>/perf.npz (per-frame animation channels for both hosts + director camera plan) and
<out>/shots.json (human-readable edit decision list). Everything is deterministic for a given seed and
scales linearly with episode length (a 1 h episode is ~86k frames, a few MB of float32)."""
import argparse, json, math, os, subprocess, wave, random
import numpy as np
import sys as _sys; _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gaze

def load_audio(path, sr=16000):
    """Decode any audio file to mono float32 at sr via ffmpeg (falls back to wave for plain WAV)."""
    try:
        with wave.open(path) as w:
            if w.getsampwidth() != 2: raise ValueError("not 16-bit")
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            if w.getnchannels() > 1: x = x.reshape(-1, w.getnchannels()).mean(1)
            return x, w.getframerate()
    except Exception:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                             check=True, capture_output=True).stdout
        return np.frombuffer(raw, np.float32).copy(), sr

def frame_features(x, sr, fps, n):
    hop = sr / fps; win = int(hop * 1.5)
    db = np.full(n, -100.0, np.float32); zcr = np.zeros(n, np.float32)
    for f in range(n):
        c = int((f + 0.5) * hop); a, b = max(0, c - win // 2), min(len(x), c + win // 2)
        seg = x[a:b]
        if len(seg) < 8: continue
        rms = math.sqrt(float(np.mean(seg * seg)) + 1e-12); db[f] = 20 * math.log10(rms + 1e-9)
        zcr[f] = np.mean(np.abs(np.diff(np.sign(seg)))) * 0.5
    return db, zcr

def smooth_ar(v, attack, release):
    out = np.zeros_like(v); s = 0.0
    for i, x in enumerate(v):
        k = attack if x > s else release; s += (x - s) * k; out[i] = s
    return out

def norm_level(db):
    floor = np.percentile(db, 20); peak = np.percentile(db, 99.5)
    lo = floor + 0.35 * (peak - floor)
    return np.clip((db - lo) / max(1e-3, peak - lo), 0, 1)

def vad(level, fps, thr=0.12, hang=0.35, min_len=0.12):
    on = level > thr; out = np.zeros_like(on); h = int(hang * fps); last = -10**9
    for i, v in enumerate(on):
        if v: last = i
        out[i] = (i - last) <= h
    # drop very short blips
    i = 0; n = len(out)
    while i < n:
        if out[i]:
            j = i
            while j < n and out[j]: j += 1
            if (j - i) < min_len * fps + h: out[i:j] = False
            i = j
        else: i += 1
    return out

def noise1(t, seed, octaves=3):
    """Cheap deterministic smooth noise (sum of sines with seeded phases), ~[-1,1]."""
    r = random.Random(seed); v = np.zeros_like(t)
    for o in range(octaves):
        f = (0.13 + r.random() * 0.1) * (2.1 ** o); p = r.random() * 6.28
        v += np.sin(t * f * 6.283 + p) / (1.7 ** o)
    return v / 1.6

def bump(n, centers, width, shape="hann"):
    out = np.zeros(n, np.float32)
    for c, w, a in centers:
        a0, b0 = int(c - w / 2), int(c + w / 2)
        for i in range(max(0, a0), min(n, b0)):
            x = (i - a0) / max(1, (b0 - a0)); out[i] += a * (math.sin(math.pi * x) ** 2)
    return out

# --------------------------------------------------------------------------- director
CAMS = ["CamWide", "CamTwo", "CamCU_Jotha", "CamCU_Hez", "CamMCU_Jotha", "CamMCU_Hez", "CamOTS_Jotha", "CamOTS_Hez", "CamTable"]

def direct(speaking, level, fps, seed, min_shot=4.0, max_shot=12.0, style="podcast"):
    """Multi-camera edit. speaking: dict host-> bool array. Returns list of shots.

    style "podcast" (the default) is locked-off: a two-shot as the base, medium shots of whoever holds
    the floor, and a listener reaction now and then. No pushes, drifts, punch-ins, over-the-shoulder
    or table angles. The other styles are cut_with_style()."""
    if style != "podcast":
        return cut_with_style(speaking, fps, seed, style)
    r = random.Random(seed); n = len(level["Jotha"])
    who = np.full(n, "", object)
    for i in range(n):
        j, h = speaking["Jotha"][i], speaking["Hez"][i]
        who[i] = "both" if (j and h) else "Jotha" if j else "Hez" if h else "none"
    # stable "floor holder": who has been talking most in the last 0.6 s (avoids cutting on overlaps)
    w = int(0.4 * fps); holder = []
    cur = "none"
    for i in range(n):
        a, b = max(0, i - w), i + 1
        sj = speaking["Jotha"][a:b].sum(); sh = speaking["Hez"][a:b].sum()
        if sj > sh * 1.3 and sj > w * 0.25: cur = "Jotha"
        elif sh > sj * 1.3 and sh > w * 0.25: cur = "Hez"
        elif sj < w * 0.1 and sh < w * 0.1: cur = "none"
        holder.append(cur)
    shots = []; t = 0; mn, mx = int(min_shot * fps), int(max_shot * fps)
    first = int(min(4.0 * fps, n)); shots.append(dict(cam="CamTwo", start=0, end=first, move="static", subject="both", holder="none")); t = first
    last_cam = "CamTwo"; streak = {}; react_next = False
    while t < n:
        h = holder[t]
        e = t
        while e < n and holder[e] == h: e += 1
        length = e - t
        other = {"Jotha": "Hez", "Hez": "Jotha"}.get(h)
        if length < mn and len(shots) > 1 and (e - shots[-1]["start"]) <= mx:   # short turn: hold the previous shot, up to the max length
            shots[-1]["end"] = e; t = e; continue
        if h in ("Jotha", "Hez") and react_next:
            # reaction: the listener, nodding, for 2-3.5 s while the other host is still talking
            cam = f"CamMCU_{other}"; dur = int(r.uniform(2.0, 3.5) * fps); subj = other; react_next = False
        elif h in ("Jotha", "Hez"):
            # whoever holds the floor: a medium shot most of the time, a two-shot to share the table, a tight close-up now and then
            opts = [(f"CamMCU_{h}", 0.6), ("CamTwo", 0.3), (f"CamCU_{h}", 0.1)]
            opts = [(c, p) for c, p in opts if c != last_cam]
            cam = r.choices([c for c, _ in opts], [p for _, p in opts])[0]
            dur = min(length, mx); subj = h if cam != "CamTwo" else "both"
            if length > 7 * fps and r.random() < 0.7:            # a long turn gets a listener reaction in the middle
                dur = int(length * r.uniform(0.45, 0.6)); react_next = True
        else:
            # nobody clearly talking (overlap, pause): the two-shot, or the wide as a reset
            opts = [("CamTwo", 0.8), ("CamWide", 0.2)]
            opts = [(c, p) for c, p in opts if c != last_cam]
            cam = r.choices([c for c, _ in opts], [p for _, p in opts])[0]; dur = length; subj = "both"
        dur = max(dur, mn); end = min(n, t + dur)
        if end < n and holder[end - 1] != holder[min(n - 1, end)]: end = min(n, end + 3)   # editors cut a beat late
        move = "static"                                                  # locked-off tripods, as in a studio
        shots.append(dict(cam=cam, start=t, end=end, move=move, subject=subj, holder=h))
        last_cam = cam; t = end
    # merge too-short tail
    if len(shots) > 1 and shots[-1]["end"] - shots[-1]["start"] < mn:
        shots[-2]["end"] = shots[-1]["end"]; shots.pop()
    # no punch-ins: a podcast cut stays at one focal length
    for s in shots: s["punch"] = []
    return shots, holder

def _floor(speaking, fps):
    """Who has been talking most over the last 0.4 s. Same rule the podcast cut uses."""
    n = len(next(iter(speaking.values()))); w = int(0.4 * fps); holder = []; cur = "none"
    for i in range(n):
        a, b = max(0, i - w), i + 1
        sj = speaking["Jotha"][a:b].sum(); sh = speaking["Hez"][a:b].sum()
        if sj > sh * 1.3 and sj > w * 0.25: cur = "Jotha"
        elif sh > sj * 1.3 and sh > w * 0.25: cur = "Hez"
        elif sj < w * 0.1 and sh < w * 0.1: cur = "none"
        holder.append(cur)
    return holder

def _finish(shots, mn):
    if len(shots) > 1 and shots[-1]["end"] - shots[-1]["start"] < mn:
        shots[-2]["end"] = shots[-1]["end"]; shots.pop()
    for s in shots: s["punch"] = []
    return shots

def _pick(r, opts, last):
    use = [(c, p) for c, p in opts if c != last] or opts
    return r.choices([c for c, _ in use], [p for _, p in use])[0]

def _cinematic(holder, fps, seed):
    """Shorter cuts. Over-the-shoulder, the table, and slow pushes and drifts. No snap zooms."""
    r = random.Random(seed); n = len(holder); shots = []; t = 0
    mn, mx = int(1.6 * fps), int(7.0 * fps); react_next = False
    first = int(min(3.0 * fps, n))
    shots.append(dict(cam="CamWide", start=0, end=first, move="push", subject="both", holder="none")); t = first
    last_cam = "CamWide"
    while t < n:
        h = holder[t]; e = t
        while e < n and holder[e] == h: e += 1
        length = e - t; other = {"Jotha": "Hez", "Hez": "Jotha"}.get(h)
        if length < mn and len(shots) > 1:
            shots[-1]["end"] = e; t = e; continue
        if h in ("Jotha", "Hez") and react_next:
            cam = r.choice([f"CamCU_{other}", f"CamMCU_{other}"]); dur = int(r.uniform(1.2, 2.0) * fps); subj = other; react_next = False
        elif h in ("Jotha", "Hez"):
            cam = _pick(r, [(f"CamCU_{h}", 0.4), (f"CamMCU_{h}", 0.2), (f"CamOTS_{h}", 0.25), ("CamTwo", 0.15)], last_cam)
            dur = min(length, mx); subj = h if cam != "CamTwo" else "both"
            if length > 3.2 * fps and r.random() < 0.7:
                dur = int(length * r.uniform(0.45, 0.6)); react_next = True
        else:
            cam = r.choices(["CamTwo", "CamWide", "CamTable"], [0.5, 0.3, 0.2])[0]; dur = length; subj = "both"
            if cam == last_cam: cam = "CamTwo" if cam != "CamTwo" else "CamWide"
        dur = max(dur, mn); end = min(n, t + dur)
        if end < n and holder[end - 1] != holder[min(n - 1, end)]: end = min(n, end + 3)
        move = r.choice(["push", "push", "static", "drift"]) if (end - t) > 2.5 * fps else r.choice(["static", "drift"])
        shots.append(dict(cam=cam, start=t, end=end, move=move, subject=subj, holder=h))
        last_cam = cam; t = end
    return _finish(shots, mn)

def _interview(holder, fps, seed):
    """Close on whoever is talking. Locked-off close-ups and medium shots, and a two-shot when they overlap."""
    r = random.Random(seed); n = len(holder); shots = []; t = 0
    mn, mx = int(2.4 * fps), int(8.0 * fps); react_next = False
    h0 = holder[0]; open_cam = f"CamMCU_{h0}" if h0 in ("Jotha", "Hez") else "CamTwo"
    first = int(min(2.5 * fps, n))
    shots.append(dict(cam=open_cam, start=0, end=first, move="static", subject=h0 if h0 in ("Jotha", "Hez") else "both", holder=h0))
    t = first; last_cam = open_cam
    while t < n:
        h = holder[t]; e = t
        while e < n and holder[e] == h: e += 1
        length = e - t; other = {"Jotha": "Hez", "Hez": "Jotha"}.get(h)
        if length < mn and len(shots) > 1 and (e - shots[-1]["start"]) <= mx:
            shots[-1]["end"] = e; t = e; continue
        if h in ("Jotha", "Hez") and react_next:
            cam = f"CamMCU_{other}"; dur = int(r.uniform(1.6, 2.4) * fps); subj = other; react_next = False
        elif h in ("Jotha", "Hez"):
            cam = _pick(r, [(f"CamCU_{h}", 0.62), (f"CamMCU_{h}", 0.28), ("CamTwo", 0.10)], last_cam)
            dur = min(length, mx); subj = h if cam != "CamTwo" else "both"
            if length > 6 * fps and r.random() < 0.45:
                dur = int(length * r.uniform(0.55, 0.7)); react_next = True
        else:
            cam = "CamTwo"; dur = length; subj = "both"
        dur = max(dur, mn); end = min(n, t + dur)
        if end < n and holder[end - 1] != holder[min(n - 1, end)]: end = min(n, end + 3)
        shots.append(dict(cam=cam, start=t, end=end, move="static", subject=subj, holder=h))
        last_cam = cam; t = end
    return _finish(shots, mn)

def _wide(holder, fps, seed):
    """Stays on the set. Long wide shots and two-shots, a slow push, and a medium shot now and then."""
    r = random.Random(seed); n = len(holder); shots = []; t = 0
    mn, mx = int(5.0 * fps), int(14.0 * fps)
    first = int(min(5.0 * fps, n))
    shots.append(dict(cam="CamWide", start=0, end=first, move="push", subject="both", holder="none")); t = first
    last_cam = "CamWide"
    while t < n:
        h = holder[t]; e = t
        while e < n and holder[e] == h: e += 1
        length = e - t
        if length < mn and len(shots) > 1 and (e - shots[-1]["start"]) <= mx:
            shots[-1]["end"] = e; t = e; continue
        if h in ("Jotha", "Hez"):
            opts = [("CamWide", 0.34), ("CamTwo", 0.46), (f"CamMCU_{h}", 0.20)]
        else:
            opts = [("CamWide", 0.55), ("CamTwo", 0.45)]
        cam = _pick(r, opts, last_cam)
        dur = min(max(length, mn), mx); subj = h if cam.startswith("CamMCU") else "both"
        end = min(n, t + dur)
        if end < n and holder[end - 1] != holder[min(n - 1, end)]: end = min(n, end + 3)
        move = "push" if cam == "CamWide" and (end - t) > 4 * fps else "static"
        shots.append(dict(cam=cam, start=t, end=end, move=move, subject=subj, holder=h))
        last_cam = cam; t = end
    return _finish(shots, mn)

STYLES = {"cinematic": _cinematic, "interview": _interview, "wide": _wide}

def cut_with_style(speaking, fps, seed, style):
    if style not in STYLES:
        raise ValueError(f"{style!r} is not a cut style")
    holder = _floor(speaking, fps)
    return STYLES[style](holder, fps, seed), holder

# --------------------------------------------------------------------------- performance channels
def perform(feat, speaking, holder, fps, seed):
    n = len(feat["Jotha"]["open"]); t = np.arange(n) / fps; ch = {}
    for hi, host in enumerate(("Jotha", "Hez")):
        r = random.Random(seed * 31 + hi); other = "Hez" if host == "Jotha" else "Jotha"
        F = feat[host]; sp = speaking[host].astype(np.float32); osp = speaking[other].astype(np.float32)
        spk_s = smooth_ar(sp, 0.08, 0.03); lis_s = smooth_ar(osp * (1 - sp), 0.05, 0.02)
        ch[f"{host}.mouth_open"] = F["open"]
        ch[f"{host}.mouth_wide"] = F["wide"]
        # blinks: every 2-5 s, more often when talking; 5-frame blink
        blink = np.zeros(n, np.float32); f = r.randint(10, 40)
        while f < n:
            for k, v in enumerate([0.5, 1.0, 1.0, 0.6, 0.2]):
                if f + k < n: blink[f + k] = max(blink[f + k], v)
            f += int(r.uniform(2.0, 5.0) * fps * (0.75 if sp[min(f, n - 1)] else 1.0))
            if r.random() < 0.12: f = min(f, f)  # occasional double blink handled by short gap
        ch[f"{host}.blink"] = blink
        # emphasis = positive loudness onsets while speaking
        lv = F["level"]; on = np.clip(np.diff(np.concatenate([[0], smooth_ar(lv, 0.5, 0.5)])), 0, None) * sp
        emph = smooth_ar(np.clip(on * 6, 0, 1), 0.6, 0.06)
        ch[f"{host}.brow"] = np.clip(0.6 * emph + 0.25 * spk_s * (0.5 + 0.5 * noise1(t, seed + 11 + hi)), 0, 1)
        # head motion (degrees): base idle noise + speaking energy + nods on emphasis + listener nods
        nods = np.zeros(n, np.float32)
        f = r.randint(fps, 3 * fps)
        while f < n:
            if osp[f] and not sp[f]:
                for k in range(int(0.9 * fps)):
                    if f + k < n: nods[f + k] += 5.0 * math.sin(math.pi * 2 * k / (0.45 * fps)) * (1 - k / (0.9 * fps))
                f += int(r.uniform(3.5, 7.0) * fps)
            else: f += int(0.5 * fps)
        ch[f"{host}.head_x"] = (2.0 * noise1(t, seed + 21 + hi) + 4.0 * emph * spk_s + nods - 2.0 * spk_s).astype(np.float32)
        ch[f"{host}.head_y"] = (3.0 * noise1(t * 0.7, seed + 31 + hi) + 4.0 * spk_s * noise1(t * 1.3, seed + 41 + hi) + 3.0 * lis_s).astype(np.float32)
        ch[f"{host}.head_z"] = (4.0 * noise1(t * 0.5, seed + 51 + hi) + 6.0 * spk_s * noise1(t, seed + 61 + hi)).astype(np.float32)
        # glance at camera sometimes while speaking (0..1)
        gl = []; f = 0
        while f < n:
            if sp[f] and r.random() < 0.05:
                d = int(r.uniform(1.0, 2.0) * fps); gl.append((f + d / 2, d, 1.0)); f += d + 4 * fps
            else: f += fps // 2
        glance = np.clip(bump(n, gl, 0), 0, 1)
        ch[f"{host}.glance"] = glance
        # seeded random look-at: 1 = turned to the co-host's face, 0 = camera/forward (see gaze.py); a camera glance wins
        ch[f"{host}.look"] = (gaze.look_schedule(sp > 0, osp > 0, fps, seed, hi) * (1 - glance)).astype(np.float32)
        ch[f"{host}.saccade_x"] = (np.round(noise1(t * 1.7, seed + 71 + hi) * 3) / 3 * 2.5).astype(np.float32)
        ch[f"{host}.saccade_z"] = (np.round(noise1(t * 1.3, seed + 81 + hi) * 3) / 3 * 3.5).astype(np.float32)
        # body
        ch[f"{host}.breath"] = (0.5 + 0.5 * np.sin(t * 2 * math.pi / r.uniform(3.4, 4.2) + r.random() * 6)).astype(np.float32)
        ch[f"{host}.lean"] = (spk_s * 5.0 + 2.0 * noise1(t * 0.3, seed + 91 + hi)).astype(np.float32)
        # hand gestures while speaking: list of (center, width, amp) bumps per type
        gR, gL, gB, sh = [], [], [], []
        f = r.randint(fps // 2, 2 * fps)
        while f < n:
            if sp[f]:
                kind = r.choices(["right", "left", "both", "shrug"], [0.45, 0.25, 0.22, 0.08])[0]
                d = int(r.uniform(1.0, 2.4) * fps); a = r.uniform(0.6, 1.0)
                {"right": gR, "left": gL, "both": gB, "shrug": sh}[kind].append((f + d / 2, d, a))
                f += d + int(r.uniform(2.0, 5.0) * fps)
            else: f += fps // 3
        both = bump(n, gB, 0)
        ch[f"{host}.gesture_r"] = np.clip(bump(n, gR, 0) + both, 0, 1)
        ch[f"{host}.gesture_l"] = np.clip(bump(n, gL, 0) + both, 0, 1)
        ch[f"{host}.shrug"] = np.clip(bump(n, sh, 0), 0, 1)
        ch[f"{host}.hand_wobble"] = (noise1(t * 2.5, seed + 101 + hi)).astype(np.float32)
        # Laughter proxy: short loudness spikes while speaking lift the smile channel.
        laugh = smooth_ar(np.clip((lv - 0.72) * 3.5, 0, 1) * sp, 0.75, 0.18)
        ch[f"{host}.smile"] = np.clip(
            0.3 + 0.4 * lis_s * (0.5 + 0.5 * noise1(t * 0.4, seed + 111 + hi)) + 0.55 * laugh, 0, 1
        ).astype(np.float32)
    return ch

def _speech_sig(jotha, hez, fps, max_seconds):
    # "v2" bumps the cache when mouth/smile feature math changes (fricative gate + laughter smile).
    parts = ["v2", str(fps), repr(float(max_seconds))]
    for p in (jotha, hez):
        st = os.stat(p)
        parts.append(f"{st.st_size}:{st.st_mtime_ns}")
    return "|".join(parts)

def _load_speech(path, sig):
    """Speech features saved beside a job, so a style click does not decode the tracks again."""
    if not os.path.isfile(path):
        return None
    with np.load(path) as z:
        if str(z["sig"].item()) != sig:
            return None
        speaking = {"Jotha": z["sp_j"], "Hez": z["sp_h"]}
        level = {"Jotha": z["lv_j"], "Hez": z["lv_h"]}
        feat = {}
        for h, tag in (("Jotha", "j"), ("Hez", "h")):
            feat[h] = dict(level=level[h], open=z[f"open_{tag}"], wide=z[f"wide_{tag}"])
        return feat, speaking, level, int(z["n"])

def _save_speech(path, sig, n, feat, speaking, level):
    np.savez_compressed(
        path, sig=np.array(sig), n=np.int32(n),
        sp_j=np.asarray(speaking["Jotha"]), sp_h=np.asarray(speaking["Hez"]),
        lv_j=np.asarray(level["Jotha"]), lv_h=np.asarray(level["Hez"]),
        open_j=np.asarray(feat["Jotha"]["open"]), open_h=np.asarray(feat["Hez"]["open"]),
        wide_j=np.asarray(feat["Jotha"]["wide"]), wide_h=np.asarray(feat["Hez"]["wide"]),
    )

def _write_edl(path, fps, n, style, shots):
    payload = dict(
        fps=fps, frames=n, seconds=n / fps, style=style,
        shots=[dict(s, t0=round(s["start"] / fps, 2), t1=round(s["end"] / fps, 2)) for s in shots],
    )
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    os.replace(tmp, path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jotha", required=True); ap.add_argument("--hez", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=int, default=24); ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-seconds", type=float, default=0)
    ap.add_argument("--style", default="podcast", choices=["podcast", "cinematic", "interview", "wide"])
    ap.add_argument("--shots-only", default="", help="write only this shot list; leave perf.npz and shots.json alone")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    cache = os.path.join(a.out, "speech.npz")
    sig = _speech_sig(a.jotha, a.hez, a.fps, a.max_seconds)
    loaded = _load_speech(cache, sig)
    if loaded:
        feat, speaking, level, n = loaded
    else:
        feat, speaking, level = {}, {}, {}
        data = {h: load_audio(p) for h, p in (("Jotha", a.jotha), ("Hez", a.hez))}
        dur = max(len(x) / sr for x, sr in data.values())
        if a.max_seconds: dur = min(dur, a.max_seconds)
        n = int(math.ceil(dur * a.fps))
        dbs = {h: frame_features(x, sr, a.fps, n) for h, (x, sr) in data.items()}
        for h in dbs:
            o = "Hez" if h == "Jotha" else "Jotha"
            db, zcr = dbs[h]; odb = dbs[o][0]
            # mic-bleed suppression: duck this track when the other is much louder
            duck = np.clip((odb - db - 6) / 10, 0, 1); db = db - 25 * duck
            lv = norm_level(db); level[h] = lv
            sp = vad(lv, a.fps); speaking[h] = sp
            op = smooth_ar(np.clip(lv * 1.25, 0, 1) ** 0.8, 0.85, 0.45) * smooth_ar(sp.astype(np.float32), 0.6, 0.25)
            zz = zcr[sp] if sp.any() else zcr
            lo, hi = (np.percentile(zz, 10), np.percentile(zz, 90)) if len(zz) else (0, 1)
            wide = smooth_ar(np.clip((zcr - lo) / max(1e-4, hi - lo), 0, 1), 0.5, 0.3)
            # Soften closed-mouth chatter: high ZCR + mid level ≈ fricative/sibilant, keep lips nearer shut.
            fric = wide * np.clip(1.0 - np.abs(lv - 0.45) / 0.35, 0, 1)
            op = (op * (1.0 - 0.55 * fric)).astype(np.float32)
            feat[h] = dict(level=lv, open=op, wide=wide.astype(np.float32))
        _save_speech(cache, sig, n, feat, speaking, level)
    shots, holder = direct(speaking, level, a.fps, a.seed, style=a.style)
    if a.shots_only:
        _write_edl(a.shots_only, a.fps, n, a.style, shots)
        print(f"style={a.style} frames={n} ({n / a.fps:.1f}s) shots={len(shots)}")
        return
    ch = perform(feat, speaking, holder, a.fps, a.seed)
    # camera plan as per-frame arrays
    cam_idx = np.zeros(n, np.int16); prog = np.zeros(n, np.float32); move = np.zeros(n, np.int8); punch = np.zeros(n, np.float32)
    MOVES = {"static": 0, "push": 1, "drift": 2}
    for s in shots:
        a0, b0 = s["start"], s["end"]; cam_idx[a0:b0] = CAMS.index(s["cam"]); move[a0:b0] = MOVES[s["move"]]
        prog[a0:b0] = np.linspace(0, 1, b0 - a0, endpoint=False); 
        for p in s["punch"]: punch[p:b0] = 1.0
    ch["cam.index"] = cam_idx; ch["cam.progress"] = prog; ch["cam.move"] = move; ch["cam.punch"] = punch
    ch["shot.id"] = np.zeros(n, np.int32)
    for i, s in enumerate(shots): ch["shot.id"][s["start"]:s["end"]] = i
    np.savez_compressed(os.path.join(a.out, "perf.npz"), fps=a.fps, n=n, seed=a.seed, cams=np.array(CAMS), **{k: np.asarray(v) for k, v in ch.items()})
    with open(os.path.join(a.out, "shots.json"), "w") as f:
        json.dump(dict(fps=a.fps, frames=n, seconds=n / a.fps, shots=[dict(s, t0=round(s["start"] / a.fps, 2), t1=round(s["end"] / a.fps, 2)) for s in shots]), f, indent=1)
    print(f"frames={n} ({n / a.fps:.1f}s) shots={len(shots)} speaking J={speaking['Jotha'].mean():.2f} H={speaking['Hez'].mean():.2f}")
    for s in shots: print(f"  {s['start'] / a.fps:6.2f}-{s['end'] / a.fps:6.2f}s {s['cam']:<14} {s['move']:<6} punch={len(s['punch'])}")

if __name__ == "__main__":
    main()
