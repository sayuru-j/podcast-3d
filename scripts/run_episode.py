#!/usr/bin/env python3
"""Cross-platform (Windows/macOS/Linux) version of run_episode.sh.

  python scripts/run_episode.py JOTHA.wav HEZ.wav renders/ep01.mp4 --blender "C:/Program Files/Blender Foundation/Blender 4.2/blender.exe"
      [--res 1920x1080] [--samples 16] [--jobs 1] [--chunk 1440] [--seed 7] [--fps 24] [--max-seconds 0] [--rebuild]

The scene is rebuilt automatically when scene/caplanthe.blend is missing or older than its build scripts/assets
(see scene_stale.py); --rebuild forces it.

Needs: Python 3 with numpy, ffmpeg on PATH, Blender 4.2. On a GPU machine use --jobs 1 (Eevee already
saturates the GPU); on a CPU-only Linux box use --jobs 4 (runs under xvfb-run automatically)."""
import argparse, math, os, subprocess, sys, time, shutil
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ap = argparse.ArgumentParser()
ap.add_argument("jotha"); ap.add_argument("hez"); ap.add_argument("out")
ap.add_argument("--blender", default=os.environ.get("BLENDER") or shutil.which("blender") or os.path.join(ROOT, "tools", "blender", "blender"))
ap.add_argument("--res", default=None); ap.add_argument("--samples", type=int, default=16)
ap.add_argument("--jobs", type=int, default=1); ap.add_argument("--chunk", type=int, default=1440)
ap.add_argument("--seed", type=int, default=7); ap.add_argument("--fps", type=int, default=24)
ap.add_argument("--max-seconds", type=float, default=0); ap.add_argument("--rebuild", action="store_true")
ap.add_argument("--shots", default="", help="hand-edited shot list (frames, JSON) that replaces the director's camera plan")
ap.add_argument("--perf", default="", help="render this performance file as-is, so the movie uses its camera cut instead of analyzing the audio again")
ap.add_argument("--scene", default="", help="render this .blend (a per-project cast scene) instead of scene/caplanthe.blend")
ap.add_argument("--titles", default="", help="ASS subtitle file (see make_titles.py) burned into the final video; blank/missing keeps the overlay-only path")
ap.add_argument("--aspect", default="16x9", choices=["16x9", "1x1", "9x16"], help="frame shape; sets the default --res and the camera fit in render_chunk")
for k in ("jaw", "gesture", "look-partner", "blink"):     # performance knobs, forwarded to render_chunk.py when given
    ap.add_argument("--" + k, default=None)
ap.add_argument("--cel", default=None, help="1 enables Spider-Verse cel shading in render_chunk; 0 turns it off")
ap.add_argument("--mood", default=None, help="1 enables the mood-light look (scripts/apply_moodlight.py) in render_chunk, 0 turns it off; replaces --cel when both are 1")
MOOD_KNOBS = ("sun-color", "sun-strength", "key-color", "key-strength", "ink-thickness", "ink-jitter", "desat", "shadow-color", "gobo")
for k in MOOD_KNOBS:      # mood-light tuning, forwarded to render_chunk.py when given: colours are linear "R,G,B"; --mood-gobo 0 none, 1 blinds, 2 window
    ap.add_argument("--mood-" + k, default=None)
a = ap.parse_args()
if a.res is None: a.res = {"16x9": "1920x1080", "1x1": "1080x1080", "9x16": "1080x1920"}[a.aspect]
os.chdir(ROOT)
name = os.path.splitext(os.path.basename(a.out))[0]; work = os.path.join("work", name); os.makedirs(os.path.join(work, "chunks"), exist_ok=True)
def blender(args):
    cmd = [a.blender, "-b", "--factory-startup"] + args
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24"] + cmd
    return cmd
t0 = time.time()
sys.path.insert(0, os.path.join(ROOT, "scripts")); import scene_stale
why = "--rebuild" if a.rebuild else scene_stale.stale_reason()      # missing / build inputs newer / stamp mismatch
if a.scene: why = None                                              # a cast scene is built by the desk; the master is not used
if a.perf: why = None                                               # the desk owns the blend and its look; do not wipe the lights
if why:
    print("rebuilding scene/caplanthe.blend:", why, flush=True)
    subprocess.run(blender(["--python", "scripts/build_scene.py"]), check=True)
