import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { api, clock, shotAt } from "./api";
import { Home, projectTitle } from "./Home";
import { Icon } from "./icons";
import type { PlayerRef } from "@remotion/player";
import { PreviewPlayer } from "./PreviewPlayer";
import { CAM_MIME, insertShot, patchShot, removeShot, toEdits, toSegs, toShots, type Seg } from "./shotEdit";
import { StillViewer } from "./StillViewer";
import { ShotGuide } from "./ShotGuide";
import { cutStyles, describeCam, palette } from "./shots";
import { Timeline } from "./Timeline";
import { Characters } from "./Characters";
import { busyPhase, type Host, type Job, type Look, type Preset } from "./types";

const DOCK_MIN = 190;
const DOCK_DEFAULT = 236;
const emptyLook: Look = { key: 420, graze: 2400, sides: 700, amber: 700, exposure: 0 };

async function decode(url: string) {
  const ctx = new AudioContext();
  const buf = await ctx.decodeAudioData(await (await fetch(url)).arrayBuffer());
  await ctx.close();
  return buf.getChannelData(0).slice();
}

export function App() {
  const [health, setHealth] = useState("checking the local tools…");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [look, setLook] = useState<Look>(emptyLook);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [activePreset, setActivePreset] = useState("");
  const [selected, setSelected] = useState(-1);
  const [dragCam, setDragCam] = useState<string | null>(null);
  const [newMove, setNewMove] = useState("static");
  const [peaks, setPeaks] = useState<{ jotha: Float32Array | null; hez: Float32Array | null }>({ jotha: null, hez: null });
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [reading, setReading] = useState(false);
  const [panel, setPanel] = useState<"look" | "output" | "shots">("look");
  const [monitor, setMonitor] = useState<"still" | "preview">("still");
  const [previewSeconds, setPreviewSeconds] = useState(8);
  const [exportRes, setExportRes] = useState("1280x720");
  const [exportSamples, setExportSamples] = useState(8);
  const [exportSeconds, setExportSeconds] = useState(0);
  const [cycles, setCycles] = useState(false);
  const jAudio = useRef(new Audio());
  const hAudio = useRef(new Audio());
  const playingRef = useRef(false);
  const past = useRef<{ shots: Job["shots"]; edited: boolean; style: string }[]>([]);
  const future = useRef<{ shots: Job["shots"]; edited: boolean; style: string }[]>([]);
  const [cutting, setCutting] = useState(false);
  const [, setHistoryTick] = useState(0);
  const playerRef = useRef<PlayerRef | null>(null);
  const fpsRef = useRef(24);
  const [dockH, setDockH] = useState(() => {
    const saved = Number(localStorage.getItem("podcast3d.dockH"));
    return Number.isFinite(saved) && saved >= DOCK_MIN ? saved : DOCK_DEFAULT;
  });
  const [dockDrag, setDockDrag] = useState(false);
  const previewOn = useRef(false);
  const saveSeq = useRef(0);
  const saveChain = useRef<Promise<unknown>>(Promise.resolve());

  useEffect(() => {
    api.health().then((h) => {
      const bits = [h.blender ? "Blender ready" : "Blender not found", h.ffmpeg ? "ffmpeg ready" : "ffmpeg not found"];
      if (h.busy) bits.push("a render is running");
      setHealth(bits.join(" · "));
    }).catch(() => setHealth("the desk server is not responding"));
    api.jobs().then(setJobs).catch(() => setJobs([]));
    api.presets().then(setPresets).catch(() => setPresets([]));
    const id = new URLSearchParams(location.search).get("job");
    if (id) api.job(id).then(open).catch(() => undefined);
    else api.look().then(setLook).catch(() => undefined);
  }, []);

  useEffect(() => {
    let frame = 0;
    const tick = () => {
      const player = playerRef.current;
      if (previewOn.current) {
        if (player) {
          setTime(player.getCurrentFrame() / fpsRef.current);
          const running = player.isPlaying();
          if (running !== playingRef.current) {
            playingRef.current = running;
            setPlaying(running);
          }
        }
      } else {
        const t = jAudio.current.currentTime || hAudio.current.currentTime || 0;
        setTime(t);
        if (playingRef.current && jAudio.current.paused && hAudio.current.paused) {
          playingRef.current = false;
          setPlaying(false);
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    if (!job || !busyPhase(job.phase)) return;
    const poll = window.setInterval(() => {
      api.job(job.id).then((next) => {
        setJob(next);
        if (!busyPhase(next.phase)) {
          setNote(next.error ? "" : next.progress || "ready");
          setErr(next.error || "");
          api.health().then((h) => setHealth((h.blender ? "Blender ready" : "Blender not found") + " · " + (h.ffmpeg ? "ffmpeg ready" : "ffmpeg not found")));
          api.jobs().then(setJobs).catch(() => undefined);
        }
      }).catch(() => undefined);
    }, 800);
    return () => window.clearInterval(poll);
  }, [job?.id, job?.phase]);

  async function open(next: Job) {
    setJob(next);
    clearHistory();
    // A project with its own characters keeps its own studio look; the others share the desk look.
    if (next.look) setLook(next.look);
    else api.look().then(setLook).catch(() => undefined);
    setSelected(-1);
    setErr(next.error || "");
    setNote(next.jotha_name + "  +  " + next.hez_name);
    setTime(0);
    jAudio.current.src = "/api/jobs/" + next.id + "/audio/jotha";
    hAudio.current.src = "/api/jobs/" + next.id + "/audio/hez";
    jAudio.current.currentTime = 0;
    hAudio.current.currentTime = 0;
    history.replaceState(null, "", "/?job=" + next.id);
    try {
      const [j, h] = await Promise.all([
        decode("/api/jobs/" + next.id + "/audio/jotha"),
        decode("/api/jobs/" + next.id + "/audio/hez"),
      ]);
      setPeaks({ jotha: j, hez: h });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "the waveform could not be drawn");
    }
  }

  async function createProject(title: string, jotha: File, hez: File) {
    setNote("");
    setErr("");
    setReading(true);
    try {
      const next = await api.create(title, jotha, hez);
      await open(next);
      setJobs(await api.jobs());
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not read the tracks");
    } finally {
      setReading(false);
    }
  }

  function closeProject() {
    jAudio.current.pause();
    hAudio.current.pause();
    playingRef.current = false;
    setPlaying(false);
    setJob(null);
    clearHistory();
    setSelected(-1);
    setMonitor("still");
    setPeaks({ jotha: null, hez: null });
    setNote("");
    setErr("");
    history.replaceState(null, "", "/");
    api.jobs().then(setJobs).catch(() => undefined);
  }

  // Every shot edit shows at once, then the server confirms it. Saves run in order so a quick
  // second edit never lands before the first.
  function persist(id: string, task: () => Promise<Job>) {
    const ticket = ++saveSeq.current;
    saveChain.current = saveChain.current
      .then(task)
      .then((next) => {
        if (ticket === saveSeq.current) setJob((cur) => (cur && cur.id === id ? next : cur));
      })
      .catch(async (e) => {
        setErr(e instanceof Error ? e.message : "could not save the shots");
        if (ticket !== saveSeq.current) return;
        const fresh = await api.job(id).catch(() => null);
        if (fresh) setJob((cur) => (cur && cur.id === id ? fresh : cur));
      });
  }

  // Undo and redo step through the shot lists as they stood before and after each change.
  function clearHistory() {
    past.current = [];
    future.current = [];
    setHistoryTick((n) => n + 1);
  }

  function remember(from: Job) {
    past.current = [...past.current.slice(-99), { shots: from.shots, edited: from.shots_edited, style: from.shot_style || "" }];
    future.current = [];
    setHistoryTick((n) => n + 1);
  }

  function commitShots(segs: Seg[], pick: number, message: string, record = true) {
    if (!job || busyPhase(job.phase)) return;
    const id = job.id;
    if (record) remember(job);
    setJob((cur) => (cur && cur.id === id ? { ...cur, shots: toShots(segs), shots_edited: true, shot_style: "" } : cur));
    setSelected(pick);
    setErr("");
    setNote(message);
    persist(id, () => api.saveShots(id, toEdits(segs)));
  }

  function stepHistory(dir: "undo" | "redo") {
    if (!job || busyPhase(job.phase)) return;
    const from = dir === "undo" ? past : future;
    const to = dir === "undo" ? future : past;
    const snap = from.current.pop();
    if (!snap) return;
    to.current.push({ shots: job.shots, edited: job.shots_edited, style: job.shot_style || "" });
    setHistoryTick((n) => n + 1);
    const message = dir === "undo" ? "Undid the last shot change." : "Redid the shot change.";
    if (snap.style) {
      applyStyle(snap.style, false);
      return;
    }
    if (snap.edited) {
      commitShots(toSegs(snap.shots), -1, message, false);
      return;
    }
    const id = job.id;
    setJob((cur) => (cur && cur.id === id ? { ...cur, shots: snap.shots, shots_edited: false } : cur));
    setSelected(-1);
    setErr("");
    setNote(message);
    persist(id, () => api.resetShots(id));
  }

  function addShot(cam: string, at: number) {
    if (!job) return;
    const next = insertShot(toSegs(job.shots), cam, newMove, at, job.seconds);
    commitShots(next.segs, next.index, "Added " + describeCam(cam).title + " at " + next.segs[next.index].t0.toFixed(1) + "s.");
    setPanel("shots");
  }

  function patchSelected(patch: { cam?: string; move?: string }) {
    if (!job || selected < 0) return;
    commitShots(patchShot(toSegs(job.shots), selected, patch), selected, patch.cam ? "Camera is now " + describeCam(patch.cam).title + "." : "Move is now " + patch.move + ".");
  }

  function deleteSelected() {
    if (!job || selected < 0 || job.shots.length < 2) return;
    const next = removeShot(toSegs(job.shots), selected, job.seconds);
    commitShots(next.segs, -1, "Removed the shot. The one next to it fills the gap.");
  }

  async function resetShots() {
    if (!job || busyPhase(job.phase)) return;
    const id = job.id;
    if (job.shots_edited) remember(job);
    setErr("");
    setSelected(-1);
    setNote("Back to the auto cut.");
    persist(id, () => api.resetShots(id));
  }

  function applyStyle(style: string, record = true) {
    if (!job || busyPhase(job.phase) || cutting) return;
    const name = cutStyles.find((row) => row.id === style)?.name || style;
    const id = job.id;
    if (record) remember(job);
    setSelected(-1);
    setErr("");
    setNote("Recutting as " + name + "…");
    setCutting(true);
    persist(id, () =>
      api.applyStyle(id, style).then((next) => {
        setCutting(false);
        setNote(name + " · " + next.shots.length + " shots.");
        return next;
      }).catch((e) => {
        setCutting(false);
        throw e;
      }),
    );
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (!job || e.defaultPrevented || e.altKey) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && (k === "z" || k === "y")) {
        e.preventDefault();
        stepHistory(k === "y" || e.shiftKey ? "redo" : "undo");
        return;
      }
      if (e.ctrlKey || e.metaKey) return;
      if (e.key === " " && tag !== "BUTTON") {          // a focused button keeps Space for itself
        e.preventDefault();
        void togglePlay();
        return;
      }
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {   // one frame, or a second with Shift
        e.preventDefault();
        const step = e.shiftKey ? 1 : 1 / (job.fps || 24);
        seek(Math.min(job.seconds, Math.max(0, time + (e.key === "ArrowLeft" ? -step : step))));
        return;
      }
      if (e.key !== "Delete" && e.key !== "Backspace") return;
      if (selected < 0) return;
      e.preventDefault();
      deleteSelected();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  useEffect(() => {
    localStorage.setItem("podcast3d.dockH", String(Math.round(dockH)));
  }, [dockH]);

  // The grip on the timeline's top edge resizes the whole panel; the lanes grow and shrink with it.
  function dragDock(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.preventDefault();
    const y0 = e.clientY;
    const h0 = dockH;
    const limit = (v: number) => Math.round(Math.min(Math.max(v, DOCK_MIN), window.innerHeight * 0.62));
    setDockDrag(true);
    const move = (ev: PointerEvent) => setDockH(limit(h0 + (y0 - ev.clientY)));
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      setDockDrag(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }

  function seek(t: number) {
    const limitJ = Number.isFinite(jAudio.current.duration) ? jAudio.current.duration : t;
    const limitH = Number.isFinite(hAudio.current.duration) ? hAudio.current.duration : t;
    jAudio.current.currentTime = Math.min(t, limitJ);
    hAudio.current.currentTime = Math.min(t, limitH);
    const player = playerRef.current;
    if (previewOn.current && player) player.seekTo(Math.max(0, Math.round(t * fpsRef.current)));
    setTime(t);
  }

  async function togglePlay() {
    if (!job) return;
    const player = playerRef.current;
    if (previewOn.current) {
      if (player) player.toggle();
      return;
    }
    if (playingRef.current) {
      jAudio.current.pause();
      hAudio.current.pause();
      playingRef.current = false;
      setPlaying(false);
      return;
    }
    try {
      await Promise.all([jAudio.current.play(), hAudio.current.play()]);
      playingRef.current = true;
      setPlaying(true);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "the browser blocked playback");
    }
  }

  function editLook(patch: Partial<Look>) {
    setLook((current) => ({ ...current, ...patch }));
    setActivePreset("");
  }

  function loadPreset(row: Preset) {
    setLook({ key: row.key, graze: row.graze, sides: row.sides, amber: row.amber, exposure: row.exposure });
    setPresetName(row.name);
    setActivePreset(row.id);
    setErr("");
    setNote(row.name + " is on the sliders. Apply look and render to put it on the scene.");
  }

  async function savePreset() {
    const name = presetName.trim();
    if (!name) return;
    setErr("");
    try {
      const rows = await api.savePreset(name, look);
      setPresets(rows);
      const saved = rows.find((row) => row.name.toLowerCase() === name.toLowerCase());
      setActivePreset(saved?.id || "");
      setNote("Saved " + name + ".");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not save the preset");
    }
  }

  async function renameCut(row: Job, draft: string) {
    const title = draft.trim();
    if (!title) return false;
    setErr("");
    try {
      const next = await api.renameJob(row.id, title);
      setJobs((rows) => rows.map((item) => (item.id === next.id ? { ...item, title: next.title } : item)));
      setJob((cur) => (cur && cur.id === next.id ? { ...cur, title: next.title } : cur));
      return true;
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not rename the project");
      return false;
    }
  }

  async function removeCut(row: Job) {
    setErr("");
    try {
      await api.deleteJob(row.id);
      setJobs((rows) => rows.filter((item) => item.id !== row.id));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not remove the project");
    }
  }

  async function removePreset(row: Preset) {
    setErr("");
    try {
      setPresets(await api.deletePreset(row.id));
      if (activePreset === row.id) setActivePreset("");
      setNote("Removed " + row.name + ".");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not remove the preset");
    }
  }

  async function changeCharacter(host: Host, files: File[]) {
    if (!job) return;
    const fbx = files.filter((f) => /\.fbx$/i.test(f.name));
    if (fbx.length !== 1 || files.some((f) => !/\.(fbx|png)$/i.test(f.name))) {
      setErr("Choose one .fbx file for " + host + ". PNG textures are optional.");
      return;
    }
    setErr("");
    setNote("Sending the " + host + " model…");
    try {
      const next = await api.setCharacter(job.id, host, files);
      setJob(next);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not change the character");
    }
  }

  async function useStandard(host: Host) {
    if (!job) return;
    setErr("");
    setNote("Putting the standard " + host + " back…");
    try {
      const next = await api.resetCharacter(job.id, host);
      setJob(next);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not change the character");
    }
  }

  async function run(action: () => Promise<Job>, message: string) {
    if (!job) return;
    setNote(message);
    setErr("");
    try {
      const next = await action();
      setJob({ ...next, phase: next.phase === "analyzed" ? "stilling" : next.phase });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not start");
    }
  }

  const busy = job ? busyPhase(job.phase) : false;
  const here = job ? shotAt(job, time) : "";
  const status = deskStatus(job, reading);

  const showPreview = monitor === "preview" && !!job?.preview_ready;
  fpsRef.current = job?.fps || 24;

  useEffect(() => {
    previewOn.current = showPreview;
    if (showPreview) {
      jAudio.current.pause();
      hAudio.current.pause();
      playingRef.current = false;
      setPlaying(false);   // the player starts at this time (startAt)
    } else {
      jAudio.current.currentTime = Math.min(time, Number.isFinite(jAudio.current.duration) ? jAudio.current.duration : time);
      hAudio.current.currentTime = Math.min(time, Number.isFinite(hAudio.current.duration) ? hAudio.current.duration : time);
    }
    // Only the monitor switch hands the clock over; time is read once at that moment.
  }, [showPreview, job?.id]);

  return (
    <div className={"app" + (job ? "" : " home-mode")} style={{ "--dock": dockH + "px" } as CSSProperties}>
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true"><Icon name="cube" size={16} /></span>
          <div>
            <p className="mark">Podcast3D</p>
            <h1>{job ? projectTitle(job) : "Studio"}</h1>
          </div>
        </div>
        <Status status={status} />
        <div className="top-actions">
          {job && (
            <button type="button" className="with-icon" disabled={busy} onClick={closeProject}>
              <Icon name="grid" size={14} /> Projects
            </button>
          )}
          <p className={"health" + (/ready/i.test(health) && !/missing|not/i.test(health) ? " ok" : "")}>{health}</p>
        </div>
      </header>

    {!job ? (
      <Home
        jobs={jobs}
        reading={reading}
        err={err}
        onOpen={(row) => void open(row)}
        onCreate={(title, jotha, hez) => void createProject(title, jotha, hez)}
        onRename={renameCut}
        onRemove={removeCut}
      />
    ) : (
    <>
      <div className="workspace">
        <aside className="library">
          <h2>Tracks</h2>
          <div className="track-card jotha">
            <span><Icon name="mic" size={13} /> Jotha</span>
            <strong>{job.jotha_name}</strong>
          </div>
          <div className="track-card hez">
            <span><Icon name="mic" size={13} /> Hez</span>
            <strong>{job.hez_name}</strong>
          </div>
          <Characters job={job} busy={busy} onPick={(host, files) => void changeCharacter(host, files)} onReset={(host) => void useStandard(host)} />
          <h2>Shots</h2>
          <p className="hint">A style recuts the whole episode. Drag a camera onto the Cut row, or click one to add it at the playhead.</p>
          <div className="cut-styles" role="group" aria-label="Automatic cut styles">
            {cutStyles.map((row) => {
              const on = job.shot_style === row.id;
              return (
                <button key={row.id} type="button" className={"cut-style" + (on ? " on" : "")} disabled={busy || cutting} onClick={() => { if (!on) applyStyle(row.id); }}>
                  <b>{row.name}</b>
                  <small>{row.blurb}</small>
                </button>
              );
            })}
          </div>
          <div className="segmented fill" role="group" aria-label="Move for new shots">
            {["static", "push", "drift"].map((m) => (
              <button key={m} type="button" className={"seg " + (newMove === m ? "on" : "")} onClick={() => setNewMove(m)}>
                {m[0].toUpperCase() + m.slice(1)}
              </button>
            ))}
          </div>
          {palette.map((group) => (
            <div key={group.label} className="palette-group">
              <h3>{group.label}</h3>
              <div className="palette">
                {group.items.map((item) => (
                  <div
                    key={item.cam}
                    role="button"
                    tabIndex={busy ? -1 : 0}
                    aria-disabled={busy}
                    draggable={!busy}
                    data-cam={item.cam}
                    className={"cam-chip " + (item.cam.endsWith("_Jotha") ? "jotha" : item.cam.endsWith("_Hez") ? "hez" : "both") + (dragCam === item.cam ? " dragging" : "")}
                    title={describeCam(item.cam).title}
                    onDragStart={(e) => {
                      e.dataTransfer.setData(CAM_MIME, item.cam);
                      e.dataTransfer.setData("text/plain", item.cam);
                      e.dataTransfer.effectAllowed = "copy";
                      setDragCam(item.cam);
                    }}
                    onDragEnd={() => setDragCam(null)}
                    onClick={() => { if (!busy) addShot(item.cam, time); }}
                    onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !busy) { e.preventDefault(); addShot(item.cam, time); } }}
                  >
                    <b>{item.name}</b>
                    <small>{item.sub}</small>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </aside>

        <section className="monitor">
          <div className="monitor-bar">
            <div className="segmented" role="group" aria-label="Monitor">
              <button type="button" className={"seg " + (monitor === "still" ? "on" : "")} onClick={() => setMonitor("still")}><Icon name="image" size={14} /> Still</button>
              <button type="button" className={"seg " + (monitor === "preview" ? "on" : "")} disabled={!job?.preview_ready} onClick={() => setMonitor("preview")}><Icon name="film" size={14} /> Preview</button>
            </div>
            <span className="monitor-meta">{clock(time) + (here ? " · " + here : "")}</span>
            {job.preview_stale && monitor === "preview" && <span className="stale">Shots or characters changed after this preview</span>}
            <button type="button" className="primary with-icon" disabled={!job || busy} onClick={() => job && run(() => api.still(job.id, time), "Rendering this frame…")}>
              <Icon name="camera" size={14} />
              {busy && job?.phase === "stilling" ? "Rendering…" : "Render frame"}
            </button>
          </div>
          <div className="viewer">
            {!job && <p className="empty-stage">Drop both tracks, or open a recent cut.</p>}
            {job && showPreview && (
              <PreviewPlayer key={job.id} playerRef={playerRef} fps={job.fps || 24} startAt={time} src={"/api/jobs/" + job.id + "/file/preview"} />
            )}
            {job && !showPreview && job.still_ready && (
              <StillViewer key={job.id} src={"/api/jobs/" + job.id + "/file/still?v=" + (job.still_rev || 1)} />
            )}
            {job && !showPreview && !job.still_ready && <p className="still-empty">Scrub the timeline, then render this frame.</p>}
          </div>
        </section>

        <aside className="inspector">
          <div className="tabs">
            <button type="button" className={panel === "look" ? "on" : ""} onClick={() => setPanel("look")}><Icon name="sun" size={14} /> Look</button>
            <button type="button" className={panel === "output" ? "on" : ""} onClick={() => setPanel("output")}><Icon name="export" size={14} /> Output</button>
            <button type="button" className={panel === "shots" ? "on" : ""} onClick={() => setPanel("shots")}><Icon name="grid" size={14} /> Shots</button>
          </div>
          {panel === "look" && (
            <div className="panel">
              <section className="group">
                <h2>Studio look</h2>
                <p>These lights stay on the scene. Apply them to render the playhead.</p>
                <div className="sliders">
                  <Slider label="Key" hint="Faces and table" min={0} max={800} step={10} value={look.key} onChange={(key) => editLook({ key })} />
                  <Slider label="Wall graze" hint="Teal down the slats" min={0} max={4000} step={50} value={look.graze} onChange={(graze) => editLook({ graze })} />
                  <Slider label="Side pools" hint="Left and right wall" min={0} max={1600} step={20} value={look.sides} onChange={(sides) => editLook({ sides })} />
                  <Slider label="Floor amber" hint="Under the desk" min={0} max={1600} step={20} value={look.amber} onChange={(amber) => editLook({ amber })} />
                  <Slider label="Exposure" hint="Whole frame" min={-1.5} max={1.5} step={0.05} value={look.exposure} onChange={(exposure) => editLook({ exposure })} />
                </div>
                <button type="button" className="primary with-icon wide" disabled={!job || busy} onClick={() => job && run(() => api.lookStill(job.id, look, time), "Updating the lights, then rendering this frame…")}>
                  <Icon name="camera" size={14} /> Apply and render
                </button>
              </section>
              <section className="group presets">
                <h2>Presets</h2>
                <div className="preset-save">
                  <input type="text" maxLength={40} placeholder="Preset name" aria-label="Preset name" value={presetName} onChange={(e) => setPresetName(e.target.value)} />
                  <button type="button" className="with-icon" disabled={!presetName.trim()} onClick={savePreset}><Icon name="bookmark" size={14} /> Save</button>
                </div>
                <h3 className="preset-sub">Defaults</h3>
                <ul className="preset-list" aria-label="Default looks">
                  {presets.filter((row) => row.builtin).map((row) => (
                    <li key={row.id} className="chip builtin">
                      <button type="button" className={row.id === activePreset ? "on" : ""} onClick={() => loadPreset(row)}>{row.name}</button>
                    </li>
                  ))}
                </ul>
                <h3 className="preset-sub">Saved</h3>
                {!presets.some((row) => !row.builtin) && <p className="hint">Looks you save show up here.</p>}
                <ul className="preset-list" aria-label="Saved looks">
                  {presets.filter((row) => !row.builtin).map((row) => (
                    <li key={row.id} className="chip">
                      <button type="button" className={row.id === activePreset ? "on" : ""} onClick={() => loadPreset(row)}>{row.name}</button>
                      <button type="button" className="remove" aria-label={"Remove " + row.name} onClick={() => removePreset(row)}><Icon name="close" size={13} /></button>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}
          {panel === "shots" && (
            <ShotGuide job={job} time={time} selected={selected} locked={busy} onPatch={patchSelected} onDelete={deleteSelected} onReset={resetShots} />
          )}
          {panel === "output" && (
            <div className="panel">
              <section className="group">
                <h2>Preview</h2>
                <p>Small Eevee movie, 640×360.</p>
                {job?.preview_stale && <p className="stale-note">Shots or characters changed after this preview. Render it again to see them.</p>}
                <label className="field">
                  <span>Length (seconds)</span>
                  <input type="number" min={2} max={120} value={previewSeconds} onChange={(e) => setPreviewSeconds(Number(e.target.value) || 8)} />
                </label>
                <button type="button" className="with-icon wide" disabled={!job || busy} onClick={() => job && run(() => api.preview(job.id, previewSeconds), "Starting the preview…")}><Icon name="film" size={14} /> Render preview</button>
              </section>
              <section className="group">
                <h2>Export</h2>
                <p>Both tracks mixed. Cycles uses the GPU.</p>
                {job?.export_stale && <p className="stale-note">Shots or characters changed after this export. Export again to include them.</p>}
                <div className="field-row">
                  <label className="field">
                    <span>Size</span>
                    <select value={exportRes} onChange={(e) => setExportRes(e.target.value)}>
                      <option value="960x540">960×540</option>
                      <option value="1280x720">1280×720</option>
                      <option value="1920x1080">1920×1080</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>Samples</span>
                    <input type="number" min={4} max={64} value={exportSamples} onChange={(e) => setExportSamples(Number(e.target.value) || 8)} />
                  </label>
                </div>
                <label className="field">
                  <span>Length (seconds)</span>
                  <input type="number" min={0} max={7200} value={exportSeconds} onChange={(e) => setExportSeconds(Number(e.target.value) || 0)} />
                  <small>0 renders the whole cut.</small>
                </label>
                <label className="check"><input type="checkbox" checked={cycles} onChange={(e) => setCycles(e.target.checked)} /> Render with Cycles</label>
                <button type="button" className="primary with-icon wide" disabled={!job || busy} onClick={() => job && run(() => api.exportJob(job.id, exportRes, exportSamples, exportSeconds, cycles), "Starting the export…")}><Icon name="export" size={14} /> Export</button>
                {job?.export_ready && <a className="button with-icon wide" href={"/api/jobs/" + job.id + "/file/export"} download={"Podcast3D-" + job.id + ".mp4"}><Icon name="download" size={14} /> Download export</a>}
              </section>
              {!!job?.log_tail?.length && (
                <details className="log">
                  <summary>Render log</summary>
                  <pre>{job.log_tail.join("\n")}</pre>
                </details>
              )}
            </div>
          )}
        </aside>
      </div>

      <footer className="dock">
        <div
          className={"dock-grip" + (dockDrag ? " dragging" : "")}
          role="separator"
          aria-orientation="horizontal"
          aria-label="Resize the timeline"
          title="Drag to resize the timeline, double-click to reset"
          tabIndex={0}
          onPointerDown={dragDock}
          onDoubleClick={() => setDockH(DOCK_DEFAULT)}
          onKeyDown={(e) => {
            if (e.key === "ArrowUp") { e.preventDefault(); setDockH((h) => Math.min(Math.round(window.innerHeight * 0.62), h + 24)); }
            else if (e.key === "ArrowDown") { e.preventDefault(); setDockH((h) => Math.max(DOCK_MIN, h - 24)); }
          }}
        />
        <div className="transport">
          <button type="button" className="play-btn" disabled={!job} onClick={togglePlay} aria-label={playing ? "Pause" : "Play"}>
            <Icon name={playing ? "pause" : "play"} size={16} />
          </button>
          <div className="history" role="group" aria-label="Shot history">
            <button type="button" aria-label="Undo" title="Undo (Ctrl+Z)" disabled={!job || busy || !past.current.length} onClick={() => stepHistory("undo")}>
              <Icon name="undo" size={15} />
            </button>
            <button type="button" aria-label="Redo" title="Redo (Ctrl+Shift+Z)" disabled={!job || busy || !future.current.length} onClick={() => stepHistory("redo")}>
              <Icon name="redo" size={15} />
            </button>
          </div>
          <span className="time">{job ? clock(time) + " / " + clock(job.seconds) : "0:00.0"}</span>
          <span className="meta">{job ? job.frames + " frames · " + job.shots.length + " shots" : ""}</span>
          {err ? <span className="err">{err}</span> : note && <span className="note">{note}</span>}
        </div>
        <Timeline
          job={job}
          peaks={peaks}
          time={time}
          onSeek={seek}
          selected={selected}
          onSelect={(i) => { setSelected(i); setPanel("shots"); }}
          onCommit={commitShots}
          dragCam={dragCam}
          newMove={newMove}
          locked={busy}
        />
      </footer>
    </>
    )}
    </div>
  );
}

function deskStatus(job: Job | null, reading: boolean) {
  if (reading) return { kicker: "Reading", label: "Cutting the episode", pct: 18, mode: "run" as const };
  if (!job) return { kicker: "Standby", label: "Waiting for a cut", pct: 0, mode: "idle" as const };
  if (busyPhase(job.phase)) {
    const names: Record<string, string> = { stilling: "Still", previewing: "Preview", exporting: "Export", analyzing: "Reading", casting: "Characters" };
    const pct = typeof job.progress_pct === "number" ? job.progress_pct : 8;
    return { kicker: names[job.phase] || "Rendering", label: job.progress || "Rendering", pct, mode: "run" as const };
  }
  if (job.error) return { kicker: "Failed", label: job.progress || "Render failed", pct: job.progress_pct || 0, mode: "fail" as const };
  if (/ready/i.test(job.progress || "")) return { kicker: "Complete", label: job.progress, pct: 100, mode: "done" as const };
  return { kicker: "Standby", label: job.progress || "Ready", pct: 0, mode: "idle" as const };
}

function Status({ status }: { status: ReturnType<typeof deskStatus> }) {
  const shown = status.mode === "run" ? Math.max(4, status.pct) : status.pct;
  return (
    <section className={"status " + status.mode} aria-live="polite">
      <div className="status-row">
        <span className="kicker">{status.kicker}</span>
        <span className="status-label">{status.label}</span>
        {status.mode !== "idle" && <span className="status-pct">{Math.round(status.mode === "done" ? 100 : status.pct)}%</span>}
      </div>
      <div
        className="track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(shown)}
        aria-valuetext={status.label}
      >
        <div className="fill" style={{ width: shown + "%" }} />
      </div>
    </section>
  );
}

function Slider({ label, hint, min, max, step, value, onChange }: {
  label: string; hint: string; min: number; max: number; step: number; value: number; onChange: (n: number) => void;
}) {
  const pct = ((value - min) / (max - min)) * 100;
  return (
    <label className="slider">
      <span className="slider-head">
        <span>{label}</span>
        <b>{Number.isInteger(step) ? value : value.toFixed(2)}</b>
      </span>
      <small>{hint}</small>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        style={{ "--pct": pct + "%" } as CSSProperties}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}
