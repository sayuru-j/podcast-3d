#!/bin/bash
# Run Blender headless. Eevee needs an OpenGL context; on GPU-less boxes we use Xvfb + Mesa llvmpipe.
DIR="$(cd "$(dirname "$0")/.." && pwd)"
BL="${BLENDER:-$DIR/tools/blender/blender}"
if [ -z "$DISPLAY" ] && command -v xvfb-run >/dev/null; then
  exec xvfb-run -a -s "-screen 0 1920x1080x24" "$BL" -b --factory-startup "$@"
else
  exec "$BL" -b --factory-startup "$@"
fi
