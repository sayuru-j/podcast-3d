# Run CapLanthe 3D on your own PC (RTX 2080)

This is the pre-model proof of concept (placeholder characters, plain studio).

## Install (once)
1. Blender 4.2 LTS: https://www.blender.org/download/lts/4-2/
2. Python 3.10+ with numpy: `pip install numpy`
3. ffmpeg on PATH (Windows: `winget install Gyan.FFmpeg`)
4. Windows only: Git for Windows (gives you Git Bash to run the .sh scripts)

## Run (Git Bash on Windows, or any Linux/macOS terminal)
```bash
cd caplanthe-3d
export BLENDER="/c/Program Files/Blender Foundation/Blender 4.2/blender.exe"   # adjust to your install
# Windows: if `python3` isn't found, run:  alias python3=python
JOBS=1 SAMPLES=32 RES=1920x1080 ./scripts/run_episode.sh samples/jotha-track.wav samples/hez-track.wav renders/poc.mp4
```
- `JOBS=1` is best on one GPU (Eevee uses the GPU; several parallel jobs fight over it). Try `JOBS=2` if VRAM allows.
- `SAMPLES` = quality (8 fast/noisy, 32-64 clean). `RES` = render size; `UPSCALE` = final output size.
- `MAXSEC=30` renders only the first 30 s (quick test). `SEED=` changes the camera edit.
- Chunks are resumable: re-running skips chunks already finished in `work/<name>/chunks/`.
- Open `scene/caplanthe.blend` in Blender to look around the set/characters.

## Rebuild the scene from scripts (optional)
`run_episode.sh` / `run_episode.py` now rebuild `scene/caplanthe.blend` automatically when it is missing, older than any build
script/asset, or has no matching build stamp (`scripts/scene_stale.py`); force with `REBUILD=1` (sh) or `--rebuild` (py).
After a pull, if you still see the old red armchairs, just delete `scene/caplanthe.blend` (never commit the .blend / .stamp).
```bash
rm scene/caplanthe.blend && ./scripts/blender.sh --python scripts/build_scene.py
```

## Update 2026-12-03: Meshy characters (default)
- `CAPLANTHE_CHARS=meshy` (default) uses the seated Meshy/Mixamo exports in `assets/meshy/seated/{jotha_sit,hez_sit}/`
  (falls back to `assets/meshy/jotha.fbx` / `hez.fbx`). `CAPLANTHE_CHARS=procedural` = old placeholder characters.
- `CAPLANTHE_PROPS=lowpoly` (default) = free low-poly props from `assets/props/` (credits in SOURCES.md); `=procedural` = old props.
- Rebuild the scene after changing anything (Windows PowerShell):
    `$env:CAPLANTHE_CHARS="meshy"; & "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" -b --factory-startup --python scripts\build_scene.py`
  then render as before: `python scripts\run_episode.py --blender "C:\...\blender.exe" --res 1920x1080 --samples 16`
- Where things are placed: chair + character positions/angles = `LAYOUT` in `scripts/build_studio.py` (loc, rot in degrees);
  chairs follow it in `build_props_lowpoly.build()` (procedural low-poly tripod chair `tripod_chair()`, seat centre
  `CHAIR_BACK`=0.15 m behind the host root, same rotation; `CAPLANTHE_CHAIR=armchair` brings back the old boxy armchair); characters in
  `build_meshy.build()` (seat height ray-cast, feet put on the floor, chair height scaled to the take, hand IK targets
  `<Tag>_WristL/R` on the table, `POSE` dict for offsets). Sit-idle loop: `build_meshy.make_idle()` (one continuous upright
  range of the Mixamo clip, src 575..641->1..61, crossfaded at the loop close, sampled every 24 fps frame at
  `CAPLANTHE_IDLE_SPEED`=0.5 (~4.2 s loop), cycled on an NLA track, Hez phase-offset 1.3 s).
- Face: `scripts/meshy_face.py` (auto-detects eyes/mouth from the texture, adds Half/Open/O/Wide/Smile/BrowUp/BrowFrown
  shape keys + mouth cavity + blink lids, driven by `<Tag>_Root` props). Lip sync/blink/head nods come from render_chunk.py.
- Look-at: `scripts/gaze.py`. analyze_audio.py writes a seeded `<Host>.look` channel (same `--seed` as the camera
  director, default 7): each host turns chest/neck/head to the co-host's face for 2-5 s holds (~1/3 of the time,
  listener more often than talker), otherwise faces camera/forward. render_chunk.py keys it on Spine02/neck/Head
  (COMBINE over the sit-idle). Older perf.npz files without the channel get the same kind of schedule derived on the fly.
  Stills of both states: `blender -b scene/caplanthe.blend -P scripts/meshy_snapshots.py -- renders/snapshots tripod 16 look`.
