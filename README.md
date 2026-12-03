# CapLanthe 3D – audio-driven podcast animation (Blender 4.2, Eevee)

Two per-speaker audio tracks in → finished multi-camera podcast video out. Everything is a Python
script, so the scene, the animation and the camera edit are reproducible from the same inputs + seed.

## Look (episode 1)
Soft off-white infinity-cove studio, warm even lighting, rustic wooden table, two boom-arm mics,
vintage mixer with live VU needles, mug, books, notebooks, headphones, red low-poly tripod chairs.
Jotha left (wavy swept-back hair, beard, black shirt), Hez right (short textured hair, full beard,
glasses, over-ear headphones, black knit sweater). Small CAPLANTHE wordmark top-left.
(The earlier vintage-study set is still in `scripts/build_set.py` but is no longer used.)

## Layout
```
scripts/
  build_scene.py        builds everything -> scene/caplanthe.blend (cameras, render + compositor settings)
  build_studio.py       cove, table + props, chairs, lights (episode-1 look). LAYOUT = seat positions
  build_characters.py   Jotha + Hez (procedural, rigged with empties), mics aimed at their mouths
  build_set.py          shared materials, mic builder, chair recolour (+ legacy study set)
  lib.py                geometry/material helpers
  analyze_audio.py      audio -> per-frame performance + camera edit (numpy only, no Blender)
  render_chunk.py       applies the performance to a frame range and renders it (one Blender process)
  run_episode.py        cross-platform end-to-end runner (Windows/Linux/macOS)
  run_episode.sh        same for Linux (parallel CPU chunks, xvfb for GPU-less boxes)
  char_preview.py       quick portrait renders of the characters
  make_overlay.py       CAPLANTHE wordmark PNG
  fetch_assets.py / make_textures.py   (re)create assets/
scene/caplanthe.blend   built scene (run_episode auto-rebuilds it when scripts/assets change; still showing armchairs after a pull -> delete it)
renders/                outputs
```

## Run it
Requirements: Blender 4.2 LTS, Python 3 + numpy, ffmpeg on PATH.

```bash
# (re)build the scene – ~5 s
blender -b --factory-startup --python scripts/build_scene.py

# full pipeline: audio in -> video out
python scripts/run_episode.py JOTHA.wav HEZ.wav renders/ep01.mp4 --blender /path/to/blender \
       --res 1920x1080 --samples 16 --jobs 1 --chunk 1440
# Linux/CPU box:  RES=1280x720 SAMPLES=8 JOBS=4 CHUNK=120 scripts/run_episode.sh J.wav H.wav renders/out.mp4
```
Steps inside: `analyze_audio.py` → `work/<name>/perf.npz` + `shots.json` (edit decision list) →
N chunks rendered by `render_chunk.py` (finished chunks are skipped, so a crashed 1-hour render resumes) →
ffmpeg concat + both tracks mixed + wordmark → MP4.

Single still for checking a frame:
```bash
blender -b scene/caplanthe.blend --python scripts/render_chunk.py -- --perf work/poc/perf.npz \
        --still renders/frame.png --frame 100 --samples 16 --res 1920x1080
```

## What is driven by the audio
* **Lip sync**: per-frame RMS (24 fps, 1.5-frame windows) → mouth open (fast attack / slower release),
  zero-crossing rate → mouth width (ee/ss = wide, oo/oh = round), jaw + lower beard rotate with it.
  Simple mic-bleed suppression (a track is ducked when the other one is ≥6 dB louder).
* **Voice activity** per host (threshold + 0.35 s hang-over) → who holds the floor.
* **Performance**: blinks (2–5 s, faster while talking), brow raises on loudness onsets, head
  nods/tilts/turns (seeded smooth noise + speech energy), seeded random look-at (gaze.py: 2-5 s holds turned to the co-host's face,
  otherwise camera/forward) with occasional glances to camera, listener nods, breathing, forward lean while talking, hand gestures
  (right/left/both/shrug) while talking, VU needles follow each host.
