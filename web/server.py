#!/usr/bin/env python3
"""Local Podcast3D desk: upload both host tracks, inspect the cut, render a still, a small preview, or an export.

    python web/server.py
    open http://127.0.0.1:8765

Uses the existing pipeline (analyze_audio.py, run_episode.py). One render at a time.
"""
import cgi
import hashlib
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
DEFAULT_LOOK = {"key": 420.0, "graze": 2400.0, "sides": 700.0, "amber": 700.0, "exposure": 0.0, "cove": 0.0, "props": 1, "cel": 0,
                "mood": 0, "mood_sun": "#ffad50", "mood_key": "#ed50f3", "mood_ink": 0.026, "mood_gobo": 1}
# Performance knobs (0..1) forwarded to render_chunk.py / run_episode.py.
DEFAULT_PERFORMANCE = {"jaw": 0.55, "gesture": 1.0, "look_partner": 0.5, "blink": 1.0}
# Per-project backdrop: built-in cove moods + optional custom FBX with transform.
DEFAULT_BACKGROUND = {
    "preset": "studio", "hide_studio": False, "uniform_scale": True,
    "scale": 1.0, "sx": 1.0, "sy": 1.0, "sz": 1.0, "x": 0.0, "y": 0.0, "z": 0.0,
    "fbx_name": "",
}
BUILTIN_BACKGROUNDS = [
    {"id": "studio", "name": "Studio Dark", "kind": "dark"},
    {"id": "dark_void", "name": "Dark Void", "kind": "dark"},
    {"id": "charcoal", "name": "Charcoal", "kind": "dark"},
    {"id": "cool_night", "name": "Cool Night", "kind": "dark"},
    {"id": "teal_stage", "name": "Teal Stage", "kind": "dark"},
    {"id": "soft_light", "name": "Soft Light", "kind": "light"},
    {"id": "warm_day", "name": "Warm Day", "kind": "light"},
    # Wall-free soft world gradients.
    {"id": "dream_dusk", "name": "Dream Dusk", "kind": "dream_dark"},
    {"id": "dream_ember", "name": "Dream Ember", "kind": "dream_dark"},
    {"id": "dream_aurora", "name": "Dream Aurora", "kind": "dream_dark"},
    {"id": "dream_mist", "name": "Dream Mist", "kind": "dream_light"},
    {"id": "dream_dawn", "name": "Dream Dawn", "kind": "dream_light"},
    {"id": "dream_haze", "name": "Dream Haze", "kind": "dream_light"},
]
BG_PRESET_IDS = {row["id"] for row in BUILTIN_BACKGROUNDS}
MAX_BG_BYTES = 400 * 1024 * 1024
# Looks that ship with the desk. They list ahead of the saved ones and cannot be removed or overwritten.
BUILTIN_PRESETS = [
    {"id": "d0000001", "name": "Studio Default", "key": 420.0, "graze": 2400.0, "sides": 700.0, "amber": 700.0, "exposure": 0.0, "cove": 0, "props": 1},
    {"id": "d0000002", "name": "Warm Evening", "key": 260.0, "graze": 900.0, "sides": 500.0, "amber": 1400.0, "exposure": 0.1, "cove": 0, "props": 1},
    {"id": "d0000003", "name": "Cool Teal", "key": 300.0, "graze": 3400.0, "sides": 900.0, "amber": 260.0, "exposure": -0.1, "cove": 0, "props": 1},
    {"id": "d0000004", "name": "Clean Bright", "key": 650.0, "graze": 1500.0, "sides": 1100.0, "amber": 500.0, "exposure": 0.4, "cove": 0, "props": 1},
    {"id": "d0000005", "name": "Moody Noir", "key": 150.0, "graze": 600.0, "sides": 160.0, "amber": 300.0, "exposure": -0.5, "cove": 0, "props": 1},
    {"id": "d0000006", "name": "Spotlight Desk", "key": 560.0, "graze": 400.0, "sides": 120.0, "amber": 900.0, "exposure": -0.2, "cove": 0, "props": 1},
    {"id": "d0000007", "name": "Soft Even", "key": 380.0, "graze": 1800.0, "sides": 1300.0, "amber": 900.0, "exposure": 0.2, "cove": 0, "props": 1},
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
EXPORT_RES = {"960x540", "1280x720", "1920x1080", "1080x1080", "1080x1920"}
PREVIEW_RES = {"16x9": "640x360", "1x1": "540x540", "9x16": "360x640"}
STILL_RES = {"16x9": "1280x720", "1x1": "720x720", "9x16": "720x1280"}
EXPORT_DEFAULT = {"16x9": "1280x720", "1x1": "1080x1080", "9x16": "1080x1920"}
ASPECT_OF = {"960x540": "16x9", "1280x720": "16x9", "1920x1080": "16x9", "1080x1080": "1x1", "1080x1920": "9x16"}
MOVE_SPEED_RANGE = (0.25, 4.0)
TAGS = ("Jotha", "Hez")
DEFAULT_HOST_NAMES = {"Jotha": "Host A", "Hez": "Host B"}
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
_render_job_id = None   # id of the job that owns _render
_cancelled = set()  # job ids whose current render was cancelled from the desk


def _release_render():
    """Give the GPU back. Never call this while holding _lock."""
    global _render, _render_job_id
    with _lock:
        _render = None
        _render_job_id = None


def _kill_proc(proc):
    """Stop a render process and its Blender children."""
    if not hasattr(proc, "terminate"):
        return
    if sys.platform == "win32":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.terminate()
    except OSError:
        pass


def _cancel_render(job):
    """Stop the render this job owns. Returns False when it is not the one running."""
    with _lock:
        if _render is None or _render_job_id != job["id"]:
            return False
        _cancelled.add(job["id"])
        proc = _render
    job["progress"] = "cancelling"
    _kill_proc(proc)                       # a placeholder (True) has no process yet; _read_log stops it on arrival
    return True


def _finish_cancel(job):
    """When this job was cancelled, return it to the analyzed state and report True."""
    with _lock:
        if job["id"] not in _cancelled:
            return False
        _cancelled.discard(job["id"])
    job["phase"] = "analyzed"
    job["progress"] = "cancelled"
    job["progress_pct"] = 0
    job["error"] = ""
    job["eta_seconds"] = None
    _save(job)
    return True


def _meta_path(job_id):
    return os.path.join(JOBS, job_id, "meta.json")


def _save(job):
    os.makedirs(os.path.join(JOBS, job["id"]), exist_ok=True)
    data = {k: v for k, v in job.items() if k != "log"}
    data["log_tail"] = job.get("log", [])[-20:]
    with open(_meta_path(job["id"]), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)


def _clean_host_name(value, fallback):
    name = " ".join(str(value or "").split())[:40]
    return name or fallback


def _stem_host_name(filename, fallback):
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    stem = " ".join(stem.replace("_", " ").replace("-", " ").split())[:40]
    return stem or fallback


def _host_names(job):
    """Display names for the two seats. Pipeline tags stay Jotha/Hez; the desk shows these instead."""
    raw = job.get("host_names") if isinstance(job.get("host_names"), dict) else {}
    return {
        tag: _clean_host_name(raw.get(tag), DEFAULT_HOST_NAMES[tag])
        for tag in TAGS
    }


def _set_host_names(job, body):
    if not isinstance(body, dict):
        raise ValueError("send both host names as JSON")
    current = _host_names(job)
    next_names = {}
    for tag in TAGS:
        if tag in body:
            next_names[tag] = _clean_host_name(body.get(tag), DEFAULT_HOST_NAMES[tag])
        else:
            next_names[tag] = current[tag]
    if not next_names["Jotha"] or not next_names["Hez"]:
        raise ValueError("each host needs a name")
    if next_names != current:
        job["titles_rev"] = time.time()       # lower-thirds carry the host names
    job["host_names"] = next_names
    _save(job)
    return _public(job)


# ---- performance, titles, captions -------------------------------------------------------------------------------

def _clamp_performance(body):
    body = body if isinstance(body, dict) else {}
    out = {}
    for key, default in DEFAULT_PERFORMANCE.items():
        try:
            value = float(body.get(key, default))
        except (TypeError, ValueError):
            value = default
        if not math.isfinite(value):
            value = default
        out[key] = round(max(0.0, min(1.0, value)), 3)
    return out


def _performance(job):
    raw = job.get("performance") if isinstance(job.get("performance"), dict) else {}
    return _clamp_performance({**DEFAULT_PERFORMANCE, **raw})


def _set_performance(job, body):
    if not isinstance(body, dict):
        raise ValueError("send the performance knobs as JSON")
    job["performance"] = _clamp_performance({**_performance(job), **{k: v for k, v in body.items() if k in DEFAULT_PERFORMANCE}})
    job["performance_rev"] = time.time()
    _save(job)
    return _public(job)


RATE_MODES = ("full", "twos", "half")
DEFAULT_RENDER_OPTS = {"fast": 1, "lean": 1, "rate": "full"}


def _render_opts(job):
    """Output-tab speed options. fast: Eevee at 8-16 samples, no raytracing, hard shadows. lean: no motion blur, small
    shadow maps, 1080p cap. rate: full = 24 fps, twos = characters held for 2 frames, half = 12 fps."""
    raw = job.get("render_opts") if isinstance(job.get("render_opts"), dict) else {}
    rate = str(raw.get("rate", DEFAULT_RENDER_OPTS["rate"])).lower()
    return {
        "fast": _cel_flag(raw.get("fast", DEFAULT_RENDER_OPTS["fast"])),
        "lean": _cel_flag(raw.get("lean", DEFAULT_RENDER_OPTS["lean"])),
        "rate": rate if rate in RATE_MODES else DEFAULT_RENDER_OPTS["rate"],
    }


def _set_render_opts(job, body):
    if not isinstance(body, dict):
        raise ValueError("send the render options as JSON")
    job["render_opts"] = _render_opts({**_render_opts(job), **{k: v for k, v in body.items() if k in DEFAULT_RENDER_OPTS}})
    job["render_opts_rev"] = time.time()
    _save(job)
    return _public(job)


def _resume_key(job, kind, res, samples, max_seconds, cycles, chunk):
    """Hash of everything that changes the picture. Frames left by a stopped render are reused only when it matches."""
    perf = _plan_paths(job)["perf"]
    st = os.stat(perf)
    scripts = os.path.join(ROOT, "scripts")
    code = max((os.path.getmtime(os.path.join(scripts, f)) for f in os.listdir(scripts) if f.endswith(".py")), default=0)
    payload = {
        "kind": kind, "res": res, "samples": samples, "seconds": max_seconds, "cycles": bool(cycles), "chunk": chunk,
        "look": _cast_look(job) or _load_look(), "bg": _background(job), "perf": _performance(job), "opts": _render_opts(job),
        "perf_file": [st.st_size, int(st.st_mtime)], "shots_rev": job.get("shots_rev"), "cast_rev": job.get("cast_rev"),
        "background_rev": job.get("background_rev"), "code": int(code),
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _resume_info(job):
    """Frames a stopped preview/export left behind (shown on the Output tab; the next run resumes when nothing changed)."""
    out = {}
    for kind in ("preview", "export"):
        d = os.path.join(ROOT, "work", f"{job['id']}-{kind}", "frames")
        try:
            n = sum(1 for f in os.listdir(d) if f.endswith(".png"))
        except OSError:
            continue
        if n:
            out[kind] = n
    return out


def _perf_chunk_args(job):
    perf = _performance(job)
    look = _cast_look(job) or _load_look()
    args = [arg for key in ("jaw", "gesture", "look_partner", "blink") for arg in ("--" + key.replace("_", "-"), str(perf[key]))]
    opts = _render_opts(job)
    args.extend(["--fast", str(opts["fast"]), "--lean", str(opts["lean"]), "--rate", opts["rate"]])
    args.extend(["--cel", str(_cel_flag(look.get("cel", 0)))])
    args.extend(_mood_args(look))
    return args


def _bg_dir(job):
    path = os.path.join(JOBS, job["id"], "background")
    os.makedirs(path, exist_ok=True)
    return path


def _bg_fbx_path(job):
    name = (_background(job).get("fbx_name") or "").strip()
    if not name:
        return ""
    path = os.path.join(_bg_dir(job), name)
    return path if os.path.isfile(path) else ""


def _clamp_background(body):
    body = body if isinstance(body, dict) else {}
    out = dict(DEFAULT_BACKGROUND)
    preset = str(body.get("preset") or out["preset"]).strip().lower()
    out["preset"] = preset if preset in BG_PRESET_IDS else "studio"
    out["hide_studio"] = bool(body.get("hide_studio", out["hide_studio"]))
    out["uniform_scale"] = bool(body.get("uniform_scale", out["uniform_scale"]))
    def num(key, lo, hi, default):
        try:
            value = float(body.get(key, default))
        except (TypeError, ValueError):
            value = default
        if not math.isfinite(value):
            value = default
        return float(max(lo, min(hi, value)))
    out["scale"] = num("scale", 0.05, 40.0, out["scale"])
    out["sx"] = num("sx", 0.05, 40.0, out["sx"])
    out["sy"] = num("sy", 0.05, 40.0, out["sy"])
    out["sz"] = num("sz", 0.05, 40.0, out["sz"])
    out["x"] = num("x", -40.0, 40.0, out["x"])
    out["y"] = num("y", -40.0, 40.0, out["y"])
    out["z"] = num("z", -20.0, 20.0, out["z"])
    if out["uniform_scale"]:
        out["sx"] = out["sy"] = out["sz"] = out["scale"]
    name = str(body.get("fbx_name") or out["fbx_name"] or "").strip()
    out["fbx_name"] = os.path.basename(name)[:80] if name else ""
    return out


def _background(job):
    raw = job.get("background") if isinstance(job.get("background"), dict) else {}
    bg = _clamp_background({**DEFAULT_BACKGROUND, **raw})
    # Drop a stale filename if the file is gone.
    if bg["fbx_name"] and not os.path.isfile(os.path.join(_bg_dir(job), bg["fbx_name"])):
        bg["fbx_name"] = ""
    return bg


def _set_background(job, body):
    if not isinstance(body, dict):
        raise ValueError("send the background as JSON")
    current = _background(job)
    merged = {**current, **{k: body[k] for k in body if k in DEFAULT_BACKGROUND or k in ("preset", "hide_studio", "uniform_scale", "fbx_name")}}
    if "fbx_name" not in body:
        merged["fbx_name"] = current["fbx_name"]
    job["background"] = _clamp_background(merged)
    job["background_rev"] = time.time()
    _save(job)
    return _public(job)


def _background_args(job, blend):
    bg = _background(job)
    args = [blend, "--python", os.path.join("scripts", "apply_background.py"), "--",
            "--preset", bg["preset"],
            "--hide-studio", "1" if bg["hide_studio"] and bg["fbx_name"] else "0",
            "--uniform", "1" if bg["uniform_scale"] else "0",
            "--scale", str(bg["scale"]),
            "--sx", str(bg["sx"]), "--sy", str(bg["sy"]), "--sz", str(bg["sz"]),
            "--x", str(bg["x"]), "--y", str(bg["y"]), "--z", str(bg["z"])]
    fbx = _bg_fbx_path(job)
    if fbx:
        args.extend(["--fbx", fbx])
    return args


def _apply_background_to_blend(job, blend):
    job["log"] = (job.get("log") or []) + ["updating the background"]
    _run_blender(job, _background_args(job, blend), "setting the background", max(int(job.get("progress_pct") or 0), 28))


def _aspect_of(res):
    return ASPECT_OF.get(res) or _aspect_from_size(res)


def _aspect_from_size(res):
    """Aspect for any WxH (the preview and still sizes are not in ASPECT_OF)."""
    try:
        w, h = (int(x) for x in str(res).lower().split("x"))
    except ValueError:
        return "16x9"
    return "1x1" if w == h else "9x16" if h > w else "16x9"


def _job_aspect(job, body=None):
    """Aspect from the request body, else the one saved on the job, else 16x9."""
    for source in (body if isinstance(body, dict) else {}, job):
        if source.get("aspect") in PREVIEW_RES:
            return source["aspect"]
    return "16x9"


def _default_titles(job):
    # Intro, outro and lower-thirds stay off until the user turns them on.
    return {"intro": "", "outro": "", "lower_thirds": False}


def _clean_title(value):
    return " ".join(str(value or "").split())[:80]


def _titles(job):
    out = _default_titles(job)
    raw = job.get("titles") if isinstance(job.get("titles"), dict) else {}
    for key in ("intro", "outro"):
        if key in raw:
            out[key] = _clean_title(raw[key])
    if "lower_thirds" in raw:
        out["lower_thirds"] = bool(raw["lower_thirds"])
    return out


def _set_titles(job, body):
    if not isinstance(body, dict):
        raise ValueError("send the titles as JSON")
    current = _titles(job)
    for key in ("intro", "outro"):
        if key in body:
            current[key] = _clean_title(body[key])
    if "lower_thirds" in body:
        current["lower_thirds"] = bool(body["lower_thirds"])
    job["titles"] = current
    job["titles_rev"] = time.time()
    _save(job)
    return _public(job)


def _captions_path(job):
    return os.path.join(JOBS, job["id"], "captions.json")


def _captions(job):
    if isinstance(job.get("captions"), list):
        return job["captions"]
    try:
        with open(_captions_path(job), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _set_captions(job, items):
    if not isinstance(items, list):
        raise ValueError("send the captions as a list")
    if len(items) > 600:
        raise ValueError("600 captions is the limit")
    total = float(job.get("seconds") or 0)
    rows = []
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"caption {n} needs a start, an end and text")
        try:
            t0, t1 = float(item.get("t0")), float(item.get("t1"))
        except (TypeError, ValueError):
            raise ValueError(f"caption {n} needs a start and an end time")
        text = " ".join(str(item.get("text") or "").split())[:200]
        if not (math.isfinite(t0) and math.isfinite(t1)) or t0 < 0 or t1 <= t0:
            raise ValueError(f"caption {n}: the end must come after the start")
        if not text:
            raise ValueError(f"caption {n} has no text")
        if total and t0 >= total:
            continue                      # starts after the cut ends
        rows.append({"t0": round(t0, 2), "t1": round(min(t1, total) if total else t1, 2), "text": text})
    rows.sort(key=lambda row: row["t0"])
    job["captions"] = rows
    job["titles_rev"] = time.time()
    os.makedirs(os.path.join(JOBS, job["id"]), exist_ok=True)
    with open(_captions_path(job), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    _save(job)
    return _public(job)


_TIME = r"(?:\d+:)?\d+:\d{1,2}(?:\.\d+)?|\d+(?:\.\d+)?"
_CAPTION_LINE = re.compile(rf"^\s*\[?({_TIME})(?:\s*[-\u2013\u2014]\s*({_TIME}))?\]?[\s:]+(\S.*?)\s*$")
CAPTION_HOLD = 4.0      # seconds a start-only cue stays up unless the next cue comes first


def _clock_seconds(token):
    seconds = 0.0
    for part in token.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def _parse_caption_paste(text, total=None):
    """Lines like `1:05 text`, `1:05-1:09 text` or `65.5 text` -> [{t0, t1, text}]. A cue without an end
    ends when the next cue starts, or after four seconds."""
    cues = []
    for n, line in enumerate(str(text or "").splitlines(), 1):
        if not line.strip():
            continue
        hit = _CAPTION_LINE.match(line)
        if not hit:
            raise ValueError(f"line {n} needs a time first, like 0:05 Hello")
        t0 = _clock_seconds(hit.group(1))
        t1 = _clock_seconds(hit.group(2)) if hit.group(2) else None
        if t1 is not None and t1 <= t0:
            raise ValueError(f"line {n}: the end must come after the start")
        cues.append({"t0": t0, "t1": t1, "text": hit.group(3)})
    cues.sort(key=lambda cue: cue["t0"])
    for i, cue in enumerate(cues):
        if cue["t1"] is None:
            nxt = cues[i + 1]["t0"] if i + 1 < len(cues) else None
            cue["t1"] = min(cue["t0"] + CAPTION_HOLD, nxt) if nxt is not None and nxt > cue["t0"] else cue["t0"] + CAPTION_HOLD
        if total:
            cue["t1"] = min(cue["t1"], float(total))
    return [cue for cue in cues if cue["t1"] > cue["t0"]]


def _post_captions(job, body):
    """Body is {captions: [...]} or {paste: "0:05 text\n..."}."""
    if not isinstance(body, dict):
        raise ValueError("send the captions as JSON")
    if "paste" in body:
        return _set_captions(job, _parse_caption_paste(body.get("paste"), job.get("seconds")))
    return _set_captions(job, body.get("captions"))


def _write_titles_ass(job, res, frames=None):
    """Write the ASS file (intro/outro, host lower-thirds, captions) with scripts/make_titles.py.
    Returns its path, or "" when there is nothing to show."""
    titles, captions = _titles(job), _captions(job)
    out = os.path.join(JOBS, job["id"], "titles.ass")
    # Intro/outro are only what the user typed — never the project title.
    intro = titles["intro"].strip()
    outro = titles["outro"].strip()
    if not (intro or outro or titles["lower_thirds"] or captions):
        if os.path.isfile(out):
            os.remove(out)
        return ""
    paths = _plan_paths(job)
    shots = paths["edit_edl"] if os.path.isfile(paths["edit_edl"]) else paths["auto_edl"]
    names = _host_names(job)
    cfg = {
        "out": out, "res": res, "fps": int(job.get("fps") or 24),
        "frames": int(frames if frames else job.get("frames") or 0),
        "intro": intro, "outro": outro, "lower_thirds": titles["lower_thirds"],
        "hosts": {tag: names[tag] for tag in TAGS},
        "shots": shots if os.path.isfile(shots) else [],
        "captions": captions,
    }
    proc = subprocess.run([sys.executable, os.path.join("scripts", "make_titles.py"), "--stdin"],
                          cwd=ROOT, input=json.dumps(cfg), capture_output=True, text=True)
    if proc.returncode != 0 or not os.path.isfile(out):
        raise RuntimeError((proc.stderr or proc.stdout or "could not write the titles").strip()[-400:])
    return out


def _output_info(job, kind):
    ext = "png" if kind == "still" else "mp4"
    path = os.path.join(RENDERS, f"{job['id']}-{kind}.{ext}")
    if not os.path.isfile(path):
        return None
    return {"path": os.path.basename(path), "mtime": os.path.getmtime(path), "kind": kind}


def _note_output(job, kind):
    info = _output_info(job, kind)
    if info:
        outputs = dict(job.get("last_outputs") or {})
        outputs[kind] = info
        job["last_outputs"] = outputs


def _last_outputs(job):
    """What the desk lists as the latest files. The file on disk is the truth (it may have been removed);
    job["last_outputs"] keeps the record written when a render finished."""
    out = {}
    for kind in ("still", "preview", "export"):
        info = _output_info(job, kind)
        if info:
            out[kind] = info
    return out


def _public(job):
    out = {k: job.get(k) for k in (
        "id", "jotha_name", "hez_name", "seconds", "fps", "frames", "shots",
        "phase", "progress", "error", "preview_ready", "export_ready", "still_ready",
        "still_seconds", "still_rev", "chunks_done", "chunks_total", "progress_pct", "log_tail", "created",
        "shots_edited", "shots_rev", "shot_style",
    )}
    stem = os.path.splitext(job.get("jotha_name") or "cut")[0]
    out["title"] = " ".join(str(job.get("title") or stem).split())[:60] or stem
    out["host_names"] = _host_names(job)
    out["log_tail"] = job.get("log", [])[-20:]
    out["shots_edited"] = bool(job.get("shots_edited"))
    out["shots_rev"] = float(job.get("shots_rev") or 0)
    out["shot_style"] = job.get("shot_style") or ""
    out["preview_stale"] = _older_than_shots(job, "preview")
    out["export_stale"] = _older_than_shots(job, "export")
    out["cast"] = {tag: ({"name": entry.get("name") or "custom.fbx"} if entry else None) for tag, entry in _cast_map(job).items()}
    out["cast_rev"] = float(job.get("cast_rev") or 0)
    out["look"] = _cast_look(job)
    out["performance"] = _performance(job)
    out["titles"] = _titles(job)
    out["captions"] = _captions(job)
    out["titles_rev"] = float(job.get("titles_rev") or 0)
    out["performance_rev"] = float(job.get("performance_rev") or 0)
    out["render_opts"] = _render_opts(job)
    out["resume_frames"] = {} if job.get("phase") in ("previewing", "exporting", "stilling") else _resume_info(job)
    out["aspect"] = job.get("aspect") or "16x9"
    out["format_res"] = job.get("format_res") or ""
    busy = job.get("phase") in ("previewing", "exporting", "stilling")
    eta = job.get("eta_seconds")
    out["eta_seconds"] = int(eta) if busy and isinstance(eta, (int, float)) and eta >= 0 else None
    out["last_outputs"] = _last_outputs(job)
    out["background"] = _background(job)
    out["background_rev"] = float(job.get("background_rev") or 0)
    out["background_presets"] = BUILTIN_BACKGROUNDS
    return out


def _older_than_shots(job, kind):
    """True when a rendered movie was made before the last hand edit of the shots, the last character change,
    or the last change to the titles, captions, performance knobs or background."""
    rev = max(float(job.get(key) or 0) for key in ("shots_rev", "cast_rev", "titles_rev", "performance_rev", "background_rev", "render_opts_rev", "look_rev"))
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
        job["eta_seconds"] = None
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


def _clamp_speed(value):
    try:
        speed = float(value)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(speed):
        return 1.0
    return round(max(MOVE_SPEED_RANGE[0], min(MOVE_SPEED_RANGE[1], speed)), 3)


def _public_shots(edit, fps=None):
    """Shots as the desk sees them. `punch` is a list of absolute times in seconds."""
    fps = int(fps or edit.get("fps") or 24)
    rows = []
    for s in edit["shots"]:
        row = {k: s.get(k) for k in ("cam", "move", "subject", "holder", "t0", "t1")}
        row["move_speed"] = _clamp_speed(s.get("move_speed") or 1.0)
        row["hold"] = bool(s.get("hold"))
        row["punch"] = [round(int(p) / fps, 3) for p in (s.get("punch") or [])]
        rows.append(row)
    return rows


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
    # What the previous edit knew about each shot, so a trim elsewhere keeps its punch, speed and hold.
    kept = {
        (s["cam"], int(s["start"]), int(s["end"])): {
            "punch": list(s.get("punch") or []),
            "move_speed": _clamp_speed(s.get("move_speed") or 1.0),
            "hold": bool(s.get("hold")),
        }
        for s in base["shots"]
    }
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
        rows.append((start, cam, move, item))
    rows.sort(key=lambda row: row[0])
    starts = [0] + [max(0, min(total, int(round(row[0] * fps)))) for row in rows[1:]]
    ends = starts[1:] + [total]
    shots = []
    for (_, cam, move, item), start, end in zip(rows, starts, ends):
        if end - start < MIN_SHOT_FRAMES:
            raise ValueError("a shot cannot be shorter than a quarter of a second")
        old = kept.get((cam, start, end)) or {"punch": [], "move_speed": 1.0, "hold": False}
        speed = _clamp_speed(item["move_speed"]) if item.get("move_speed") is not None else old["move_speed"]
        hold = bool(item["hold"]) if "hold" in item else old["hold"]
        punch = old["punch"]
        if "punch" in item or "punch_at" in item or "punch_frames" in item:
            punch = []
            for key, scale in (("punch", fps), ("punch_at", fps), ("punch_frames", 1)):
                raw = item.get(key)
                for value in (raw if isinstance(raw, list) else [] if raw is None else [raw]):
                    try:
                        frame = int(round(float(value) * scale))
                    except (TypeError, ValueError):
                        raise ValueError("a punch time must be a number")
                    punch.append(frame)
        shots.append({
            "cam": cam, "move": move,
            "subject": cam.rsplit("_", 1)[1] if "_" in cam else "both",
            "holder": None, "start": start, "end": end,
            "punch": sorted({p for p in punch if start <= p < end}),
            "move_speed": speed, "hold": hold,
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
    job["shots"] = _public_shots({"shots": shots}, fps)
    job["shots_edited"] = True
    job["shot_style"] = ""
    job["shots_rev"] = time.time()
    job["progress"] = f"{len(shots)} shots (edited)"
    _save(job)


def _punch_at(job, seconds):
    """Add a punch-in at `seconds` to the shot under that time, keeping every other shot setting."""
    try:
        at = float(seconds)
    except (TypeError, ValueError):
        raise ValueError("send the punch time in seconds")
    if not math.isfinite(at) or at < 0:
        raise ValueError("send the punch time in seconds")
    shots = job.get("shots") or []
    if not shots:
        raise ValueError("this project has no shots yet")
    fps = int(job.get("fps") or 24)
    frame = max(0, min(int(job.get("frames") or 1) - 1, int(round(at * fps))))
    hit = next((i for i, s in enumerate(shots) if int(round(s["t0"] * fps)) <= frame < int(round(s["t1"] * fps))), len(shots) - 1)
    items = []
    for i, s in enumerate(shots):
        punch = list(s.get("punch") or [])
        if i == hit and not any(int(round(p * fps)) == frame for p in punch):
            punch.append(round(frame / fps, 3))
        items.append({"cam": s["cam"], "move": s["move"], "t0": s["t0"], "move_speed": s.get("move_speed", 1.0),
                      "hold": bool(s.get("hold")), "punch": sorted(punch)})
    _edit_shots(job, items)


def _same_cut(a, b):
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if (x.get("cam"), x.get("move"), int(x.get("start")), int(x.get("end"))) != (
            y.get("cam"), y.get("move"), int(y.get("start")), int(y.get("end"))
        ):
            return False
    return True


def _splice_held(new_shots, held, total, fps):
    """Lay the held shots over a fresh cut. Any new shot that overlaps a held range is cut back (or dropped) so the
    held shot keeps its camera, move, speed and punches for its whole span; slivers left over are absorbed."""
    held = sorted(({**s, "start": int(s["start"]), "end": int(s["end"])} for s in held), key=lambda s: s["start"])
    pieces = []
    for shot in new_shots:
        spans = [(int(shot["start"]), int(shot["end"]))]
        for h in held:
            cut = []
            for a, b in spans:
                if h["end"] <= a or h["start"] >= b:
                    cut.append((a, b))
                    continue
                if a < h["start"]:
                    cut.append((a, h["start"]))
                if b > h["end"]:
                    cut.append((h["end"], b))
            spans = cut
        for a, b in spans:
            pieces.append({**shot, "start": a, "end": b, "hold": False,
                           "punch": [p for p in (shot.get("punch") or []) if a <= p < b]})
    rows = [(s, False) for s in pieces] + [(s, True) for s in held]
    rows.sort(key=lambda row: row[0]["start"])
    rows = [row for row in rows if row[1] or row[0]["end"] - row[0]["start"] >= MIN_SHOT_FRAMES]
    for i in range(len(rows) - 1):                 # close the gaps a dropped sliver left
        (a, a_held), (b, b_held) = rows[i], rows[i + 1]
        if a["end"] == b["start"]:
            continue
        if not a_held:
            a["end"] = b["start"]
        elif not b_held:
            b["start"] = a["end"]
        else:
            a["end"] = b["start"]
    if rows:
        rows[0][0]["start"] = 0
        rows[-1][0]["end"] = total
    out = []
    for s, _ in rows:
        s["t0"], s["t1"] = round(s["start"] / fps, 2), round(s["end"] / fps, 2)
        out.append(s)
    return out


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
    # Held shots survive a recut: take them from the current hand edit before it is replaced.
    held = []
    if os.path.isfile(paths["edit_edl"]):
        held = [s for s in _read_edl(paths["edit_edl"])["shots"] if s.get("hold")]
    if held:
        edit["shots"] = _splice_held(edit["shots"], held, int(edit.get("frames") or job.get("frames") or 0),
                                     int(edit.get("fps") or job.get("fps") or 24))
        with open(pending, "w", encoding="utf-8") as fh:
            json.dump(edit, fh, indent=1)
    if not held and _same_cut(edit["shots"], auto["shots"]):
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
    job["shots"] = _public_shots(edit, edit.get("fps") or job.get("fps"))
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
        _run_blender(job, _look_knob_args(blend, look), "setting the lights", 36)
        with open(_cast_look_path(job), "w", encoding="utf-8") as fh:
            json.dump(look, fh)
        _apply_background_to_blend(job, blend)
    if os.path.isfile(blend + "1"):
        os.remove(blend + "1")          # Blender's save backup doubles the disk use
    return blend


def _fail_cast(job, message):
    global _render
    job["phase"] = "analyzed"
    job["error"] = message
    job["progress"] = "character change failed"
    _save(job)
    _release_render()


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
    # Frames go to a PNG sequence under work/<id>-<kind>/frames. run_episode.py keeps them when a render stops and
    # reuses them only while the resume key (look, cut, size, samples, options...) is unchanged; otherwise it starts clean.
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
    look = _cast_look(job) or _load_look()
    try:
        if _has_custom(job):
            scene_args = ["--scene", _ensure_cast(job, look)]
        else:
            sys.path.insert(0, os.path.join(ROOT, "scripts"))
            import scene_stale
            why = scene_stale.stale_reason()
            if why:
                job["log"] = (job.get("log") or []) + [f"rebuilding scene/caplanthe.blend: {why}"]
                _run_blender(job, ["--python", os.path.join("scripts", "build_scene.py")],
                             "rebuilding the scene", 12)
                _apply_look_to_blend(job, MASTER_BLEND, look, force_layer=True)
            else:
                _apply_look_to_blend(job, MASTER_BLEND, look, force_layer=False)
    except Exception as ex:
        _release_render()
        if _finish_cancel(job):
            return
        job["phase"] = "analyzed"
        job["error"] = str(ex)
        job["progress"] = f"{kind} failed"
        _save(job)
        return
    job["progress"] = "starting Blender"
    job["progress_pct"] = max(int(job.get("progress_pct") or 0), 18)
    _save(job)
    perf = _plan_paths(job)["perf"]
    if not os.path.isfile(perf):
        job["phase"] = "analyzed"
        job["error"] = "this project has no camera cut yet"
        job["progress"] = f"{kind} failed"
        _save(job)
        _release_render()
        return
    span_frames = int(job.get("frames") or 0)
    if max_seconds:
        span_frames = min(span_frames, int(math.ceil(float(max_seconds) * int(job.get("fps") or 24))))
    titles_args = []
    try:
        ass = _write_titles_ass(job, res, span_frames)
        if ass:
            titles_args = ["--titles", ass]
    except Exception as ex:
        job["phase"] = "analyzed"
        job["error"] = f"could not write the titles: {ex}"
        job["progress"] = f"{kind} failed"
        _save(job)
        _release_render()
        return
    cmd = [sys.executable, "-u", os.path.join("scripts", "run_episode.py"),
           job["jotha_path"], job["hez_path"], out,
           "--blender", BLENDER, "--res", res, "--aspect", _aspect_of(res), "--samples", str(samples),
           "--jobs", "1", "--chunk", str(chunk), "--max-seconds", str(max_seconds or 0),
           "--perf", perf, "--resume-key", _resume_key(job, kind, res, samples, max_seconds, cycles, chunk)
           ] + _perf_chunk_args(job) + titles_args + scene_args
    try:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    except OSError as ex:
        job["phase"] = "analyzed"
        job["error"] = str(ex)
        _save(job)
        _release_render()
        return
    with _lock:
        _render = proc
        stop = job["id"] in _cancelled
    if stop:
        _kill_proc(proc)
    chunk_starts, chunk_times = [], []
    job["eta_seconds"] = None
    try:
        for raw in proc.stdout:
            line = raw.rstrip()
            if not line:
                continue
            job["log"] = (job.get("log") or [])[-40:] + [line]
            if line.startswith("rebuilding"):
                job["progress"] = "rebuilding the scene"
                job["progress_pct"] = 16
            elif line.startswith("resuming"):
                job["progress"] = line
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 20)
            elif line.startswith("render frames"):
                job["progress"] = line
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 22)
                chunk_starts.append(time.time())
            elif line.startswith("done "):
                job["chunks_done"] = int(job.get("chunks_done") or 0) + 1
                total = max(1, int(job.get("chunks_total") or 1))
                job["progress"] = f"chunk {job['chunks_done']} / {total}"
                job["progress_pct"] = 22 + int(70 * job["chunks_done"] / total)
                if chunk_starts:
                    chunk_times.append(time.time() - chunk_starts.pop(0))
                if chunk_times:
                    remaining = max(0, total - job["chunks_done"])
                    job["eta_seconds"] = int(round(sum(chunk_times) / len(chunk_times) * remaining))
            elif line.startswith("DONE "):
                job["progress"] = "encoding finished"
                job["progress_pct"] = 96
                job["eta_seconds"] = 0
            elif line.startswith("frames="):
                job["progress"] = line.split(" speaking")[0]
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 12)
        code = proc.wait()
    finally:
        _release_render()
    job["eta_seconds"] = None
    if _finish_cancel(job):
        if os.path.isfile(out):
            try:
                os.remove(out)
            except OSError:
                pass
        job["preview_ready" if kind == "preview" else "export_ready"] = False
        _save(job)
        return
    if code == 0 and os.path.isfile(out):
        job["phase"] = "analyzed"
        job["progress"] = f"{kind} ready"
        job["progress_pct"] = 100
        job["preview_ready" if kind == "preview" else "export_ready"] = True
        _note_output(job, kind)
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
    try:
        look["cove"] = max(0.0, min(1.0, float(look["cove"])))
    except (TypeError, ValueError):
        look["cove"] = DEFAULT_LOOK["cove"]
    look["props"] = _props_flag(look["props"])
    look["cel"] = _cel_flag(look.get("cel", DEFAULT_LOOK["cel"]))
    look.update(_clamp_mood(look))
    return look


def _props_flag(value):
    """1 shows the desk props, 0 clears the desk."""
    if isinstance(value, str):
        return 0 if value.strip().lower() in ("0", "false", "no", "off", "") else 1
    return 1 if value else 0


def _cel_flag(value):
    """1 enables Spider-Verse cel shading; 0 leaves the realistic look."""
    if isinstance(value, str):
        return 1 if value.strip().lower() in ("1", "true", "yes", "on") else 0
    return 1 if value else 0


def _hex_colour(value, default):
    """A '#rrggbb' string from the colour picker, or the default."""
    text = str(value or "").strip().lower()
    if len(text) == 7 and text[0] == "#" and all(c in "0123456789abcdef" for c in text[1:]):
        return text
    return default


def _hex_linear(value):
    """'#rrggbb' (sRGB) -> 'r,g,b' linear, the form apply_moodlight.py takes."""
    chan = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in chan]
    return ",".join(f"{c:.4f}" for c in lin)


def _clamp_mood(body):
    """The mood-light look: replaces cel when both are on. Colours are picker hex, ink thickness is in metres."""
    try:
        ink = float(body.get("mood_ink", DEFAULT_LOOK["mood_ink"]))
    except (TypeError, ValueError):
        ink = DEFAULT_LOOK["mood_ink"]
    if not math.isfinite(ink):
        ink = DEFAULT_LOOK["mood_ink"]
    return {
        "mood": _cel_flag(body.get("mood", DEFAULT_LOOK["mood"])),
        "mood_sun": _hex_colour(body.get("mood_sun"), DEFAULT_LOOK["mood_sun"]),
        "mood_key": _hex_colour(body.get("mood_key"), DEFAULT_LOOK["mood_key"]),
        "mood_ink": round(float(max(0.005, min(0.06, ink))), 4),
        "mood_gobo": _cel_flag(body.get("mood_gobo", DEFAULT_LOOK["mood_gobo"])),
    }


def _mood_args(look):
    """--mood plus its knobs for render_chunk.py / apply_look_knobs.py (the knobs are only needed when mood is on)."""
    mood = _clamp_mood(look)
    args = ["--mood", str(mood["mood"])]
    if mood["mood"]:
        args.extend(["--mood-sun-color", _hex_linear(mood["mood_sun"]), "--mood-key-color", _hex_linear(mood["mood_key"]),
                     "--mood-ink-thickness", str(mood["mood_ink"]), "--mood-gobo", "2" if mood["mood_gobo"] else "0"])
    return args


def _clamp_look(body):
    def num(key, lo, hi):
        try:
            value = float(body.get(key, DEFAULT_LOOK[key]))
        except (TypeError, ValueError):
            value = DEFAULT_LOOK[key]
        if not math.isfinite(value):
            value = DEFAULT_LOOK[key]
        return float(max(lo, min(hi, value)))
    return {
        "key": num("key", 0, 800),
        "graze": num("graze", 0, 4000),
        "sides": num("sides", 0, 1600),
        "amber": num("amber", 0, 1600),
        "exposure": num("exposure", -1.5, 1.5),
        "cove": num("cove", 0, 1),
        "props": _props_flag(body.get("props", DEFAULT_LOOK["props"])),
        "cel": _cel_flag(body.get("cel", DEFAULT_LOOK["cel"])),
        **_clamp_mood(body),
    }


def _save_look(look):
    os.makedirs(JOBS, exist_ok=True)
    with open(LOOK_PATH, "w", encoding="utf-8") as fh:
        json.dump(look, fh)


def _store_look(job, body):
    """Save the Look-tab settings for the next preview/export without rendering a still (the Output tab's Mood light
    toggle). Renders put the saved look on the scene before they start."""
    if not isinstance(body, dict):
        raise ValueError("send the look as JSON")
    look = _clamp_look(body)
    if _has_custom(job):
        os.makedirs(_cast_dir(job), exist_ok=True)
        with open(_cast_look_path(job), "w", encoding="utf-8") as fh:
            json.dump(look, fh)
    else:
        _save_look(look)
    job["look_rev"] = time.time()
    _save(job)
    return _public(job)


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


def _look_knob_args(blend, look):
    return [blend, "--python", os.path.join("scripts", "apply_look_knobs.py"), "--",
            "--key", str(look["key"]), "--graze", str(look["graze"]), "--sides", str(look["sides"]),
            "--amber", str(look["amber"]), "--exposure", str(look["exposure"]),
            "--cove", str(look.get("cove", 0.0)), "--props", str(_props_flag(look.get("props", 1))),
            "--cel", str(_cel_flag(look.get("cel", 0)))] + _mood_args(look)


def _look_lights_missing(job):
    return any("LOOK missing" in (ln or "") for ln in (job.get("log") or [])[-30:])


def _apply_look_to_blend(job, blend, look, force_layer=False):
    """Put the studio look lights on a blend if needed, then set the Look-panel knobs."""
    if not os.path.isfile(blend):
        raise RuntimeError(f"{os.path.basename(blend)} is missing")
    if force_layer:
        job["log"] = (job.get("log") or []) + ["restoring the studio look lights"]
        _run_blender(job, [blend, "--python", os.path.join("scripts", "apply_ref_look.py")],
                     "applying the studio look", 24)
    _run_blender(job, _look_knob_args(blend, look), "setting the lights", 32)
    if _look_lights_missing(job):
        job["log"] = (job.get("log") or []) + ["look lights were missing; restoring them"]
        _run_blender(job, [blend, "--python", os.path.join("scripts", "apply_ref_look.py")],
                     "applying the studio look", 28)
        _run_blender(job, _look_knob_args(blend, look), "setting the lights", 34)
        if _look_lights_missing(job):
            raise RuntimeError("the studio look lights could not be set")
    _apply_background_to_blend(job, blend)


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
    _apply_look_to_blend(job, MASTER_BLEND, look, force_layer=False)


def _look_then_still(job, look, seconds, samples, res=None):
    try:
        _apply_look(job, look)
    except Exception as ex:
        _release_render()
        if _finish_cancel(job):
            return
        job["phase"] = "analyzed"
        job["error"] = str(ex)
        job["progress"] = "look failed"
        _save(job)
        return
    _render_still(job, seconds, samples, look_ready=True, res=res)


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
        stop = job["id"] in _cancelled
    if stop:
        _kill_proc(proc)
    for raw in proc.stdout:
        line = raw.rstrip()
        if not line:
            continue
        _absorb_line(job, line)
    return proc.wait()


def _still_res(job, body=None):
    """Frame size for a still: an allowed size from the request, else its aspect, else the job's size, else 1280x720."""
    body = body if isinstance(body, dict) else {}
    if body.get("res") in EXPORT_RES:
        return body["res"]
    if body.get("aspect") in STILL_RES:
        return STILL_RES[body["aspect"]]
    if job.get("format_res") in EXPORT_RES:
        return job["format_res"]
    return "1280x720"


def _render_still(job, seconds, samples, look_ready=False, res=None):
    res = res if res in EXPORT_RES or res in STILL_RES.values() else _still_res(job)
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
    # Keep the look-apply log when Apply and render just ran; otherwise start a fresh still log.
    if not look_ready:
        job["log"] = []
    _save(job)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import scene_stale
        look = _cast_look(job) or _load_look()
        custom = _has_custom(job)
        if custom:
            blend = _ensure_cast(job, None if look_ready else look)
        else:
            blend = MASTER_BLEND
            why = scene_stale.stale_reason()
            if why:
                job["progress"] = "rebuilding the scene"
                job["progress_pct"] = max(int(job.get("progress_pct") or 0), 20)
                job["log"] = (job.get("log") or []) + [f"rebuilding scene/caplanthe.blend: {why}"]
                _save(job)
                proc = subprocess.Popen(
                    _blender_args(["--python", os.path.join("scripts", "build_scene.py")]),
                    cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                if _read_log(proc, job) != 0:
                    raise RuntimeError("scene rebuild failed")
                look_ready = False
                _apply_look_to_blend(job, blend, look, force_layer=True)
            elif not look_ready:
                _apply_look_to_blend(job, blend, look, force_layer=False)
        perf = os.path.join(JOBS, job["id"], "perf.npz")
        job["progress"] = f"rendering frame {frame} ({frame / fps:.2f}s)"
        job["progress_pct"] = max(int(job.get("progress_pct") or 0), 40)
        _save(job)
        proc = subprocess.Popen(
            _blender_args([blend, "--python", os.path.join("scripts", "render_chunk.py"), "--",
                           "--perf", perf, "--start", str(frame), "--end", str(frame + 1),
                           "--frame", str(frame), "--still", out, "--samples", str(samples), "--res", res,
                           "--aspect", _aspect_of(res)] + _perf_chunk_args(job)),
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        code = _read_log(proc, job)
        if code != 0 or not os.path.isfile(out):
            raise RuntimeError("still render failed")
        job["phase"] = "analyzed"
        job["still_ready"] = True
        job["still_rev"] = time.time()
        job["progress"] = f"still ready, {frame / fps:.2f}s"
        job["progress_pct"] = 100
        _note_output(job, "still")
    except Exception as ex:
        if _finish_cancel(job):
            return
        job["phase"] = "analyzed"
        tail = "\n".join((job.get("log") or [])[-6:])
        job["error"] = tail or str(ex)
        job["progress"] = "still failed"
    finally:
        _release_render()
        with _lock:
            _cancelled.discard(job["id"])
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

    def _job_json(self, job_id, handler, label):
        """POST a JSON body to handler(job, body); it answers with the public job."""
        job = self._job(job_id)
        if not job:
            self._discard_body()
            return self._json(404, {"error": "no such job"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            self._discard_body()
            return self._json(400, {"error": f"send {label} as JSON"})
        try:
            body = self._read_json()
        except json.JSONDecodeError:
            return self._json(400, {"error": f"{label} was not valid JSON"})
        try:
            return self._json(200, handler(job, body))
        except ValueError as ex:
            return self._json(400, {"error": str(ex)})
        except (RuntimeError, OSError) as ex:
            return self._json(500, {"error": str(ex)})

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
        global _render, _render_job_id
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
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "hosts":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self._discard_body()
                return self._json(400, {"error": "send the host names as JSON"})
            try:
                body = self._read_json()
                return self._json(200, _set_host_names(job, body))
            except ValueError as ex:
                return self._json(400, {"error": str(ex)})
            except json.JSONDecodeError:
                return self._json(400, {"error": "the host names were not valid JSON"})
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
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "performance":
            return self._job_json(parts[2], _set_performance, "the performance knobs")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "look-save":
            return self._job_json(parts[2], _store_look, "the look")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "render-options":
            return self._job_json(parts[2], _set_render_opts, "the render options")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "background":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            ctype = self.headers.get("Content-Type") or ""
            if ctype.startswith("multipart/form-data"):
                return self._background_upload(job)
            if not ctype.startswith("application/json"):
                self._discard_body()
                return self._json(400, {"error": "send the background as JSON or an FBX upload"})
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                return self._json(400, {"error": "the background was not valid JSON"})
            try:
                _set_background(job, body)
            except ValueError as ex:
                return self._json(400, {"error": str(ex)})
            # Apply and render the playhead when the client asks (same idea as Look).
            if body.get("apply") or body.get("seconds") is not None:
                if job.get("phase") != "analyzed":
                    return self._json(409, {"error": "wait until the current step finishes"})
                if not BLENDER:
                    return self._json(500, {"error": "Blender 4.2 was not found. Set the BLENDER environment variable."})
                with _lock:
                    if _render is not None:
                        return self._json(409, {"error": "a render is already running"})
                    _render = True
                    _render_job_id = job["id"]
                    _cancelled.discard(job["id"])
                try:
                    samples = min(64, max(4, int(body.get("samples") or 16)))
                    seconds = float(body.get("seconds") or 0)
                    res = _still_res(job, body)
                except (TypeError, ValueError) as ex:
                    _release_render()
                    return self._json(400, {"error": str(ex)})
                job["phase"] = "stilling"
                job["progress"] = "queued"
                job["progress_pct"] = 4
                job["error"] = ""
                _save(job)
                current_look = _cast_look(job) or _load_look()
                threading.Thread(target=_look_then_still, args=(job, current_look, seconds, samples, res), daemon=True).start()
                return self._json(202, _public(job))
            return self._json(200, _public(job))
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "titles":
            return self._job_json(parts[2], _set_titles, "the titles")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "captions":
            return self._job_json(parts[2], _post_captions, "the captions")
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "punch":
            job = self._job(parts[2])
            if not job:
                self._discard_body()
                return self._json(404, {"error": "no such job"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self._discard_body()
                return self._json(400, {"error": "send the punch time as JSON"})
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                return self._json(400, {"error": "the punch time was not valid JSON"})
            with _lock:
                if job.get("phase") != "analyzed" or _render is not None:
                    return self._json(409, {"error": "wait until the current step finishes"})
                try:
                    _punch_at(job, body.get("seconds") if isinstance(body, dict) else None)
                except ValueError as ex:
                    return self._json(400, {"error": str(ex)})
                except (RuntimeError, OSError) as ex:
                    return self._json(500, {"error": str(ex)})
            return self._json(200, _public(job))
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "cancel":
            job = self._job(parts[2])
            self._discard_body()
            if not job:
                return self._json(404, {"error": "no such job"})
            if job.get("phase") not in ("stilling", "previewing", "exporting") or not _cancel_render(job):
                return self._json(409, {"error": "nothing is rendering for this project"})
            for _ in range(30):                 # the render thread tidies up as soon as the process is gone
                if job.get("phase") not in ("stilling", "previewing", "exporting"):
                    break
                time.sleep(0.1)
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
                _render_job_id = job["id"]
                _cancelled.discard(job["id"])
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
                    res = _still_res(job, body)
                    if body.get("res") in EXPORT_RES or body.get("aspect") in PREVIEW_RES:
                        job["aspect"] = _aspect_of(res)
                elif kind == "preview":
                    aspect = _job_aspect(job, body)
                    res, samples, chunk = PREVIEW_RES[aspect], 4, 48
                    if body.get("aspect") in PREVIEW_RES:
                        job["aspect"] = aspect
                    max_seconds = float(body.get("seconds") or 8)
                    cycles = False
                else:
                    res = body.get("res") if body.get("res") in EXPORT_RES else EXPORT_DEFAULT[_job_aspect(job, body)]
                    job["format_res"] = res
                    job["aspect"] = ASPECT_OF[res]
                    samples = int(body.get("samples") or 8)
                    samples = min(64, max(4, samples))
                    if _render_opts(job)["fast"] and not bool(body.get("cycles")):
                        samples = min(16, max(8, samples))      # fast Eevee: 8-16 samples
                    chunk = 120
                    max_seconds = float(body.get("seconds") or 0)
                    cycles = bool(body.get("cycles"))
            except (TypeError, ValueError) as ex:
                _release_render()
                return self._json(400, {"error": str(ex)})
            job["phase"] = "exporting" if kind == "export" else "previewing" if kind == "preview" else "stilling"
            job["progress"] = "queued"
            job["progress_pct"] = 4
            job["chunks_done"] = 0
            job["chunks_total"] = 0
            job["error"] = ""
            _save(job)
            if kind == "look":
                threading.Thread(target=_look_then_still, args=(job, look, seconds, samples, res), daemon=True).start()
            elif kind == "still":
                threading.Thread(target=_render_still, args=(job, seconds, samples, False, res), daemon=True).start()
            else:
                threading.Thread(target=_render_job, args=(job, kind, res, samples, max_seconds, cycles, chunk), daemon=True).start()
            return self._json(202, _public(job))
        self._json(404, {"error": "not found"})

    def _background_upload(self, job):
        """POST /api/jobs/<id>/background as multipart: one .fbx backdrop file."""
        ctype = self.headers.get("Content-Type") or ""
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size > MAX_BG_BYTES:
            self.close_connection = True
            return self._json(413, {"error": "that upload is larger than 400 MB"})
        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={
            "REQUEST_METHOD": "POST", "CONTENT_TYPE": ctype, "CONTENT_LENGTH": str(size)})
        items = [f for f in (form.list or []) if getattr(f, "filename", None) and getattr(f, "file", None)]
        fbx = [f for f in items if f.filename.lower().endswith(".fbx")]
        if len(fbx) != 1:
            return self._json(400, {"error": "choose one .fbx file for the background"})
        folder = _bg_dir(job)
        for name in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
        display = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(fbx[0].filename))[:80]
        if not display.lower().endswith(".fbx"):
            display += ".fbx"
        dest = os.path.join(folder, display)
        try:
            with open(dest, "wb") as fh:
                shutil.copyfileobj(fbx[0].file, fh)
        except OSError as ex:
            return self._json(500, {"error": f"could not store the background: {ex}"})
        bg = _background(job)
        bg["fbx_name"] = display
        bg["hide_studio"] = True
        job["background"] = _clamp_background(bg)
        job["background_rev"] = time.time()
        _save(job)
        return self._json(200, _public(job))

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
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "background":
            job = self._job(parts[2])
            if not job:
                return self._json(404, {"error": "no such job"})
            folder = _bg_dir(job)
            for name in os.listdir(folder):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
            bg = _background(job)
            bg["fbx_name"] = ""
            bg["hide_studio"] = False
            job["background"] = _clamp_background(bg)
            job["background_rev"] = time.time()
            _save(job)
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
            return self._json(400, {"error": "upload both hosts' audio"})
        title = " ".join(str(form.getvalue("title") or "").split())[:60]
        host_names = {
            "Jotha": _clean_host_name(
                form.getvalue("jotha_host"),
                _stem_host_name(jotha.filename, DEFAULT_HOST_NAMES["Jotha"])),
            "Hez": _clean_host_name(
                form.getvalue("hez_host"),
                _stem_host_name(hez.filename, DEFAULT_HOST_NAMES["Hez"])),
        }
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
            "host_names": host_names,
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
