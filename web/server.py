#!/usr/bin/env python3
"""Local Podcast3D desk: upload both host tracks, inspect the cut, render a still, a small preview, or an export.

    python web/server.py
    open http://127.0.0.1:8765

Uses the existing pipeline (analyze_audio.py, run_episode.py). One render at a time.
"""
import cgi
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
WEB = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(WEB, "static")
DIST = os.path.join(WEB, "app", "dist")
JOBS = os.path.join(ROOT, "work", "ui")
LOOK_PATH = os.path.join(JOBS, "look.json")
PRESETS_PATH = os.path.join(JOBS, "presets.json")
DEFAULT_LOOK = {"key": 420.0, "graze": 2400.0, "sides": 700.0, "amber": 700.0, "exposure": 0.0}
# Looks that ship with the desk. They list ahead of the saved ones and cannot be removed or overwritten.
BUILTIN_PRESETS = [
    {"id": "d0000001", "name": "Studio Default", "key": 420.0, "graze": 2400.0, "sides": 700.0, "amber": 700.0, "exposure": 0.0},
    {"id": "d0000002", "name": "Warm Evening", "key": 260.0, "graze": 900.0, "sides": 500.0, "amber": 1400.0, "exposure": 0.1},
    {"id": "d0000003", "name": "Cool Teal", "key": 300.0, "graze": 3400.0, "sides": 900.0, "amber": 260.0, "exposure": -0.1},
    {"id": "d0000004", "name": "Clean Bright", "key": 650.0, "graze": 1500.0, "sides": 1100.0, "amber": 500.0, "exposure": 0.4},
    {"id": "d0000005", "name": "Moody Noir", "key": 150.0, "graze": 600.0, "sides": 160.0, "amber": 300.0, "exposure": -0.5},
    {"id": "d0000006", "name": "Spotlight Desk", "key": 560.0, "graze": 400.0, "sides": 120.0, "amber": 900.0, "exposure": -0.2},
    {"id": "d0000007", "name": "Soft Even", "key": 380.0, "graze": 1800.0, "sides": 1300.0, "amber": 900.0, "exposure": 0.2},
]
BUILTIN_IDS = {row["id"] for row in BUILTIN_PRESETS}
RENDERS = os.path.join(ROOT, "renders", "ui")
HOST, PORT = "127.0.0.1", 8765
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".mp4"}
# The camera set built in scripts/build_scene.py and the moves in scripts/render_chunk.py.
CAMS = ["CamWide", "CamTwo", "CamCU_Jotha", "CamCU_Hez", "CamMCU_Jotha", "CamMCU_Hez", "CamOTS_Jotha", "CamOTS_Hez", "CamTable"]
MOVES = ("static", "push", "drift")
SHOT_STYLES = ("podcast", "cinematic", "interview", "wide")
MIN_SHOT_FRAMES = 6
TAGS = ("Jotha", "Hez")
MAX_CAST_BYTES = 400 * 1024 * 1024
MASTER_BLEND = os.path.join(ROOT, "scene", "caplanthe.blend")

BLENDER = next((p for p in (
    os.environ.get("BLENDER"),
    r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
    shutil.which("blender"),
) if p and os.path.isfile(p)), None)

_lock = threading.Lock()
_jobs = {}          # id -> dict
_render = None      # subprocess.Popen currently using the GPU


def _meta_path(job_id):
    return os.path.join(JOBS, job_id, "meta.json")


def _save(job):
    os.makedirs(os.path.join(JOBS, job["id"]), exist_ok=True)
    data = {k: v for k, v in job.items() if k != "log"}
    data["log_tail"] = job.get("log", [])[-20:]
    with open(_meta_path(job["id"]), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)


def _public(job):
    out = {k: job.get(k) for k in (
        "id", "jotha_name", "hez_name", "seconds", "fps", "frames", "shots",
        "phase", "progress", "error", "preview_ready", "export_ready", "still_ready",
        "still_seconds", "still_rev", "chunks_done", "chunks_total", "progress_pct", "log_tail", "created",
        "shots_edited", "shots_rev", "shot_style",
    )}
    stem = os.path.splitext(job.get("jotha_name") or "cut")[0]
    out["title"] = " ".join(str(job.get("title") or stem).split())[:60] or stem
    out["log_tail"] = job.get("log", [])[-20:]
    out["shots_edited"] = bool(job.get("shots_edited"))
    out["shots_rev"] = float(job.get("shots_rev") or 0)
    out["shot_style"] = job.get("shot_style") or ""
    out["preview_stale"] = _older_than_shots(job, "preview")
    out["export_stale"] = _older_than_shots(job, "export")
    out["cast"] = {tag: ({"name": entry.get("name") or "custom.fbx"} if entry else None) for tag, entry in _cast_map(job).items()}
    out["cast_rev"] = float(job.get("cast_rev") or 0)
    out["look"] = _cast_look(job)
    return out


def _older_than_shots(job, kind):
    """True when a rendered movie was made before the last hand edit of the shots or the last character change."""
    rev = max(float(job.get("shots_rev") or 0), float(job.get("cast_rev") or 0))
    path = os.path.join(RENDERS, f"{job['id']}-{kind}.mp4")
    return bool(rev) and os.path.isfile(path) and os.path.getmtime(path) < rev


def _load_existing():
    if not os.path.isdir(JOBS):
        return
    for name in os.listdir(JOBS):
        path = _meta_path(name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                job = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        job["log"] = job.pop("log_tail", [])
        if job.get("phase") in ("previewing", "exporting", "stilling", "casting"):
            job["phase"] = "analyzed"
            job["progress"] = "render was interrupted"
        job["preview_ready"] = os.path.isfile(os.path.join(RENDERS, f"{name}-preview.mp4"))
        job["export_ready"] = os.path.isfile(os.path.join(RENDERS, f"{name}-export.mp4"))
        job["still_ready"] = os.path.isfile(os.path.join(RENDERS, f"{name}-still.png"))
        _jobs[name] = job


def _ext(filename):
    ext = os.path.splitext(filename or "")[1].lower()
    return ext if ext in AUDIO_EXT else ".wav"


def _analyze(job):
    folder = os.path.join(JOBS, job["id"])
    proc = subprocess.run(
        [sys.executable, "-u", os.path.join("scripts", "analyze_audio.py"),
         "--jotha", job["jotha_path"], "--hez", job["hez_path"], "--out", folder, "--fps", "24", "--seed", "7"],
        cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "analyze_audio failed").strip()[-800:])
    with open(os.path.join(folder, "shots.json"), encoding="utf-8") as fh:
        edit = json.load(fh)
    job["seconds"] = edit["seconds"]
    job["fps"] = edit["fps"]
    job["frames"] = edit["frames"]
    job["shots"] = _public_shots(edit)
    job["shot_style"] = "podcast"
    job["phase"] = "analyzed"
    job["progress"] = f"{len(job['shots'])} shots, {job['seconds']:.1f}s"


