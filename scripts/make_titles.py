#!/usr/bin/env python3
"""Write an ASS subtitle file with intro/outro titles, host lower-thirds and caption cues.

  python scripts/make_titles.py --out work/ep/titles.ass --res 1920x1080 --fps 24 --frames 14400 \
      --intro "CapLanthe Podcast" --outro "Thanks for watching" --lower-thirds 1 \
      --hosts '{"Jotha":"Jotha Perera","Hez":"Hez Silva"}' \
      --shots work/ep/shots.json --captions work/ep/captions.json

Or pass the same keys as one JSON object on stdin (keys: out, res, fps, frames, intro, outro, lower_thirds,
hosts, shots, captions; `shots`/`captions` may be a file path or the inline list):

  echo {"out":"t.ass","res":"1280x720","fps":24,"frames":240,"intro":"Hi"} | python scripts/make_titles.py --stdin

Inputs
  --shots     JSON file: {"shots": [...]} or a bare list. Each shot has frame numbers "start"/"end" and optionally
              "subject" (camera subject) and/or "holder" (the host holding the floor). A lower-third is shown for
              the host named by `subject` when that is a known host (Jotha/Hez or a key of --hosts), otherwise by
              `holder`. If neither is present the host is taken from the camera name ("CamCU_Hez" -> Hez).
              Consecutive shots on the same host are merged; the lower-third shows for the first 4 s of each run,
              or for the whole run when a shot in it has "hold": true.
  --captions  JSON file: list of {"t0": sec, "t1": sec, "text": "..."}.
Text is ASS-escaped (override braces, backslashes, newlines). Burn it in with run_episode.py --titles."""
import argparse, json, os, sys

HOSTS_DEFAULT = {"Jotha": "Jotha", "Hez": "Hez"}
INTRO_S = 3.0
OUTRO_S = 3.0
LT_S = 4.0


