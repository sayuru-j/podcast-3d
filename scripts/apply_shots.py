#!/usr/bin/env python3
"""Put a hand-edited shot list into perf.npz.

  python scripts/apply_shots.py --perf work/ui/<id>/perf.npz --shots work/ui/<id>/shots.edit.json [--out other.npz]

analyze_audio.py picks the shots automatically. This script leaves every other channel in perf.npz as it is and rebuilds
only the five camera arrays (cam.index, cam.progress, cam.move, cam.punch, shot.id) with the same formulas, from a list
written in frames:

  {"shots": [{"cam": "CamCU_Hez", "move": "push", "start": 0, "end": 72, "punch": []}, ...]}

Shots that run past the end of the performance are cut off, so a short preview of a long edit works."""
import argparse, json, os
import numpy as np

MOVES = {"static": 0, "push": 1, "drift": 2}


def apply(perf_path, shots, out_path=None):
    with np.load(perf_path) as z:
        data = {k: z[k] for k in z.files}
    n = int(data["n"])
    cams = [str(c) for c in data["cams"]]
    cam_idx = np.zeros(n, np.int16); prog = np.zeros(n, np.float32)
    move = np.zeros(n, np.int8); punch = np.zeros(n, np.float32); shot_id = np.zeros(n, np.int32)
    for i, s in enumerate(shots):
        s0, e0 = int(s["start"]), int(s["end"])
        a0, b0 = max(0, s0), min(n, e0)
        if b0 <= a0:
            continue
        cam_idx[a0:b0] = cams.index(s["cam"]); move[a0:b0] = MOVES[s["move"]]
        full = np.linspace(0, 1, e0 - s0, endpoint=False)          # progress runs over the whole shot, then is cut to the span
        prog[a0:b0] = full[a0 - s0:b0 - s0]
        for p in s.get("punch") or []:
            if a0 <= p < b0:
                punch[p:b0] = 1.0
        shot_id[a0:b0] = i
    data["cam.index"] = cam_idx; data["cam.progress"] = prog; data["cam.move"] = move
    data["cam.punch"] = punch; data["shot.id"] = shot_id
    out = out_path or perf_path
    tmp = out + ".tmp.npz"
    np.savez_compressed(tmp, **data)
    os.replace(tmp, out)
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--perf", required=True); ap.add_argument("--shots", required=True); ap.add_argument("--out")
    a = ap.parse_args()
    with open(a.shots, encoding="utf-8") as fh:
        shots = json.load(fh)["shots"]
    apply(a.perf, shots, a.out)
    print(f"camera plan rewritten: {len(shots)} shots")


if __name__ == "__main__":
    main()