* **Auto director** (seeded): opens on the wide, then speaker shots (close-up / medium / over-the-shoulder
  / two-shot), reaction cuts to the listener mid-turn, wide/two/table shots on silence, min 1.6 s /
  max 7 s shots, cuts land ~3 frames after a turn change, slow push-ins / drifts, punch-in on loud
  spikes, gentle handheld float, DOF focused on the subject. One `DirectorCam` is keyed per frame,
  so cuts are exact. `shots.json` lists every shot.

## Scaling to 1 h+
* Analysis is linear and tiny (1 h ≈ 86 k frames ≈ a few MB of float32).
* `render_chunk.py` keys only its own frame range, so memory/time per chunk is constant.
* Chunks are independent processes → run in parallel or across machines; resumable.
* Final concat is a stream copy + one encode.

## Measured render speed
This box has **no GPU** (Eevee runs on Mesa llvmpipe software OpenGL), so numbers here are worst case:

| setting | measured |
|---|---|
| 960×540, 8 samples, 1 process | ~11 s/frame sampling (+6 s scene load / shader compile per process) |
| 1280×720, 8 samples, 4 parallel processes | ~25 s/frame per process ≈ **6.3 s/frame effective** → ~2.5 h per video-minute |
| 1920×1080, 16 samples still | ~35 s/frame |

So the full 20 s PoC video (480 frames) needs ~50 min of this box; the 1080p stills are in `renders/`.
On a desktop GPU (e.g. RTX 2080) Eevee on this scene should be roughly 0.5–1.5 s/frame at 1080p/16
samples (estimate, not measured here) → ~12–35 min per video-minute, i.e. a 1 h episode overnight.
Use `--jobs 1` on a GPU; increase `--chunk` to 1440 (1 min) to amortise the per-process start-up.

## Current outputs
* `renders/still-wide.png`, `renders/still-closeup.png`, `renders/still-twoshot.png` – 1080p, frames of the PoC edit.
* `renders/poc.mp4` – see status in the report (rendering was moved to Jotha's GPU).
* `renders/models/` – character model snapshots (next phase).

## What it takes to reach real quality
1. **Characters** (biggest gap): proper sculpted/subdivided heads with shape-key visemes, real hair
   clumps, hands with fingers, an armature with weights instead of rigid parts. (In progress: next phase.)
2. Better lip sync: phoneme alignment (e.g. Rhubarb Lip Sync / Montreal Forced Aligner / a wav2vec
   phoneme model) → 8–10 visemes instead of RMS + ZCR.
3. Animation polish: a library of hand-made gesture clips (NLA) chosen by the director, eye darts,
   blendshape smiles/laughs from laughter detection.
4. Lighting/render: GPU Eevee with ray-traced shadows/AO or Cycles for hero shots, 16–32 samples, motion blur.
5. Director: shot grammar tuned on real podcasts, avoid jump cuts between two shots of the same subject.

Asset sources & licences: see `SOURCES.md`.

## Props (low-poly pack)
`CAPLANTHE_PROPS=lowpoly` (default) imports the free low-poly models in `assets/props/` (see SOURCES.md for authors/licences)
via `scripts/build_props_lowpoly.py`: joined to one `LP_<name>` object each, scaled to the existing layout, recoloured
(warm wood, burgundy chairs, near-black headphones, warm mixer), flat shaded. The procedural props are still built and
parked in the hidden collection `ProceduralProps_fallback`; `CAPLANTHE_PROPS=procedural` keeps them instead.
Mics and the VU meter housings/needles stay procedural (the needles are audio-driven by render_chunk.py).
Character slots/rig (`<Tag>_Root`, HeadPiv, Shoulder/Elbow/Wrist, root shape-key props) are untouched.
Prop-only renders: `blender -b scene/caplanthe.blend -P scripts/props_snapshots.py -- renders/models 16`
-> `renders/models/props_wide.png`, `renders/models/props_table_closeup.png` (~10 s per 1080p frame on this CPU box).