import numpy as np
if a.perf:
    # The desk's cut already lives in this file (the same one a still renders). A fresh analysis would
    # direct the episode again and the movie would not match the timeline.
    perf_path = os.path.abspath(a.perf)
    with np.load(perf_path) as z:
        fps = int(z["fps"]); n = int(z["n"])
    a.fps = fps
    if a.max_seconds:
        n = min(n, max(1, int(math.ceil(float(a.max_seconds) * fps))))
    print(f"cut {perf_path} frames={n} ({n / fps:.1f}s)", flush=True)
else:
    subprocess.run([sys.executable, "scripts/analyze_audio.py", "--jotha", a.jotha, "--hez", a.hez, "--out", work, "--fps", str(a.fps),
                    "--seed", str(a.seed), "--max-seconds", str(a.max_seconds)], check=True)
    perf_path = os.path.join(work, "perf.npz")
    if a.shots:
        subprocess.run([sys.executable, "scripts/apply_shots.py", "--perf", perf_path, "--shots", a.shots], check=True)
    with np.load(perf_path) as z:
        n = int(z["n"])
knobs = [x for k in ("jaw", "gesture", "look-partner", "blink") if getattr(a, k.replace("-", "_")) is not None
         for x in ("--" + k, str(getattr(a, k.replace("-", "_"))))]
if a.cel is not None:
    knobs.extend(["--cel", str(a.cel)])
if a.mood is not None:
    knobs.extend(["--mood", str(a.mood)])
    knobs.extend(x for k in MOOD_KNOBS if getattr(a, "mood_" + k.replace("-", "_")) is not None
                 for x in ("--mood-" + k, str(getattr(a, "mood_" + k.replace("-", "_")))))
chunks = []; procs = []
for s in range(0, n, a.chunk):
    e = min(n, s + a.chunk); c = os.path.abspath(os.path.join(work, "chunks", f"c{s:06d}.mp4")); chunks.append(c)
    if os.path.exists(c) and os.path.getsize(c) > 0: continue
    procs.append((s, e, c))
running = []
while procs or running:
    while procs and len(running) < a.jobs:
        s, e, c = procs.pop(0)
        log = open(c + ".log", "w")
        p = subprocess.Popen(blender([a.scene or "scene/caplanthe.blend", "--python", "scripts/render_chunk.py", "--", "--perf", perf_path,
                                      "--start", str(s), "--end", str(e), "--out", c + ".tmp.mp4", "--samples", str(a.samples), "--res", a.res, "--aspect", a.aspect] + knobs),
                             stdout=log, stderr=subprocess.STDOUT)
        running.append((p, c, log)); print(f"render frames {s}-{e}")
    time.sleep(2)
    for item in list(running):
        p, c, log = item
        if p.poll() is not None:
            log.close(); running.remove(item)
            if p.returncode == 0: os.replace(c + ".tmp.mp4", c); print("done", os.path.basename(c))
            else: sys.exit(f"chunk failed, see {c}.log")
t1 = time.time()
with open(os.path.join(work, "chunks.txt"), "w") as f:
    for c in chunks: f.write("file '" + c.replace("\\", "/") + "'\n")
W, H = a.res.split("x")
os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
def ff_path(p):
    """Escape a path for an ffmpeg filter option (Windows-safe: forward slashes, drive colon escaped, quoted)."""
    p = p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return "'" + p + "'"
titles = ""
if a.titles and os.path.isfile(a.titles) and os.path.getsize(a.titles) > 0:
    titles = os.path.join(work, "titles.ass")                # copied under work/ so the filter gets a short relative path
    if os.path.abspath(a.titles) != os.path.abspath(titles): shutil.copyfile(a.titles, titles)
elif a.titles:
    print(f"titles file missing/empty, using overlay only: {a.titles}", flush=True)
if titles:
    # scale, then burn the ASS captions straight onto the video (the blank overlay layer is skipped)
    inputs = ["-i", a.hez]; vf = f"[0:v]scale={W}:{H}:flags=lanczos[v0];[v0]ass={ff_path(titles)}[v];"
else:
    subprocess.run([sys.executable, "scripts/make_overlay.py", os.path.join(work, "overlay.png"), a.res], check=True)
    inputs = ["-i", a.hez, "-i", os.path.join(work, "overlay.png")]; vf = f"[0:v]scale={W}:{H}:flags=lanczos[v0];[v0][3:v]overlay=0:0[v];"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(work, "chunks.txt"), "-i", a.jotha] + inputs + ["-filter_complex",
                vf + "[1:a][2:a]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]",
                "-map", "[v]", "-map", "[a]", "-t", str(n / a.fps), "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out], check=True)
print(f"DONE {a.out}: {n} frames ({n / a.fps:.1f}s video), render {t1 - t0:.0f}s = {(t1 - t0) / (n / a.fps / 60):.0f}s per video-minute")