def _public_shots(edit):
    return [{k: s.get(k) for k in ("cam", "move", "subject", "holder", "t0", "t1")} for s in edit["shots"]]


def _read_edl(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _plan_paths(job):
    folder = os.path.join(JOBS, job["id"])
    return {
        "perf": os.path.join(folder, "perf.npz"),
        "auto_perf": os.path.join(folder, "perf.auto.npz"),
        "auto_edl": os.path.join(folder, "shots.json"),
        "edit_edl": os.path.join(folder, "shots.edit.json"),
    }


def _edit_shots(job, items):
    """Replace the director's shots with a hand-made list.

    Each item gives a camera, a move, and the time it starts. A shot ends where the next one starts,
    so the list always covers the whole cut with no gaps. The director's plan is kept so the edit can be undone."""
    fps = int(job.get("fps") or 24)
    total = int(job.get("frames") or 0)
    if not isinstance(items, list) or not items:
        raise ValueError("send at least one shot")
    if len(items) > 400:
        raise ValueError("400 shots is the limit")
    paths = _plan_paths(job)
    base = _read_edl(paths["edit_edl"] if os.path.isfile(paths["edit_edl"]) else paths["auto_edl"])
    punches = {(s["cam"], int(s["start"]), int(s["end"])): list(s.get("punch") or []) for s in base["shots"]}
    rows = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("each shot needs a camera, a move, and a start time")
        cam, move = item.get("cam"), item.get("move") or "static"
        if cam not in CAMS:
            raise ValueError(f"{cam!r} is not one of the cameras")
        if move not in MOVES:
            raise ValueError(f"{move!r} is not a camera move")
        try:
            start = float(item.get("t0"))
        except (TypeError, ValueError):
            raise ValueError("each shot needs a start time")
        if not math.isfinite(start):
            raise ValueError("each shot needs a start time")
        rows.append((start, cam, move))
    rows.sort(key=lambda row: row[0])
    starts = [0] + [max(0, min(total, int(round(row[0] * fps)))) for row in rows[1:]]
    ends = starts[1:] + [total]
    shots = []
    for (_, cam, move), start, end in zip(rows, starts, ends):
        if end - start < MIN_SHOT_FRAMES:
            raise ValueError("a shot cannot be shorter than a quarter of a second")
        shots.append({
            "cam": cam, "move": move,
            "subject": cam.rsplit("_", 1)[1] if "_" in cam else "both",
            "holder": None, "start": start, "end": end,
            "punch": [p for p in punches.get((cam, start, end), []) if start <= p < end],
            "t0": round(start / fps, 2), "t1": round(end / fps, 2),
        })
    if not os.path.isfile(paths["auto_perf"]):
        shutil.copyfile(paths["perf"], paths["auto_perf"])
    pending = paths["edit_edl"] + ".tmp"
    with open(pending, "w", encoding="utf-8") as fh:
        json.dump({"fps": fps, "frames": total, "seconds": total / fps, "shots": shots}, fh, indent=1)
    proc = subprocess.run(
        [sys.executable, os.path.join("scripts", "apply_shots.py"), "--perf", paths["perf"], "--shots", pending],
        cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        os.remove(pending)
        raise RuntimeError((proc.stderr or proc.stdout or "could not write the camera plan").strip()[-400:])
    os.replace(pending, paths["edit_edl"])
    job["shots"] = _public_shots({"shots": shots})
    job["shots_edited"] = True
    job["shot_style"] = ""
    job["shots_rev"] = time.time()
    job["progress"] = f"{len(shots)} shots (edited)"
    _save(job)


def _same_cut(a, b):
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if (x.get("cam"), x.get("move"), int(x.get("start")), int(x.get("end"))) != (
            y.get("cam"), y.get("move"), int(y.get("start")), int(y.get("end"))
        ):
            return False
    return True


def _apply_style(job, style):
    """Recut the episode in one of the automatic styles. The original analysis stays, so Reset can return to it."""
    if style not in SHOT_STYLES:
        raise ValueError("that is not one of the cut styles")
    folder = os.path.join(JOBS, job["id"])
    pending = os.path.join(folder, "shots.style.json")
    proc = subprocess.run(
        [sys.executable, "-u", os.path.join("scripts", "analyze_audio.py"),
         "--jotha", job["jotha_path"], "--hez", job["hez_path"], "--out", folder,
         "--fps", str(int(job.get("fps") or 24)), "--seed", "7",
         "--style", style, "--shots-only", pending],
        cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        if os.path.isfile(pending):
            os.remove(pending)
        raise RuntimeError((proc.stderr or proc.stdout or "could not recut the episode").strip()[-400:])
    edit = _read_edl(pending)
    paths = _plan_paths(job)
    auto = _read_edl(paths["auto_edl"])
    if _same_cut(edit["shots"], auto["shots"]):
        os.remove(pending)
        if job.get("shots_edited"):
            _reset_shots(job)
        job["shot_style"] = style
        _save(job)
        return
    if not os.path.isfile(paths["auto_perf"]):
        shutil.copyfile(paths["perf"], paths["auto_perf"])
    applied = subprocess.run(
        [sys.executable, os.path.join("scripts", "apply_shots.py"), "--perf", paths["perf"], "--shots", pending],
        cwd=ROOT, capture_output=True, text=True)
    if applied.returncode != 0:
        os.remove(pending)
        raise RuntimeError((applied.stderr or applied.stdout or "could not write the camera plan").strip()[-400:])
    os.replace(pending, paths["edit_edl"])
    job["shots"] = _public_shots(edit)
    job["shots_edited"] = True
    job["shot_style"] = style
    job["shots_rev"] = time.time()
    job["progress"] = f"{len(edit['shots'])} shots ({style})"
    _save(job)


def _reset_shots(job):
    """Go back to the shots the director picked."""
    paths = _plan_paths(job)
    if os.path.isfile(paths["auto_perf"]):
        shutil.copyfile(paths["auto_perf"], paths["perf"])
        os.remove(paths["auto_perf"])
    if os.path.isfile(paths["edit_edl"]):
        os.remove(paths["edit_edl"])
    job["shots"] = _public_shots(_read_edl(paths["auto_edl"]))
    job["shots_edited"] = False
    job["shot_style"] = ""
    job["shots_rev"] = time.time()
    job["progress"] = f"{len(job['shots'])} shots, {job['seconds']:.1f}s"
    _save(job)


# ---- characters: each project can dress Jotha and Hez in its own FBX skin -------------------------------------------
# A project with a custom skin renders from its own scene (work/ui/<id>/cast/scene.blend), built by
# scripts/build_cast_scene.py. The actions stay the standard ones; scene/caplanthe.blend is never touched.

def _cast_map(job):
    cast = job.get("cast") or {}
    return {tag: (cast.get(tag) or None) for tag in TAGS}


def _has_custom(job):
    return any(_cast_map(job).values())


def _cast_dir(job):
    return os.path.join(JOBS, job["id"], "cast")


def _cast_blend(job):
    return os.path.join(_cast_dir(job), "scene.blend")


def _cast_look_path(job):
    return os.path.join(_cast_dir(job), "scene.look.json")


def _cast_look(job):
    """The look saved with this project's own scene (None for projects on the standard scene)."""
    if not _has_custom(job) or not os.path.isfile(_cast_look_path(job)):
        return None
    try:
        with open(_cast_look_path(job), encoding="utf-8") as fh:
            return _clamp_look(json.load(fh))
    except (OSError, ValueError, AttributeError):
        return None


def _write_cast_json(job):
    """cast.json tells scripts/build_cast_scene.py which FBX each host wears; its timestamp marks a change."""
    folder = _cast_dir(job)
    cast = _cast_map(job)
    if not any(cast.values()):
        shutil.rmtree(folder, ignore_errors=True)
        return
    os.makedirs(folder, exist_ok=True)
    paths = {tag: (os.path.join(folder, "seated", tag, "model.fbx") if cast[tag] else None) for tag in TAGS}
    with open(os.path.join(folder, "cast.json"), "w", encoding="utf-8") as fh:
        json.dump(paths, fh, indent=1)


def _run_blender(job, args, label, pct):
    """Run one Blender step, stream its log into the job, and stop on a failure."""
    job["progress"] = label
    job["progress_pct"] = max(int(job.get("progress_pct") or 0), pct)
    _save(job)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(_blender_args(["--python-exit-code", "1"] + args), cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    if _read_log(proc, job) != 0:
        tail = [ln for ln in (job.get("log") or []) if ln.strip()][-4:]
        raise RuntimeError(f"{label} failed. " + " | ".join(tail))


def _ensure_cast(job, look=None):
    """Return the blend this project renders from. Build the character scene when it is missing or out of date."""
    if not _has_custom(job):
        return MASTER_BLEND
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import scene_stale
    folder, blend = _cast_dir(job), _cast_blend(job)
    cast_json = os.path.join(folder, "cast.json")
    for tag, entry in _cast_map(job).items():
        if entry and not os.path.isfile(os.path.join(folder, "seated", tag, "model.fbx")):
            raise RuntimeError(f"the {tag} model file is missing; choose it again")
    if not os.path.isfile(cast_json):
        _write_cast_json(job)
    watched = scene_stale.inputs() + [cast_json] + [
        os.path.join(ROOT, "scripts", name) for name in ("build_cast_scene.py", "apply_ref_look.py", "apply_look_knobs.py")]
    rebuilt = not os.path.isfile(blend) or any(
        os.path.isfile(f) and os.path.getmtime(f) > os.path.getmtime(blend) + 1 for f in watched)
    if rebuilt:
        started = time.time() - 1
        job["log"] = (job.get("log") or []) + ["building the character scene"]
        _run_blender(job, ["--python", os.path.join("scripts", "build_cast_scene.py"), "--",
                           "--cast", cast_json, "--out", blend], "building the characters", 20)
        if not os.path.isfile(blend) or os.path.getmtime(blend) < started:
            raise RuntimeError("building the characters failed: no scene was written")
        _run_blender(job, [blend, "--python", os.path.join("scripts", "apply_ref_look.py")], "applying the studio look", 30)
    if rebuilt or look is not None:
        look = look or _cast_look(job) or _load_look()
        _run_blender(job, [blend, "--python", os.path.join("scripts", "apply_look_knobs.py"), "--",
                           "--key", str(look["key"]), "--graze", str(look["graze"]), "--sides", str(look["sides"]),
                           "--amber", str(look["amber"]), "--exposure", str(look["exposure"])], "setting the lights", 36)
        with open(_cast_look_path(job), "w", encoding="utf-8") as fh:
            json.dump(look, fh)
    if os.path.isfile(blend + "1"):
        os.remove(blend + "1")          # Blender's save backup doubles the disk use
    return blend


def _fail_cast(job, message):
    global _render
    job["phase"] = "analyzed"
    job["error"] = message
    job["progress"] = "character change failed"
    _save(job)
    with _lock:
        _render = None


def _inspect_model(fbx, report):
    """Open the FBX in Blender and check that it is one rigged character with the bones the sit pose needs."""
    try:
        subprocess.run(_blender_args(["--python", os.path.join("scripts", "inspect_fbx.py"), "--", fbx, report]),
                       cwd=ROOT, capture_output=True, timeout=240)
    except subprocess.TimeoutExpired:
        raise ValueError("that model took too long to open")
    try:
        with open(report, encoding="utf-8") as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        raise ValueError("Blender could not open that FBX")
    if not info.get("ok"):
        reason = re.sub(r"'[^']*model\.fbx'", "the file", " ".join(str(info.get("error") or "unknown error").split()))
        raise ValueError(f"that FBX could not be read ({reason})")
    if info.get("armatures") != 1:
        raise ValueError(f"the FBX needs exactly one rig; it has {info.get('armatures')}")
    if info.get("meshes") != 1:
        raise ValueError(f"the FBX needs exactly one body mesh; it has {info.get('meshes')}")
    if info.get("missing_bones"):
        raise ValueError("the rig has no " + ", ".join(info["missing_bones"][:6]) + " (the Mixamo bone names are needed)")
    height = float(info.get("height") or 0)
    if not 1.2 <= height <= 2.4:
        raise ValueError(f"the character is {height:.2f} m tall; export it at human scale (about 1.7 m)")


def _cast_install(job, tag, incoming, display):
    """Check the uploaded skin, put it in place, build the scene and render a new still."""
    folder = _cast_dir(job)
    final = os.path.join(folder, "seated", tag)
    backup = final + ".prev"
    previous = _cast_map(job)[tag]
    swapped = False
    try:
        job["progress"] = "checking the model"
        job["progress_pct"] = 8
        _save(job)
        _inspect_model(os.path.join(incoming, "files", "model.fbx"), os.path.join(incoming, "report.json"))
        os.makedirs(os.path.dirname(final), exist_ok=True)
        shutil.rmtree(backup, ignore_errors=True)
        if os.path.isdir(final):
            os.replace(final, backup)
        os.replace(os.path.join(incoming, "files"), final)
        swapped = True
        cast = _cast_map(job)
        cast[tag] = {"name": display}
        job["cast"] = cast
        job["cast_rev"] = time.time()
        _write_cast_json(job)
        _save(job)
        _ensure_cast(job)
    except Exception as ex:
        if swapped:
            shutil.rmtree(final, ignore_errors=True)
            if os.path.isdir(backup):
                os.replace(backup, final)
            cast = _cast_map(job)
            cast[tag] = previous
            job["cast"] = cast
            _write_cast_json(job)
        shutil.rmtree(os.path.join(folder, "_incoming"), ignore_errors=True)
        return _fail_cast(job, str(ex))
    shutil.rmtree(backup, ignore_errors=True)
    shutil.rmtree(os.path.join(folder, "_incoming"), ignore_errors=True)
    _render_still(job, float(job.get("still_seconds") or 0), 16)


def _cast_reset(job):
    """Build whatever scene the project now needs (the standard one when no custom skin is left) and render a still."""
    try:
        if _has_custom(job):
            _ensure_cast(job)
    except Exception as ex:
        return _fail_cast(job, str(ex))
    _render_still(job, float(job.get("still_seconds") or 0), 16)


def _render_job(job, kind, res, samples, max_seconds, cycles, chunk):
    global _render
    os.makedirs(RENDERS, exist_ok=True)
    out = os.path.join(RENDERS, f"{job['id']}-{kind}.mp4")
    if os.path.isfile(out):
        os.remove(out)
    # run_episode.py reuses any chunk it finds, so a changed look or shot list needs a clean start.
    stale_chunks = os.path.join(ROOT, "work", f"{job['id']}-{kind}", "chunks")
    if os.path.isdir(stale_chunks):
        shutil.rmtree(stale_chunks, ignore_errors=True)
    seconds = float(job.get("seconds") or 0)
    span = seconds if not max_seconds else min(seconds, max_seconds)
    job["chunks_total"] = max(1, math.ceil(span * int(job.get("fps") or 24) / chunk))
    job["chunks_done"] = 0
    job["phase"] = "previewing" if kind == "preview" else "exporting"
    job["progress"] = "starting Blender"
    job["progress_pct"] = 8
    job["error"] = ""
    job["log"] = []
    _save(job)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    if cycles:
        env["CAPLANTHE_ENGINE"] = "cycles"
    else:
        env.pop("CAPLANTHE_ENGINE", None)
    scene_args = []
    if _has_custom(job):
        try:
            scene_args = ["--scene", _ensure_cast(job)]
        except Exception as ex:
            job["phase"] = "analyzed"
            job["error"] = str(ex)
            job["progress"] = f"{kind} failed"
            _save(job)
            with _lock:
                _render = None
            return
        job["progress"] = "starting Blender"
        job["progress_pct"] = 8
    perf = _plan_paths(job)["perf"]
    if not os.path.isfile(perf):
        job["phase"] = "analyzed"
        job["error"] = "this project has no camera cut yet"
        job["progress"] = f"{kind} failed"
        _save(job)
        with _lock:
            _render = None
        return
    cmd = [sys.executable, "-u", os.path.join("scripts", "run_episode.py"),
           job["jotha_path"], job["hez_path"], out,
           "--blender", BLENDER, "--res", res, "--samples", str(samples),
           "--jobs", "1", "--chunk", str(chunk), "--max-seconds", str(max_seconds or 0),
           "--perf", perf] + scene_args
    try:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    except OSError as ex:
        job["phase"] = "analyzed"
        job["error"] = str(ex)
        _save(job)
        with _lock:
            _render = None
        return
    with _lock:
        _render = proc
    try:
        for raw in proc.stdout:
            line = raw.rstrip()
            if not line:
                continue
            job["log"] = (job.get("log") or [])[-40:] + [line]
            if line.startswith("rebuilding"):
                job["progress"] = "rebuilding the scene"
                job["progress_pct"] = 16
            elif line.startswith("render frames"):
                job["progress"] = line
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 22)
            elif line.startswith("done "):
                job["chunks_done"] = int(job.get("chunks_done") or 0) + 1
                total = max(1, int(job.get("chunks_total") or 1))
                job["progress"] = f"chunk {job['chunks_done']} / {total}"
                job["progress_pct"] = 22 + int(70 * job["chunks_done"] / total)
            elif line.startswith("DONE "):
                job["progress"] = "encoding finished"
                job["progress_pct"] = 96
            elif line.startswith("frames="):
                job["progress"] = line.split(" speaking")[0]
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 12)
        code = proc.wait()
    finally:
        with _lock:
            _render = None
    if code == 0 and os.path.isfile(out):
        job["phase"] = "analyzed"
        job["progress"] = f"{kind} ready"
        job["progress_pct"] = 100
        job["preview_ready" if kind == "preview" else "export_ready"] = True
    else:
        job["phase"] = "analyzed"
        tail = "\n".join((job.get("log") or [])[-6:])
        job["error"] = tail or f"{kind} failed ({code})"
        job["progress"] = f"{kind} failed"
    _save(job)


def _blender_args(extra):
    return [BLENDER, "-b", "--factory-startup"] + extra


def _load_look():
    try:
        with open(LOOK_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        data = {}
    look = dict(DEFAULT_LOOK)
    look.update({k: data.get(k, look[k]) for k in look})
    return look


def _clamp_look(body):
    def num(key, lo, hi):
        try:
            value = float(body.get(key, DEFAULT_LOOK[key]))
        except (TypeError, ValueError):
            value = DEFAULT_LOOK[key]
        return max(lo, min(hi, value))
    return {
        "key": num("key", 0, 800),
        "graze": num("graze", 0, 4000),
        "sides": num("sides", 0, 1600),
        "amber": num("amber", 0, 1600),
        "exposure": num("exposure", -1.5, 1.5),
    }


def _save_look(look):
    os.makedirs(JOBS, exist_ok=True)
    with open(LOOK_PATH, "w", encoding="utf-8") as fh:
        json.dump(look, fh)


def _load_presets():
    try:
        with open(PRESETS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    rows = []
    for row in data:
        if not isinstance(row, dict):
            continue
        name = " ".join(str(row.get("name") or "").split())[:40]
        preset_id = str(row.get("id") or "")
        if not name or not preset_id or not all(c in "0123456789abcdef" for c in preset_id):
            continue
        look = _clamp_look(row)
        rows.append({"id": preset_id, "name": name, **look})
    return rows


def _write_presets(rows):
    os.makedirs(JOBS, exist_ok=True)
    with open(PRESETS_PATH, "w", encoding="utf-8") as fh:
        json.dump([row for row in rows if row["id"] not in BUILTIN_IDS], fh, indent=2)


def _with_builtin(rows):
    """What the desk lists: the built-in looks first, then the saved ones."""
    return [{**row, "builtin": True} for row in BUILTIN_PRESETS] + [row for row in rows if row["id"] not in BUILTIN_IDS]


def _upsert_preset(body):
    name = " ".join(str(body.get("name") or "").split())[:40]
    if not name:
        raise ValueError("name the preset")
    if any(row["name"].casefold() == name.casefold() for row in BUILTIN_PRESETS):
        raise ValueError("that name belongs to a built-in look. Pick another name.")
    look = _clamp_look(body)
    with _lock:
        rows = _load_presets()
        for row in rows:
            if row["name"].casefold() == name.casefold():
                row.update(look)
                row["name"] = name
                _write_presets(rows)
                return _with_builtin(rows)
        if len(rows) >= 24:
            raise ValueError("24 presets is the limit. Remove one first.")
        rows.append({"id": uuid.uuid4().hex[:8], "name": name, **look})
        _write_presets(rows)
        return _with_builtin(rows)


def _rename_job(job, body):
    title = " ".join(str(body.get("title") or "").split())[:60]
    if not title:
        raise ValueError("name the cut")
    job["title"] = title
    _save(job)
    return _public(job)


def _delete_job(job_id):
    job = _jobs.get(job_id)
    if not job:
        return None
    if job.get("phase") in ("previewing", "exporting", "stilling", "analyzing", "casting"):
        raise RuntimeError("wait until the current step finishes")
    folder = os.path.join(JOBS, job_id)
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    for kind, ext in (("preview", "mp4"), ("export", "mp4"), ("still", "png")):
        path = os.path.join(RENDERS, f"{job_id}-{kind}.{ext}")
        if os.path.isfile(path):
            os.remove(path)
    for kind in ("preview", "export"):
        leftovers = os.path.join(ROOT, "work", f"{job_id}-{kind}")
        if os.path.isdir(leftovers):
            shutil.rmtree(leftovers, ignore_errors=True)
    _jobs.pop(job_id, None)
    return True


def _delete_preset(preset_id):
    if preset_id in BUILTIN_IDS:
        raise ValueError("built-in looks cannot be removed")
    with _lock:
        rows = [row for row in _load_presets() if row["id"] != preset_id]
        _write_presets(rows)
        return _with_builtin(rows)


def _apply_look(job, look):
    """Write light energies onto the saved scene. Geometry and cameras stay put."""
    if _has_custom(job):
        job["log"] = (job.get("log") or []) + ["updating lights on this project's character scene"]
        _ensure_cast(job, look)         # the project's own scene keeps its own look (cast/scene.look.json)
        return
    job["progress"] = "updating the studio lights"
    job["progress_pct"] = 14
    job["log"] = (job.get("log") or []) + ["updating lights on scene/caplanthe.blend"]
    _save(job)
    _save_look(look)
    blend = os.path.join(ROOT, "scene", "caplanthe.blend")
    if not os.path.isfile(blend):
        raise RuntimeError("scene/caplanthe.blend is missing")
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [BLENDER, "-b", blend, "--python", os.path.join("scripts", "apply_look_knobs.py"), "--",
         "--key", str(look["key"]), "--graze", str(look["graze"]), "--sides", str(look["sides"]),
         "--amber", str(look["amber"]), "--exposure", str(look["exposure"])],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    if _read_log(proc, job) != 0:
        raise RuntimeError("could not update the lights")


def _look_then_still(job, look, seconds, samples):
    global _render
    try:
        _apply_look(job, look)
    except Exception as ex:
        job["phase"] = "analyzed"
        job["error"] = str(ex)
        job["progress"] = "look failed"
        with _lock:
            _render = None
        _save(job)
        return
    _render_still(job, seconds, samples)


_SAMPLE = re.compile(r"(\d+)\s*/\s*(\d+)\s*samples", re.I)
_SAMPLE_WORD = re.compile(r"\bSample\s+(\d+)\s*/\s*(\d+)\b", re.I)
_OPERATION = re.compile(r"Operation\s+(\d+)\s*-\s*(\d+)")


def _absorb_line(job, line):
    """Turn one Blender log line into a label and a 0–100 bar."""
    job["log"] = (job.get("log") or [])[-40:] + [line]
    sample = _SAMPLE.search(line) or _SAMPLE_WORD.search(line)
    if sample:
        done, total = int(sample.group(1)), max(1, int(sample.group(2)))
        job["chunks_done"] = done
        job["chunks_total"] = total
        job["progress"] = f"sample {done} / {total}"
        job["progress_pct"] = 42 + int(50 * done / total)
        return
    operation = _OPERATION.search(line)
    if operation:
        done, total = int(operation.group(1)), max(1, int(operation.group(2)))
        frac = min(1.0, done / total)
        job["chunks_done"] = min(done, total)
        job["chunks_total"] = total
        job["progress"] = f"compositing {min(done, total)} / {total}"
        job["progress_pct"] = 68 + int(28 * frac)
        return
    if "LOOK saved" in line:
        job["progress"] = "lights updated"
        job["progress_pct"] = max(int(job.get("progress_pct") or 0), 32)
    elif "Saved:" in line and ".png" in line.lower():
        job["progress"] = "still written"
        job["progress_pct"] = 97
    elif "Fra:" in line:
        job["progress"] = "rendering the still"
        job["progress_pct"] = max(int(job.get("progress_pct") or 0), 46)


def _read_log(proc, job):
    """Stream one Blender process. Leaves the GPU lock held."""
    global _render
    with _lock:
        _render = proc
    for raw in proc.stdout:
        line = raw.rstrip()
        if not line:
            continue
        _absorb_line(job, line)
    return proc.wait()


def _render_still(job, seconds, samples):
    global _render
    os.makedirs(RENDERS, exist_ok=True)
    out = os.path.join(RENDERS, f"{job['id']}-still.png")
    fps = int(job.get("fps") or 24)
    last = max(0, int(job.get("frames") or 1) - 1)
    frame = int(round(max(0.0, float(seconds)) * fps))
    frame = max(0, min(last, frame))
    job["phase"] = "stilling"
    job["progress"] = "starting Blender"
    carried = int(job.get("progress_pct") or 0)
    job["progress_pct"] = 36 if carried >= 20 else 12
    job["still_seconds"] = frame / fps
    job["error"] = ""
    job["log"] = []
    _save(job)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import scene_stale
        custom = _has_custom(job)
        blend = _ensure_cast(job) if custom else MASTER_BLEND
        why = None if custom else scene_stale.stale_reason()
        if why:
            job["progress"] = "rebuilding the scene"
            job["progress_pct"] = max(int(job.get("progress_pct") or 0), 20)
            job["log"] = [f"rebuilding scene/caplanthe.blend: {why}"]
            _save(job)
            proc = subprocess.Popen(
                _blender_args(["--python", os.path.join("scripts", "build_scene.py")]),
                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            if _read_log(proc, job) != 0:
                raise RuntimeError("scene rebuild failed")
        perf = os.path.join(JOBS, job["id"], "perf.npz")
        job["progress"] = f"rendering frame {frame} ({frame / fps:.2f}s)"
        job["progress_pct"] = max(int(job.get("progress_pct") or 0), 40)
        _save(job)
        proc = subprocess.Popen(
            _blender_args([blend, "--python", os.path.join("scripts", "render_chunk.py"), "--",
                           "--perf", perf, "--start", str(frame), "--end", str(frame + 1),
                           "--frame", str(frame), "--still", out, "--samples", str(samples), "--res", "1280x720"]),
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        code = _read_log(proc, job)
        if code != 0 or not os.path.isfile(out):
            raise RuntimeError("still render failed")
        job["phase"] = "analyzed"
        job["still_ready"] = True
        job["still_rev"] = time.time()
        job["progress"] = f"still ready, {frame / fps:.2f}s"
        job["progress_pct"] = 100
    except Exception as ex:
        job["phase"] = "analyzed"
        tail = "\n".join((job.get("log") or [])[-6:])
        job["error"] = tail or str(ex)
        job["progress"] = "still failed"
    finally:
        with _lock:
            _render = None
    _save(job)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s  %s\n" % (self.address_string(), fmt % args))

    def _json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _discard_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > 0:
            self.rfile.read(n)

    def _read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def _job(self, job_id):
        if not job_id or not all(c in "0123456789abcdef" for c in job_id):
            return None
        return _jobs.get(job_id)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            return self._json(200, {"blender": BLENDER, "ffmpeg": bool(shutil.which("ffmpeg")), "busy": _render is not None})
        if path == "/api/look":
            return self._json(200, _load_look())
        if path == "/api/presets":
            return self._json(200, _with_builtin(_load_presets()))
        if path == "/api/jobs":
            rows = sorted(_jobs.values(), key=lambda j: j.get("created") or 0, reverse=True)
            return self._json(200, [_public(j) for j in rows[:60]])
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "jobs":
            job = self._job(parts[2])
            if not job:
                return self._json(404, {"error": "no such job"})
            return self._json(200, _public(job))
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "audio":
            job = self._job(parts[2])
            if not job or parts[4] not in ("jotha", "hez"):
                return self._json(404, {"error": "no such audio"})
            return self._file(job[f"{parts[4]}_path"], _audio_type(job[f"{parts[4]}_path"]))
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "file":
            job = self._job(parts[2])
            if not job or parts[4] not in ("preview", "export", "still"):
                return self._json(404, {"error": "no such file"})
            ext = "png" if parts[4] == "still" else "mp4"
            target = os.path.join(RENDERS, f"{job['id']}-{parts[4]}.{ext}")
            if not os.path.isfile(target):
                return self._json(404, {"error": "not rendered yet"})
            return self._file(target, "image/png" if ext == "png" else "video/mp4")
        if os.path.isdir(DIST):
            return self._dist(path)
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        self._json(404, {"error": "not found"})

    def do_POST(self):
        global _render
        path = self.path.split("?", 1)[0]
        if path == "/api/presets":
            try:
                body = self._read_json() if (self.headers.get("Content-Type") or "").startswith("application/json") else {}
                return self._json(200, _upsert_preset(body))
            except ValueError as ex:
                return self._json(400, {"error": str(ex)})
            except json.JSONDecodeError:
                return self._json(400, {"error": "the preset was not valid JSON"})
        if path == "/api/jobs":
            return self._create()
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "jobs":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            try:
                body = self._read_json() if (self.headers.get("Content-Type") or "").startswith("application/json") else {}
                return self._json(200, _rename_job(job, body))
            except ValueError as ex:
                return self._json(400, {"error": str(ex)})
            except json.JSONDecodeError:
                return self._json(400, {"error": "the name was not valid JSON"})
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "shots":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self._discard_body()
                return self._json(400, {"error": "send the shots as JSON"})
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                return self._json(400, {"error": "the shot list was not valid JSON"})
            with _lock:
                if job.get("phase") != "analyzed" or _render is not None:
                    return self._json(409, {"error": "wait until the current step finishes"})
                try:
                    _edit_shots(job, body.get("shots") if isinstance(body, dict) else None)
                except ValueError as ex:
                    return self._json(400, {"error": str(ex)})
                except (RuntimeError, OSError) as ex:
                    return self._json(500, {"error": str(ex)})
            return self._json(200, _public(job))
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "style":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self._discard_body()
                return self._json(400, {"error": "send the style as JSON"})
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                return self._json(400, {"error": "the style was not valid JSON"})
            with _lock:
                if job.get("phase") != "analyzed" or _render is not None:
                    return self._json(409, {"error": "wait until the current step finishes"})
                try:
                    _apply_style(job, (body.get("style") if isinstance(body, dict) else "") or "")
                except ValueError as ex:
                    return self._json(400, {"error": str(ex)})
                except (RuntimeError, OSError) as ex:
                    return self._json(500, {"error": str(ex)})
            return self._json(200, _public(job))
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "cast":
            job = self._job(parts[2])
            if not job or parts[4] not in TAGS:
                self.close_connection = True
                return self._json(404, {"error": "no such character"})
            return self._cast_upload(job, parts[4])
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] in ("preview", "export", "still", "look"):
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            if job.get("phase") != "analyzed":
                self._discard_body()
                return self._json(409, {"error": "wait until the current step finishes"})
            if not BLENDER:
                self._discard_body()
                return self._json(500, {"error": "Blender 4.2 was not found. Set the BLENDER environment variable."})
            with _lock:
                if _render is not None:
                    self._discard_body()
                    return self._json(409, {"error": "a render is already running"})
                _render = True          # placeholder until the render thread takes the GPU
            body = {}
            if (self.headers.get("Content-Type") or "").startswith("application/json"):
                try:
                    body = self._read_json()
                except json.JSONDecodeError:
                    body = {}
            try:
                kind = parts[3]
                if kind in ("still", "look"):
                    samples = min(64, max(4, int(body.get("samples") or 16)))
                    seconds = float(body.get("seconds") or 0)
                    look = _clamp_look(body) if kind == "look" else None
                elif kind == "preview":
                    res, samples, chunk = "640x360", 4, 48
                    max_seconds = float(body.get("seconds") or 8)
                    cycles = False
                else:
                    res = body.get("res") if body.get("res") in ("1280x720", "1920x1080", "960x540") else "1280x720"
                    samples = int(body.get("samples") or 8)
                    samples = min(64, max(4, samples))
                    chunk = 120
                    max_seconds = float(body.get("seconds") or 0)
                    cycles = bool(body.get("cycles"))
            except (TypeError, ValueError) as ex:
                with _lock:
                    _render = None
                return self._json(400, {"error": str(ex)})
            job["phase"] = "exporting" if kind == "export" else "previewing" if kind == "preview" else "stilling"
            job["progress"] = "queued"
            job["progress_pct"] = 4
            job["chunks_done"] = 0
            job["chunks_total"] = 0
            job["error"] = ""
            _save(job)
            if kind == "look":
                threading.Thread(target=_look_then_still, args=(job, look, seconds, samples), daemon=True).start()
            elif kind == "still":
                threading.Thread(target=_render_still, args=(job, seconds, samples), daemon=True).start()
            else:
                threading.Thread(target=_render_job, args=(job, kind, res, samples, max_seconds, cycles, chunk), daemon=True).start()
            return self._json(202, _public(job))
        self._json(404, {"error": "not found"})

    def do_DELETE(self):
        global _render
        path = self.path.split("?", 1)[0]
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "jobs":
            job_id = parts[2]
            if not self._job(job_id):
                return self._json(404, {"error": "no such job"})
            try:
                _delete_job(job_id)
            except RuntimeError as ex:
                return self._json(409, {"error": str(ex)})
            return self._json(200, {"ok": True})
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "shots":
            job = self._job(parts[2])
            if not job:
                return self._json(404, {"error": "no such job"})
            with _lock:
                if job.get("phase") != "analyzed" or _render is not None:
                    return self._json(409, {"error": "wait until the current step finishes"})
                try:
                    _reset_shots(job)
                except (OSError, ValueError, KeyError) as ex:
                    return self._json(500, {"error": str(ex)})
            return self._json(200, _public(job))
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "cast":
            job = self._job(parts[2])
            if not job or parts[4] not in TAGS:
                return self._json(404, {"error": "no such character"})
            if not BLENDER:
                return self._json(500, {"error": "Blender 4.2 was not found. Set the BLENDER environment variable."})
            tag = parts[4]
            with _lock:
                if job.get("phase") != "analyzed" or _render is not None:
                    return self._json(409, {"error": "wait until the current step finishes"})
                if not _cast_map(job)[tag]:
                    return self._json(200, _public(job))
                cast = _cast_map(job)
                cast[tag] = None
                job["cast"] = cast
                job["cast_rev"] = time.time()
                shutil.rmtree(os.path.join(_cast_dir(job), "seated", tag), ignore_errors=True)
                _write_cast_json(job)
                _render = True
                job["phase"] = "casting"
                job["progress"] = "back to the standard character"
                job["progress_pct"] = 6
                job["error"] = ""
                job["log"] = []
                _save(job)
            threading.Thread(target=_cast_reset, args=(job,), daemon=True).start()
            return self._json(202, _public(job))
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "presets":
            preset_id = parts[2]
            if not preset_id or not all(c in "0123456789abcdef" for c in preset_id):
                return self._json(404, {"error": "no such preset"})
            try:
                return self._json(200, _delete_preset(preset_id))
            except ValueError as ex:
                return self._json(400, {"error": str(ex)})
        self._json(404, {"error": "not found"})

    def _cast_upload(self, job, tag):
        """POST /api/jobs/<id>/cast/<Tag>: one .fbx (the skin) plus optional .png textures, as multipart field 'files'."""
        ctype = self.headers.get("Content-Type") or ""
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if not ctype.startswith("multipart/form-data"):
            self.close_connection = True
            return self._json(400, {"error": "send the model as a file upload"})
        if size > MAX_CAST_BYTES:
            self.close_connection = True
            return self._json(413, {"error": "that upload is larger than 400 MB"})
        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={
            "REQUEST_METHOD": "POST", "CONTENT_TYPE": ctype, "CONTENT_LENGTH": str(size)})
        items = [f for f in (form.list or []) if f.name == "files" and getattr(f, "filename", None) and getattr(f, "file", None)]
        fbx = [f for f in items if f.filename.lower().endswith(".fbx")]
        pngs = [f for f in items if f.filename.lower().endswith(".png")]
        if len(fbx) != 1:
            return self._json(400, {"error": "choose one .fbx file (PNG textures are optional)"})
        if len(items) != len(fbx) + len(pngs):
            return self._json(400, {"error": "only .fbx and .png files are accepted"})
        if not BLENDER:
            return self._json(500, {"error": "Blender 4.2 was not found. Set the BLENDER environment variable."})
        global _render
        with _lock:
            if job.get("phase") != "analyzed" or _render is not None:
                return self._json(409, {"error": "wait until the current step finishes"})
            _render = True          # placeholder until the cast thread takes the GPU
            job["phase"] = "casting"
            job["progress"] = "receiving the model"
            job["progress_pct"] = 4
            job["error"] = ""
            job["log"] = []
        try:
            incoming = os.path.join(_cast_dir(job), "_incoming")
            shutil.rmtree(incoming, ignore_errors=True)
            files = os.path.join(incoming, "files")
            os.makedirs(files)
            with open(os.path.join(files, "model.fbx"), "wb") as fh:
                shutil.copyfileobj(fbx[0].file, fh)
            for i, item in enumerate(pngs):
                stem = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(item.filename))
                with open(os.path.join(files, stem if stem.lower().endswith(".png") else f"texture{i}.png"), "wb") as fh:
                    shutil.copyfileobj(item.file, fh)
        except OSError as ex:
            _fail_cast(job, f"could not store the upload: {ex}")
            return self._json(500, {"error": str(ex)})
        display = os.path.basename(fbx[0].filename)[:80]
        _save(job)
        threading.Thread(target=_cast_install, args=(job, tag, incoming, display), daemon=True).start()
        return self._json(202, _public(job))

    def _create(self):
        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": self.headers.get("Content-Length", "0"),
        })
        jotha, hez = form["jotha"] if "jotha" in form else None, form["hez"] if "hez" in form else None
        if jotha is None or hez is None or not getattr(jotha, "file", None) or not getattr(hez, "file", None):
            return self._json(400, {"error": "upload both Jotha's and Hez's audio"})
        title = " ".join(str(form.getvalue("title") or "").split())[:60]
        job_id = uuid.uuid4().hex[:12]
        folder = os.path.join(JOBS, job_id)
        os.makedirs(folder, exist_ok=True)
        j_path = os.path.join(folder, "jotha" + _ext(jotha.filename))
        h_path = os.path.join(folder, "hez" + _ext(hez.filename))
        with open(j_path, "wb") as fh:
            shutil.copyfileobj(jotha.file, fh)
        with open(h_path, "wb") as fh:
            shutil.copyfileobj(hez.file, fh)
        job = {
            "id": job_id, "created": time.time(),
            "jotha_name": os.path.basename(jotha.filename or "jotha"),
            "hez_name": os.path.basename(hez.filename or "hez"),
            "title": title or os.path.splitext(os.path.basename(jotha.filename or "cut"))[0],
            "jotha_path": j_path, "hez_path": h_path,
            "phase": "analyzing", "progress": "reading the tracks", "error": "",
            "shots": [], "seconds": 0, "fps": 24, "frames": 0,
            "preview_ready": False, "export_ready": False, "still_ready": False,
            "still_seconds": 0, "still_rev": 0,
            "chunks_done": 0, "chunks_total": 0, "log": [],
            "cast": {}, "cast_rev": 0,
        }
        _jobs[job_id] = job
        try:
            _analyze(job)
        except Exception as ex:
            job["phase"] = "error"
            job["error"] = str(ex)
            job["progress"] = "analysis failed"
        _save(job)
        return self._json(200 if job["phase"] == "analyzed" else 500, _public(job))

    def _dist(self, path):
        rel = path.lstrip("/") or "index.html"
        if ".." in rel.split("/"):
            return self._json(404, {"error": "not found"})
        full = os.path.normpath(os.path.join(DIST, rel.replace("/", os.sep)))
        root = os.path.normpath(DIST)
        if not full.startswith(root) or not os.path.isfile(full):
            full = os.path.join(root, "index.html")
        ext = os.path.splitext(full)[1]
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json",
            ".woff2": "font/woff2",
        }.get(ext, "application/octet-stream")
        return self._file(full, ctype)

    def _static(self, name):
        name = name.replace("\\", "/").lstrip("/")
        if ".." in name.split("/"):
            return self._json(404, {"error": "not found"})
        path = os.path.join(STATIC, "index.html" if name == "index.html" else name)
        if not os.path.isfile(path):
            return self._json(404, {"error": "not found"})
        ctype = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8"}.get(os.path.splitext(path)[1], "application/octet-stream")
        return self._file(path, ctype)

    def _file(self, path, ctype):
        size = os.path.getsize(path)
        start, end = 0, size - 1
        status = 200
        range_h = self.headers.get("Range")
        if range_h and range_h.startswith("bytes="):
            spec = range_h.split("=", 1)[1].split(",")[0].strip()
            a, _, b = spec.partition("-")
            if a == "":
                length = int(b or 0)
                start = max(0, size - length)
            else:
                start = int(a)
                end = int(b) if b else size - 1
            end = min(end, size - 1)
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    return
                remaining -= len(chunk)


def _audio_type(path):
    return {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".flac": "audio/flac",
            ".ogg": "audio/ogg", ".aac": "audio/aac"}.get(os.path.splitext(path)[1].lower(), "audio/wav")


def main():
    os.chdir(ROOT)
    os.makedirs(JOBS, exist_ok=True)
    _load_existing()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Podcast3D  http://{HOST}:{PORT}")
    print(f"blender: {BLENDER or 'NOT FOUND'}")
    print(f"ffmpeg:  {shutil.which('ffmpeg') or 'NOT FOUND'}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