def esc(text):
    """Escape user text for an ASS Dialogue Text field."""
    t = "".join(ch for ch in str(text) if ch in "\n\t" or ord(ch) >= 32)
    out = []
    i = 0
    while i < len(t):
        ch = t[i]
        if ch == "\\":
            out.append("\\")
            nxt = t[i + 1] if i + 1 < len(t) else ""
            if nxt in ("N", "n", "h", ""):
                out.append("\u200b")        # keep \N / \n / \h from turning into line breaks / spaces
        elif ch == "{":
            out.append("\\{")
        elif ch == "}":
            out.append("\\}")
        elif ch == "\n":
            out.append("\\N")
        elif ch == "\t":
            out.append(" ")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def ts(sec):
    """Seconds -> ASS time H:MM:SS.cc"""
    cs = max(0, int(round(float(sec) * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def load_json(v):
    """v is a path, an inline JSON string, or already-parsed data."""
    if v is None or v == "":
        return None
    if not isinstance(v, str):
        return v
    s = v.strip()
    if s[:1] in "[{":
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            # Windows PowerShell strips the inner quotes of native-command args: {Jotha:Name,Hez:Name}
            body = s.strip("{} ")
            if s[:1] == "{" and body and not body.startswith("["):
                d = {}
                for part in body.split(","):
                    k, sep, val = part.replace("=", ":", 1).partition(":")
                    if not sep:
                        raise
                    d[k.strip().strip("'\"")] = val.strip().strip("'\"")
                return d
            raise
    with open(v, encoding="utf-8") as fh:
        return json.load(fh)


def shot_list(data):
    if data is None:
        return []
    if isinstance(data, dict):
        data = data.get("shots", [])
    return list(data)


def shot_host(shot, hosts):
    """Host key (as in `hosts`) for this shot, or None."""
    known = {k.lower(): k for k in hosts}
    for key in ("subject", "holder"):
        v = shot.get(key)
        if v and str(v).lower() in known:
            return known[str(v).lower()]
    cam = str(shot.get("cam") or "")
    tail = cam.split("_")[-1].lower()
    return known.get(tail)


def lower_third_cues(shots, hosts, fps, dur):
    """[(t0, t1, host)] - runs of consecutive shots on one host."""
    runs = []
    for s in sorted(shots, key=lambda x: int(x.get("start", 0))):
        host = shot_host(s, hosts)
        if host is None:
            continue
        s0, e0 = int(s["start"]) / fps, int(s["end"]) / fps
        hold = bool(s.get("hold"))
        if runs and runs[-1]["host"] == host and s0 - runs[-1]["end"] < 0.05:
            runs[-1]["end"] = e0
            runs[-1]["hold"] = runs[-1]["hold"] or hold
        else:
            runs.append({"host": host, "start": s0, "end": e0, "hold": hold})
    cues = []
    for r in runs:
        t1 = r["end"] if r["hold"] else min(r["end"], r["start"] + LT_S)
        t0 = r["start"]
        if t0 >= dur:
            continue
        cues.append((t0, min(t1, dur), r["host"]))
    return cues


def build(out, res, fps, frames, intro="", outro="", lower_thirds=False, hosts=None, shots=None, captions=None):
    W, H = (int(x) for x in res.lower().split("x"))
    dur = frames / fps
    hosts = dict(HOSTS_DEFAULT) if not hosts else dict(hosts)
    u = min(W, H)                                   # sizes follow the short side so portrait/square stay readable
    f_intro, f_cap, f_lt = round(u * 0.075), round(u * 0.040), round(u * 0.045)
    mx = round(W * 0.05)
    lines = [
        "[Script Info]", "; Generated by make_titles.py", "ScriptType: v4.00+",
        f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Title,Arial,{f_intro},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{max(2, round(u * 0.004))},"
        f"{max(1, round(u * 0.002))},5,{mx},{mx},0,1",
        f"Style: LowerThird,Arial,{f_lt},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{max(2, round(u * 0.003))},"
        f"{max(1, round(u * 0.002))},1,{mx},{mx},{round(H * 0.16)},1",
        f"Style: Caption,Arial,{f_cap},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,{max(2, round(u * 0.003))},"
        f"{max(1, round(u * 0.002))},2,{round(W * 0.08)},{round(W * 0.08)},{round(H * 0.06)},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def dlg(t0, t1, style, text, layer=0):
        if t1 <= t0:
            return
        lines.append(f"Dialogue: {layer},{ts(t0)},{ts(t1)},{style},,0,0,0,,{text}")

    intro_end = min(INTRO_S, dur / 2)
    outro_start = max(dur - OUTRO_S, dur / 2)
    if intro and intro.strip():
        dlg(0, intro_end, "Title", "{\\fad(300,300)}" + esc(intro), 2)
    if outro and outro.strip():
        dlg(outro_start, dur, "Title", "{\\fad(300,300)}" + esc(outro), 2)
    if lower_thirds:
        for t0, t1, host in lower_third_cues(shots or [], hosts, fps, dur):
            if intro and t0 < intro_end:
                t0 = intro_end                      # keep the intro title clear
            if outro and t1 > outro_start:
                t1 = outro_start
            dlg(t0, t1, "LowerThird", "{\\fad(250,250)}" + esc(hosts[host]), 1)
    for c in captions or []:
        text = c.get("text", "")
        if text and str(text).strip():
            dlg(float(c["t0"]), min(float(c["t1"]), dur), "Caption", esc(text), 0)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stdin", action="store_true", help="read options as one JSON object from stdin")
    ap.add_argument("--out"); ap.add_argument("--res"); ap.add_argument("--fps", type=float); ap.add_argument("--frames", type=int)
    ap.add_argument("--intro"); ap.add_argument("--outro"); ap.add_argument("--lower-thirds", default=None)
    ap.add_argument("--hosts", help='JSON, e.g. \'{"Jotha":"Name","Hez":"Name"}\'')
    ap.add_argument("--shots", help="shots/edl JSON file with start/end frames and subject/holder")
    ap.add_argument("--captions", help="JSON file: list of {t0,t1,text} in seconds")
    a = ap.parse_args()
    cfg = {}
    if a.stdin or (not sys.stdin.isatty() and a.out is None):
        raw = sys.stdin.read().strip()
        if raw:
            cfg = json.loads(raw)
    def pick(cli, key, default=None):
        return cli if cli is not None else cfg.get(key, default)
    out = pick(a.out, "out"); res = pick(a.res, "res", "1920x1080")
    fps = float(pick(a.fps, "fps", 24)); frames = pick(a.frames, "frames")
    if not out or frames is None:
        ap.error("--out and --frames are required (via args or stdin JSON)")
    lt = pick(a.lower_thirds, "lower_thirds", 0)
    lt = str(lt).lower() in ("1", "true", "yes", "on")
    hosts = pick(a.hosts, "hosts"); hosts = load_json(hosts) if hosts else None
    shots = shot_list(load_json(pick(a.shots, "shots")))
    captions = load_json(pick(a.captions, "captions")) or []
    build(out, str(res), fps, int(frames), pick(a.intro, "intro", "") or "", pick(a.outro, "outro", "") or "", lt, hosts, shots, captions)
    print(f"titles written: {out}")


if __name__ == "__main__":
    main()
