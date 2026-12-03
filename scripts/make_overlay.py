"""Transparent overlay PNG for the final composite (no wordmark; the CAPLANTHE text was removed).
Kept as a blank layer so run_episode.sh / run_episode.py can still overlay it without changes."""
import sys
from PIL import Image
W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1920x1080").split("x"))
out = sys.argv[1]
Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(out)
