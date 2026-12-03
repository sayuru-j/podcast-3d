#!/bin/bash
# CapLanthe 3D pipeline: two per-speaker audio tracks in -> finished podcast video out.
#   scripts/run_episode.sh JOTHA.wav HEZ.wav OUT.mp4 [options via env]
# Env knobs: REBUILD=1 (force scene rebuild)  RES=1280x720  SAMPLES=8  JOBS=4  CHUNK=120 (frames)  SEED=7  FPS=24  UPSCALE=1920x1080  MAXSEC=0  WORK=work/<name>
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"; cd "$DIR"
J="$1"; H="$2"; OUT="$3"
RES="${RES:-1280x720}"; SAMPLES="${SAMPLES:-8}"; JOBS="${JOBS:-4}"; CHUNK="${CHUNK:-120}"; SEED="${SEED:-7}"; FPS="${FPS:-24}"
UPSCALE="${UPSCALE:-1920x1080}"; MAXSEC="${MAXSEC:-0}"
NAME="$(basename "${OUT%.*}")"; WORK="${WORK:-work/$NAME}"; mkdir -p "$WORK/chunks"
T0=$(date +%s)
# 1) scene (deterministic): rebuilt when missing, older than any build script/asset, or REBUILD=1 (see scene_stale.py)
if [ "${REBUILD:-0}" = "1" ]; then WHY="forced (REBUILD=1)"; else WHY="$(python3 scripts/scene_stale.py || true)"; fi
if [ -n "$WHY" ]; then echo "rebuilding scene/caplanthe.blend: $WHY"; ./scripts/blender.sh --python scripts/build_scene.py >/dev/null; fi
# 2) audio -> lip sync, idle motion, gestures, camera edit
python3 scripts/analyze_audio.py --jotha "$J" --hez "$H" --out "$WORK" --fps "$FPS" --seed "$SEED" --max-seconds "$MAXSEC" | tee "$WORK/analyze.log"
N=$(python3 -c "import numpy as np;print(int(np.load('$WORK/perf.npz')['n']))")
# 3) render chunks in parallel (each chunk = independent Blender process; resumable: finished chunks are skipped)
: > "$WORK/chunks.txt"; TASKS=()
for ((s=0; s<N; s+=CHUNK)); do
  e=$((s+CHUNK)); [ $e -gt $N ] && e=$N; c=$(printf "%s/chunks/c%06d.mp4" "$WORK" $s)
  echo "file '$(realpath -m "$c")'" >> "$WORK/chunks.txt"
  [ -s "$c" ] && continue
  TASKS+=("$s $e $c")
done
printf '%s\n' "${TASKS[@]}" | grep . | xargs -P "$JOBS" -L 1 bash -c \
  './scripts/blender.sh scene/caplanthe.blend --python scripts/render_chunk.py -- --perf '"$WORK"'/perf.npz --start $0 --end $1 --out $2.tmp.mp4 --samples '"$SAMPLES"' --res '"$RES"' > $2.log 2>&1 && mv $2.tmp.mp4 $2 && grep CHUNK_DONE $2.log' || true
T1=$(date +%s)
# 4) concat + audio mix + wordmark + upscale
python3 scripts/make_overlay.py "$WORK/overlay.png" "$UPSCALE"
DUR=$(python3 -c "print($N/$FPS)")
ffmpeg -y -v error -f concat -safe 0 -i "$WORK/chunks.txt" -i "$J" -i "$H" -i "$WORK/overlay.png" \
  -filter_complex "[0:v]scale=${UPSCALE/x/:}:flags=lanczos[v0];[v0][3:v]overlay=0:0[v];[1:a][2:a]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]" \
  -map "[v]" -map "[a]" -t "$DUR" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart "$OUT"
T2=$(date +%s)
echo "DONE $OUT frames=$N video_seconds=$DUR render_wall=$((T1-T0))s total_wall=$((T2-T0))s jobs=$JOBS res=$RES samples=$SAMPLES" | tee "$WORK/timing.txt"
