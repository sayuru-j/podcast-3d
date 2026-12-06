import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { api, clock, shotAt } from "./api";
import { Home, projectTitle } from "./Home";
import { Icon } from "./icons";
import type { PlayerRef } from "@remotion/player";
import { PreviewPlayer } from "./PreviewPlayer";
import { CAM_MIME, insertShot, patchShot, removeShot, toEdits, toSegs, toShots, type Seg } from "./shotEdit";
import { StillViewer } from "./StillViewer";
import { ShotGuide, type ShotPatch } from "./ShotGuide";
import { cutStyles, describeCam, paletteFor, seatClass } from "./shots";
import { Timeline } from "./Timeline";
import { Characters } from "./Characters";
import { busyPhase, DEFAULT_BACKGROUND, DEFAULT_PERFORMANCE, FALLBACK_BG_PRESETS, hostNamesOf, type Aspect, type Background, type BackgroundPresetInfo, type CaptionCue, type Host, type HostNames, type Job, type Look, type Performance, type Preset, type RenderOptions } from "./types";

const DOCK_MIN = 190;
const DOCK_DEFAULT = 236;
const emptyLook: Look = { key: 420, graze: 2400, sides: 700, amber: 700, exposure: 0, cove: 0, props: 1, cel: 0, mood: 0, mood_sun: "#ffad50", mood_key: "#ed50f3", mood_ink: 0.026, mood_gobo: 1 };

const FORMATS: { id: Aspect; label: string; sizes: string[] }[] = [
  { id: "16x9", label: "16:9", sizes: ["960x540", "1280x720", "1920x1080"] },
  { id: "1x1", label: "1:1", sizes: ["1080x1080"] },
  { id: "9x16", label: "9:16", sizes: ["1080x1920"] },
];
const DEFAULT_SIZE: Record<Aspect, string> = { "16x9": "1280x720", "1x1": "1080x1080", "9x16": "1080x1920" };
const PREVIEW_SIZE: Record<Aspect, string> = { "16x9": "640×360", "1x1": "540×540", "9x16": "360×640" };
const ASPECT_NUM: Record<Aspect, [number, number]> = { "16x9": [16, 9], "1x1": [1, 1], "9x16": [9, 16] };

const aspectOfRes = (res: string): Aspect => FORMATS.find((f) => f.sizes.includes(res))?.id ?? "16x9";

function fmtEta(sec: number) {
  if (sec < 60) return Math.max(1, Math.round(sec)) + "s";
  const m = Math.floor(sec / 60);
  const s = Math.round(sec - m * 60);
  return m + "m " + String(s).padStart(2, "0") + "s";
}

// One cue per line, in the same shapes the desk accepts when pasted back.
function captionsToPaste(cues: CaptionCue[] | undefined) {
  return (cues || []).map((c) => clock(c.t0) + "-" + clock(c.t1) + " " + c.text).join("\n");
}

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
  const [panel, setPanel] = useState<"look" | "perform" | "background" | "output" | "shots">("look");
  const [inspectorOpen, setInspectorOpen] = useState(() => localStorage.getItem("podcast3d.inspector") !== "0");
  const [bg, setBg] = useState<Background>(DEFAULT_BACKGROUND);
  const [bgPresets, setBgPresets] = useState<BackgroundPresetInfo[]>([]);
  const bgList = (() => {
    const byId = new Map(FALLBACK_BG_PRESETS.map((row) => [row.id, row]));
    for (const row of bgPresets) byId.set(row.id, row);
    return [...byId.values()];
  })();
  const bgFileRef = useRef<HTMLInputElement | null>(null);
  function toggleInspector(open?: boolean) {
    setInspectorOpen((cur) => {
      const next = open === undefined ? !cur : open;
      localStorage.setItem("podcast3d.inspector", next ? "1" : "0");
      return next;
    });
  }
  function openInspectorTab(id: "look" | "perform" | "background" | "output" | "shots") {
    setPanel(id);
    if (!inspectorOpen) toggleInspector(true);
  }
  const [aspect, setAspect] = useState<Aspect>("16x9");
  const [perf, setPerf] = useState<Performance>(DEFAULT_PERFORMANCE);
  const perfTimer = useRef<number | undefined>(undefined);
  const [introText, setIntroText] = useState("");
  const [outroText, setOutroText] = useState("");
  const [captionPaste, setCaptionPaste] = useState("");
  const [monitor, setMonitor] = useState<"still" | "preview">("still");
  // Empty string while editing so backspace can clear a digit; clamped on blur / submit.
  const [previewSeconds, setPreviewSeconds] = useState<number | "">(8);
  const [exportRes, setExportRes] = useState("1280x720");
  const [exportSamples, setExportSamples] = useState<number | "">(8);
  const [exportSeconds, setExportSeconds] = useState<number | "">(0);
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
    window.clearTimeout(perfTimer.current);
    setPerf({ ...DEFAULT_PERFORMANCE, ...(next.performance || {}) });
    setAspect(next.aspect || "16x9");
    setExportRes(next.format_res || DEFAULT_SIZE[next.aspect || "16x9"]);
    setIntroText(next.titles?.intro ?? "");
    setOutroText(next.titles?.outro ?? "");
    setCaptionPaste(captionsToPaste(next.captions));
    setBg({ ...DEFAULT_BACKGROUND, ...(next.background || {}) });
    if (next.background_presets?.length) setBgPresets(next.background_presets);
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

  async function createProject(title: string, jotha: File, hez: File, hosts: { jotha: string; hez: string }) {
    setNote("");
    setErr("");
    setReading(true);
    try {
      const next = await api.create(title, jotha, hez, hosts);
      await open(next);
      setJobs(await api.jobs());
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not read the tracks");
    } finally {
      setReading(false);
    }
  }

  async function renameHosts(names: HostNames) {
    if (!job) return;
    const id = job.id;
    try {
      const next = await api.renameHosts(id, names);
      setJob((cur) => (cur && cur.id === id ? next : cur));
      setJobs(await api.jobs());
      setNote(hostNamesOf(next).Jotha + "  ·  " + hostNamesOf(next).Hez);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not rename the hosts");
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
    const names = hostNamesOf(job);
    commitShots(next.segs, next.index, "Added " + describeCam(cam, names).title + " at " + next.segs[next.index].t0.toFixed(1) + "s.");
    setPanel("shots");
  }

  function patchSelected(patch: ShotPatch) {
    if (!job || selected < 0) return;
    const names = hostNamesOf(job);
    const message = patch.cam
      ? "Camera is now " + describeCam(patch.cam, names).title + "."
      : patch.move
        ? "Move is now " + patch.move + "."
        : patch.move_speed !== undefined
          ? "Move speed is " + patch.move_speed.toFixed(2) + "×."
          : patch.hold !== undefined
            ? patch.hold ? "This shot is held; a recut keeps it." : "This shot is no longer held."
            : patch.punch && patch.punch.length ? "Punch-in at " + patch.punch[patch.punch.length - 1].toFixed(1) + "s." : "Punch-ins cleared.";
    commitShots(patchShot(toSegs(job.shots), selected, patch), selected, message);
  }

  // Merge only the fields a settings call changed, so a slow answer never undoes newer shot edits.
  function absorb(next: Job) {
    setJob((cur) => cur && cur.id === next.id ? {
      ...cur,
      performance: next.performance, titles: next.titles, captions: next.captions, titles_rev: next.titles_rev,
      performance_rev: next.performance_rev, render_opts: next.render_opts, resume_frames: next.resume_frames, preview_stale: next.preview_stale, export_stale: next.export_stale,
      last_outputs: next.last_outputs, aspect: next.aspect, format_res: next.format_res,
      background: next.background, background_rev: next.background_rev, background_presets: next.background_presets,
    } : cur);
    if (next.background) setBg({ ...DEFAULT_BACKGROUND, ...next.background });
    if (next.background_presets?.length) setBgPresets(next.background_presets);
  }

  function editBg(patch: Partial<Background>) {
    setBg((cur) => {
      const next = { ...cur, ...patch };
      if (next.uniform_scale && ("scale" in patch || patch.uniform_scale)) {
        next.sx = next.sy = next.sz = next.scale;
      }
      return next;
    });
  }

  async function saveBg(patch?: Partial<Background>) {
    if (!job) return;
    const next = { ...bg, ...patch };
    if (next.uniform_scale) next.sx = next.sy = next.sz = next.scale;
    setBg(next);
    setErr("");
    try {
      absorb(await api.setBackground(job.id, next));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not save the background");
    }
  }

  function editPerf(patch: Partial<Performance>) {
    if (!job) return;
    const id = job.id;
    const next = { ...perf, ...patch };
    setPerf(next);
    window.clearTimeout(perfTimer.current);
    perfTimer.current = window.setTimeout(() => {
      api.setPerformance(id, next).then(absorb).catch((e) => setErr(e instanceof Error ? e.message : "could not save the performance"));
    }, 200);
  }

  // The Output tab's Mood light switch: keeps the Look tab's settings and saves them for the next preview/export.
  async function toggleMood(on: boolean) {
    if (!job) return;
    const next: Look = { ...look, ...(on ? { mood: 1, cel: 0 } : { mood: 0 }) };
    setLook(next);
    setActivePreset("");
    setErr("");
    try {
      absorb(await api.saveLook(job.id, next));
      setNote(on ? "Mood light is on for the next preview and export." : "Mood light is off.");
    } catch (e) {
      setLook(look);
      setErr(e instanceof Error ? e.message : "could not save the look");
    }
  }

  async function saveRenderOpts(patch: Partial<RenderOptions>) {
    if (!job) return;
    setErr("");
    setJob((cur) => cur && cur.id === job.id ? {
      ...cur,
      render_opts: {
        fast: patch.fast !== undefined ? (patch.fast ? 1 : 0) : (cur.render_opts?.fast ?? 1),
        lean: patch.lean !== undefined ? (patch.lean ? 1 : 0) : (cur.render_opts?.lean ?? 1),
        rate: patch.rate ?? cur.render_opts?.rate ?? "full",
      },
    } : cur);
    try {
      absorb(await api.setRenderOptions(job.id, patch));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not save the render options");
    }
  }

  async function saveTitles(patch: { intro?: string; outro?: string; lower_thirds?: boolean }) {
    if (!job) return;
    setErr("");
    try {
      absorb(await api.setTitles(job.id, patch));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not save the titles");
    }
  }

  async function saveCaptions(input: { captions: CaptionCue[] } | { paste: string }) {
    if (!job) return;
    setErr("");
    try {
      const next = await api.setCaptions(job.id, input);
      absorb(next);
      setCaptionPaste(captionsToPaste(next.captions));
      setNote((next.captions?.length || 0) + " captions saved.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not save the captions");
    }
  }

  async function cancelRender() {
    if (!job) return;
    setErr("");
    try {
      const next = await api.cancelJob(job.id);
      setJob(next);
      if (!busyPhase(next.phase)) setNote("Cancelled.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "could not cancel");
    }
  }

  function pickFormat(next: Aspect) {
    setAspect(next);
    if (aspectOfRes(exportRes) !== next) setExportRes(DEFAULT_SIZE[next]);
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
    setLook({ key: row.key, graze: row.graze, sides: row.sides, amber: row.amber, exposure: row.exposure, cove: row.cove ?? 0, props: row.props ?? 1, cel: row.cel ?? look.cel ?? 0,
      mood: row.mood ?? look.mood ?? 0, mood_sun: row.mood_sun ?? look.mood_sun ?? emptyLook.mood_sun, mood_key: row.mood_key ?? look.mood_key ?? emptyLook.mood_key,
      mood_ink: row.mood_ink ?? look.mood_ink ?? emptyLook.mood_ink, mood_gobo: row.mood_gobo ?? look.mood_gobo ?? 1 });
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
  const names = hostNamesOf(job);
  const palette = paletteFor(names);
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
        onCreate={(title, jotha, hez, hosts) => void createProject(title, jotha, hez, hosts)}
        onRename={renameCut}
        onRemove={removeCut}
      />
    ) : (
    <>
      <div className={"workspace" + (inspectorOpen ? "" : " inspector-collapsed")}>
        <aside className="library">
          <h2>Tracks</h2>
          <div className="track-card jotha">
            <input
              className="host-name"
              type="text"
              maxLength={40}
              aria-label="First host name"
              placeholder="Host A"
              value={job.host_names?.Jotha ?? ""}
              disabled={busy}
              onChange={(e) => setJob((cur) => cur ? { ...cur, host_names: { ...hostNamesOf(cur), Jotha: e.target.value } } : cur)}
              onBlur={() => void renameHosts(hostNamesOf(job))}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            />
            <strong>{job.jotha_name}</strong>
          </div>
          <div className="track-card hez">
            <input
              className="host-name"
              type="text"
              maxLength={40}
              aria-label="Second host name"
              placeholder="Host B"
              value={job.host_names?.Hez ?? ""}
              disabled={busy}
              onChange={(e) => setJob((cur) => cur ? { ...cur, host_names: { ...hostNamesOf(cur), Hez: e.target.value } } : cur)}
              onBlur={() => void renameHosts(hostNamesOf(job))}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
            />
            <strong>{job.hez_name}</strong>
          </div>
          <Characters job={job} busy={busy} onPick={(host, files) => void changeCharacter(host, files)} onReset={(host) => void useStandard(host)} onRename={(n) => void renameHosts(n)} />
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
                    className={"cam-chip " + seatClass(item.cam) + (dragCam === item.cam ? " dragging" : "")}
                    title={describeCam(item.cam, names).title}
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
            {job.preview_stale && monitor === "preview" && <span className="stale">Shots, characters, titles or performance changed after this preview</span>}
            <button type="button" className="primary with-icon" disabled={!job || busy} onClick={() => job && run(() => api.still(job.id, time, aspect), "Rendering this frame…")}>
              <Icon name="camera" size={14} />
              {busy && job?.phase === "stilling" ? "Rendering…" : "Render frame"}
            </button>
          </div>
          <div className="viewer" style={{ "--ar": ASPECT_NUM[job.aspect || "16x9"].join(" / "), "--arn": ASPECT_NUM[job.aspect || "16x9"][0] / ASPECT_NUM[job.aspect || "16x9"][1] } as CSSProperties}>
            {!job && <p className="empty-stage">Drop both tracks, or open a recent cut.</p>}
            {job && showPreview && (
              <PreviewPlayer key={job.id + (job.aspect || "")} aspect={job.aspect || "16x9"} playerRef={playerRef} fps={job.fps || 24} startAt={time} src={"/api/jobs/" + job.id + "/file/preview"} />
            )}
            {job && !showPreview && job.still_ready && (
              <StillViewer key={job.id} src={"/api/jobs/" + job.id + "/file/still?v=" + (job.still_rev || 1)} />
            )}
            {job && !showPreview && !job.still_ready && <p className="still-empty">Scrub the timeline, then render this frame.</p>}
          </div>
        </section>

        <aside className={"inspector" + (inspectorOpen ? "" : " collapsed")} aria-expanded={inspectorOpen}>
          {inspectorOpen ? (
            <div className="tabs">
              <button type="button" className={panel === "look" ? "on" : ""} onClick={() => setPanel("look")}><Icon name="sun" size={14} /> Look</button>
              <button type="button" className={panel === "perform" ? "on" : ""} onClick={() => setPanel("perform")}><Icon name="sliders" size={14} /> Perform</button>
              <button type="button" className={panel === "background" ? "on" : ""} onClick={() => setPanel("background")}><Icon name="image" size={14} /> BG</button>
              <button type="button" className={panel === "output" ? "on" : ""} onClick={() => setPanel("output")}><Icon name="export" size={14} /> Output</button>
              <button type="button" className={panel === "shots" ? "on" : ""} onClick={() => setPanel("shots")}><Icon name="grid" size={14} /> Shots</button>
              <button type="button" className="tab-collapse" aria-label="Collapse the inspector" title="Collapse" onClick={() => toggleInspector(false)}>
                <Icon name="chevronRight" size={14} />
              </button>
            </div>
          ) : (
            <div className="tabs rail" role="tablist" aria-label="Inspector">
              <button type="button" className="tab-collapse" aria-label="Expand the inspector" title="Expand" onClick={() => toggleInspector(true)}>
                <Icon name="chevronLeft" size={14} />
              </button>
              <button type="button" className={panel === "look" ? "on" : ""} aria-label="Look" title="Look" onClick={() => openInspectorTab("look")}><Icon name="sun" size={14} /></button>
              <button type="button" className={panel === "perform" ? "on" : ""} aria-label="Perform" title="Perform" onClick={() => openInspectorTab("perform")}><Icon name="sliders" size={14} /></button>
              <button type="button" className={panel === "background" ? "on" : ""} aria-label="Background" title="Background" onClick={() => openInspectorTab("background")}><Icon name="image" size={14} /></button>
              <button type="button" className={panel === "output" ? "on" : ""} aria-label="Output" title="Output" onClick={() => openInspectorTab("output")}><Icon name="export" size={14} /></button>
              <button type="button" className={panel === "shots" ? "on" : ""} aria-label="Shots" title="Shots" onClick={() => openInspectorTab("shots")}><Icon name="grid" size={14} /></button>
            </div>
          )}
          {inspectorOpen && panel === "look" && (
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
                  <Slider label="Cove tint" hint="Warm brown to cool gray-blue" min={0} max={1} step={0.05} value={look.cove ?? 0} onChange={(cove) => editLook({ cove })} />
                </div>
                <label className="check">
                  <input type="checkbox" checked={look.props === 0} onChange={(e) => editLook({ props: e.target.checked ? 0 : 1 })} />
                  Clear desk (hide the mug, notebook and headphones)
                </label>
                <label className="check">
                  <input type="checkbox" checked={(look.cel ?? 0) === 1} onChange={(e) => editLook(e.target.checked ? { cel: 1, mood: 0 } : { cel: 0 })} />
                  Spider-Verse cel shading (posterize + ink lines)
                </label>
                <label className="check">
                  <input type="checkbox" checked={(look.mood ?? 0) === 1} onChange={(e) => editLook(e.target.checked ? { mood: 1, cel: 0 } : { mood: 0 })} />
                  Mood light (coloured suns, hard cel, ink outlines)
                </label>
                {(look.mood ?? 0) === 1 && (
                  <div className="mood-controls">
                    <p className="hint">Replaces the studio lights and cel shading while it is on.</p>
                    <div className="field-row">
                      <label className="field">
                        <span>Sun colour</span>
                        <input type="color" value={look.mood_sun ?? emptyLook.mood_sun} onChange={(e) => editLook({ mood_sun: e.target.value })} />
                      </label>
                      <label className="field">
                        <span>Key colour</span>
                        <input type="color" value={look.mood_key ?? emptyLook.mood_key} onChange={(e) => editLook({ mood_key: e.target.value })} />
                      </label>
                    </div>
                    <div className="sliders">
                      <Slider label="Ink thickness" hint="Outline width, millimetres on set" min={6} max={60} step={1} value={Math.round((look.mood_ink ?? emptyLook.mood_ink) * 1000)} onChange={(mm) => editLook({ mood_ink: mm / 1000 })} />
                    </div>
                    <label className="check">
                      <input type="checkbox" checked={(look.mood_gobo ?? 1) === 1} onChange={(e) => editLook({ mood_gobo: e.target.checked ? 1 : 0 })} />
                      Window light (one hard pool of sun)
                    </label>
                  </div>
                )}
                <button type="button" className="primary with-icon wide" disabled={!job || busy} onClick={() => job && run(() => api.lookStill(job.id, look, time, aspect), "Updating the lights, then rendering this frame…")}>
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
          {inspectorOpen && panel === "perform" && (
            <div className="panel">
              <section className="group">
                <h2>Performance</h2>
                <p>How the hosts move. Saved with this project; the next preview or export uses it.</p>
                <div className="sliders">
                  <Slider label="Jaw" hint="How wide the mouth opens when speaking" min={0} max={1} step={0.05} value={perf.jaw} onChange={(jaw) => editPerf({ jaw })} />
                  <Slider label="Gesture" hint="Head, shoulder and hand movement" min={0} max={1} step={0.05} value={perf.gesture} onChange={(gesture) => editPerf({ gesture })} />
                  <Slider label="Look to partner" hint="How often the listener's eyes go to the speaker" min={0} max={1} step={0.05} value={perf.look_partner} onChange={(look_partner) => editPerf({ look_partner })} />
                  <Slider label="Blink" hint="Blink rate" min={0} max={1} step={0.05} value={perf.blink} onChange={(blink) => editPerf({ blink })} />
                </div>
                <button type="button" className="with-icon wide" disabled={busy} onClick={() => { setPerf(DEFAULT_PERFORMANCE); editPerf(DEFAULT_PERFORMANCE); }}>
                  Reset to defaults
                </button>
                <button type="button" className="primary with-icon wide" disabled={!job || busy} onClick={() => job && run(() => api.still(job.id, time, aspect), "Rendering this frame…")}>
                  <Icon name="camera" size={14} /> Render frame
                </button>
              </section>
            </div>
          )}
          {inspectorOpen && panel === "background" && (
            <div className="panel">
              <section className="group">
                <h2>Background</h2>
                <p>Cove moods and wall-free dream gradients. Apply them to render the playhead.</p>
                <h3 className="preset-sub">Dark</h3>
                <ul className="preset-list" aria-label="Dark backgrounds">
                  {bgList.filter((row) => row.kind === "dark").map((row) => (
                    <li key={row.id} className="chip builtin">
                      <button type="button" className={bg.preset === row.id ? "on" : ""} disabled={!job || busy} onClick={() => void saveBg({ preset: row.id })}>{row.name}</button>
                    </li>
                  ))}
                </ul>
                <h3 className="preset-sub">Light</h3>
                <ul className="preset-list" aria-label="Light backgrounds">
                  {bgList.filter((row) => row.kind === "light").map((row) => (
                    <li key={row.id} className="chip builtin">
                      <button type="button" className={bg.preset === row.id ? "on" : ""} disabled={!job || busy} onClick={() => void saveBg({ preset: row.id })}>{row.name}</button>
                    </li>
                  ))}
                </ul>
                <h3 className="preset-sub">Dreamy dark</h3>
                <p className="hint">No walls — soft world gradient only.</p>
                <ul className="preset-list" aria-label="Dreamy dark backgrounds">
                  {bgList.filter((row) => row.kind === "dream_dark").map((row) => (
                    <li key={row.id} className="chip builtin">
                      <button type="button" className={bg.preset === row.id ? "on" : ""} disabled={!job || busy} onClick={() => void saveBg({ preset: row.id })}>{row.name}</button>
                    </li>
                  ))}
                </ul>
                <h3 className="preset-sub">Dreamy light</h3>
                <p className="hint">No walls — soft world gradient only.</p>
                <ul className="preset-list" aria-label="Dreamy light backgrounds">
                  {bgList.filter((row) => row.kind === "dream_light").map((row) => (
                    <li key={row.id} className="chip builtin">
                      <button type="button" className={bg.preset === row.id ? "on" : ""} disabled={!job || busy} onClick={() => void saveBg({ preset: row.id })}>{row.name}</button>
                    </li>
                  ))}
                </ul>
              </section>
              <section className="group">
                <h2>Custom FBX</h2>
                <p>Drop in a backdrop mesh. Hide the studio walls when you want only that set.</p>
                <input ref={bgFileRef} type="file" accept=".fbx" hidden onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (!file || !job) return;
                  run(() => api.uploadBackground(job.id, file), "Uploading the background…");
                }} />
                <button type="button" className="with-icon wide" disabled={!job || busy} onClick={() => bgFileRef.current?.click()}>
                  <Icon name="upload" size={14} /> {bg.fbx_name ? "Replace FBX" : "Upload FBX"}
                </button>
                {!!bg.fbx_name && (
                  <>
                    <small className="hint">{bg.fbx_name}</small>
                    <label className="check">
                      <input type="checkbox" checked={bg.hide_studio} disabled={busy} onChange={(e) => void saveBg({ hide_studio: e.target.checked })} />
                      Hide studio cove and slats
                    </label>
                    <button type="button" className="with-icon wide" disabled={busy} onClick={() => job && run(() => api.clearBackgroundFbx(job.id), "Removing the custom background…")}>
                      <Icon name="trash" size={14} /> Remove FBX
                    </button>
                  </>
                )}
              </section>
              <section className="group">
                <h2>Transform</h2>
                <p>Scale and place a custom backdrop. Built-in presets ignore these until an FBX is loaded.</p>
                <label className="check">
                  <input type="checkbox" checked={bg.uniform_scale} onChange={(e) => editBg({ uniform_scale: e.target.checked, ...(e.target.checked ? { sx: bg.scale, sy: bg.scale, sz: bg.scale } : {}) })} />
                  Uniform scale
                </label>
                <div className="sliders">
                  {bg.uniform_scale ? (
                    <Slider label="Scale" hint="Uniform" min={0.05} max={10} step={0.05} value={bg.scale} onChange={(scale) => editBg({ scale, sx: scale, sy: scale, sz: scale })} />
                  ) : (
                    <>
                      <Slider label="Scale X" hint="Width" min={0.05} max={10} step={0.05} value={bg.sx} onChange={(sx) => editBg({ sx })} />
                      <Slider label="Scale Y" hint="Depth" min={0.05} max={10} step={0.05} value={bg.sy} onChange={(sy) => editBg({ sy })} />
                      <Slider label="Scale Z" hint="Height" min={0.05} max={10} step={0.05} value={bg.sz} onChange={(sz) => editBg({ sz })} />
                    </>
                  )}
                  <Slider label="X" hint="Left / right" min={-20} max={20} step={0.05} value={bg.x} onChange={(x) => editBg({ x })} />
                  <Slider label="Y" hint="Forward / back" min={-20} max={20} step={0.05} value={bg.y} onChange={(y) => editBg({ y })} />
                  <Slider label="Z" hint="Up / down" min={-10} max={10} step={0.05} value={bg.z} onChange={(z) => editBg({ z })} />
                </div>
                <button type="button" className="with-icon wide" disabled={!job || busy} onClick={() => void saveBg()}>
                  Save transform
                </button>
                <button
                  type="button"
                  className="primary with-icon wide"
                  disabled={!job || busy}
                  onClick={() => job && run(() => api.applyBackground(job.id, bg, time, aspect), "Updating the background, then rendering this frame…")}
                >
                  <Icon name="camera" size={14} /> Apply and render
                </button>
              </section>
            </div>
          )}
          {inspectorOpen && panel === "shots" && (
            <ShotGuide job={job} time={time} selected={selected} locked={busy} onPatch={patchSelected} onDelete={deleteSelected} onReset={resetShots} />
          )}
          {inspectorOpen && panel === "output" && (
            <div className="panel">
              {job && busy && (job.phase === "stilling" || job.phase === "previewing" || job.phase === "exporting") && (
                <section className="group">
                  <h2>Rendering</h2>
                  <p className="eta">
                    {job.progress || "Working…"}
                    {typeof job.eta_seconds === "number" ? " · about " + fmtEta(job.eta_seconds) + " left" : ""}
                  </p>
                  <button type="button" className="danger with-icon wide" onClick={() => void cancelRender()}>
                    <Icon name="close" size={14} /> Cancel
                  </button>
                </section>
              )}
              <section className="group">
                <h2>Format</h2>
                <div className="segmented fill" role="group" aria-label="Frame shape">
                  {FORMATS.map((f) => (
                    <button key={f.id} type="button" className={"seg " + (aspect === f.id ? "on" : "")} disabled={busy} onClick={() => pickFormat(f.id)}>
                      {f.label}
                    </button>
                  ))}
                </div>
                <small className="hint">Applies to the frame, the preview and the export.</small>
              </section>
              <section className="group">
                <h2>Titles</h2>
                <label className="field">
                  <span>Intro</span>
                  <input
                    type="text"
                    name="episode-intro"
                    autoComplete="off"
                    maxLength={80}
                    value={introText}
                    placeholder="Leave blank for no intro"
                    onChange={(e) => setIntroText(e.target.value)}
                    onBlur={() => { if (introText !== (job?.titles?.intro ?? "")) void saveTitles({ intro: introText }); }}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
                  />
                </label>
                <label className="field">
                  <span>Outro</span>
                  <input
                    type="text"
                    name="episode-outro"
                    autoComplete="off"
                    maxLength={80}
                    value={outroText}
                    placeholder="Leave blank for no outro"
                    onChange={(e) => setOutroText(e.target.value)}
                    onBlur={() => { if (outroText !== (job?.titles?.outro ?? "")) void saveTitles({ outro: outroText }); }}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
                  />
                </label>
                <label className="check">
                  <input type="checkbox" checked={!!job?.titles?.lower_thirds} onChange={(e) => void saveTitles({ lower_thirds: e.target.checked })} />
                  Host name lower-thirds
                </label>
              </section>
              <section className="group">
                <h2>Captions</h2>
                <label className="field">
                  <span>One cue per line</span>
                  <textarea
                    spellCheck={false}
                    value={captionPaste}
                    placeholder={"0:05 Welcome to the show\n0:12-0:16 Today we talk about…\n20.5 A time in seconds works too"}
                    onChange={(e) => setCaptionPaste(e.target.value)}
                  />
                  <small>Without an end time a cue stays up until the next one starts (at most 4 s).</small>
                </label>
                <div className="field-row">
                  <button type="button" className="with-icon" disabled={!job} onClick={() => void saveCaptions({ paste: captionPaste })}>
                    <Icon name="check" size={14} /> Apply
                  </button>
                  <button type="button" disabled={!job || !(job.captions?.length || captionPaste.trim())} onClick={() => { setCaptionPaste(""); void saveCaptions({ captions: [] }); }}>
                    Clear
                  </button>
                </div>
                {!!job?.captions?.length && <small className="hint">{job.captions.length} captions on this cut.</small>}
              </section>
              <section className="group">
                <h2>Look</h2>
                <label className="check">
                  <input type="checkbox" checked={(look.mood ?? 0) === 1} disabled={!job || busy} onChange={(e) => void toggleMood(e.target.checked)} />
                  Mood light
                </label>
                <small className="hint">Coloured suns, hard cel shading and ink outlines. Colours and ink thickness come from the Look tab, which also switches off cel shading while this is on.</small>
              </section>
              <section className="group">
                <h2>Render speed</h2>
                <label className="check">
                  <input type="checkbox" checked={(job?.render_opts?.fast ?? 1) === 1} disabled={!job || busy} onChange={(e) => void saveRenderOpts({ fast: e.target.checked })} />
                  Fast Eevee
                </label>
                <small className="hint">8–16 samples, no raytracing, hard shadows. Cel outlines use GPU hulls, not Freestyle.</small>
                <label className="check">
                  <input type="checkbox" checked={(job?.render_opts?.lean ?? 1) === 1} disabled={!job || busy} onChange={(e) => void saveRenderOpts({ lean: e.target.checked })} />
                  Lean frame
                </label>
                <small className="hint">No motion blur, smaller shadow maps, output capped at 1080p.</small>
                <div className="segmented fill" role="group" aria-label="Frame rate">
                  {([["full", "24 fps"], ["twos", "Twos"], ["half", "12 fps"]] as const).map(([id, label]) => (
                    <button key={id} type="button" className={"seg " + ((job?.render_opts?.rate ?? "full") === id ? "on" : "")} disabled={!job || busy} onClick={() => void saveRenderOpts({ rate: id })}>
                      {label}
                    </button>
                  ))}
                </div>
                <small className="hint">
                  {(job?.render_opts?.rate ?? "full") === "twos"
                    ? "Characters hold each pose for two frames; the camera stays smooth."
                    : (job?.render_opts?.rate ?? "full") === "half"
                      ? "Renders every other frame (half the time) and repeats it, camera included."
                      : "Every frame is rendered."}
                  {" "}Frames are saved as an image sequence, so a stopped render resumes where it ended.
                </small>
                {job?.resume_frames && (job.resume_frames.preview || job.resume_frames.export) ? (
                  <small className="hint">
                    Stopped render on disk:
                    {job.resume_frames.preview ? " preview " + job.resume_frames.preview + " frames" : ""}
                    {job.resume_frames.export ? " export " + job.resume_frames.export + " frames" : ""}. Rendering again with the same settings picks up from there.
                  </small>
                ) : null}
              </section>
              <section className="group">
                <h2>Preview</h2>
                <p>Small Eevee movie, {PREVIEW_SIZE[aspect]}.</p>
                {job?.preview_stale && <p className="stale-note">Shots, characters, titles or performance changed after this preview. Render it again to see them.</p>}
                <label className="field">
                  <span>Length (seconds)</span>
                  <input
                    type="number"
                    min={2}
                    max={120}
                    value={previewSeconds}
                    onChange={(e) => setPreviewSeconds(e.target.value === "" ? "" : Number(e.target.value))}
                    onBlur={() => setPreviewSeconds((v) => Math.min(120, Math.max(2, typeof v === "number" && Number.isFinite(v) ? v : 8)))}
                  />
                </label>
                <button
                  type="button"
                  className="with-icon wide"
                  disabled={!job || busy}
                  onClick={() => {
                    if (!job) return;
                    const seconds = Math.min(120, Math.max(2, typeof previewSeconds === "number" && Number.isFinite(previewSeconds) ? previewSeconds : 8));
                    setPreviewSeconds(seconds);
                    run(() => api.preview(job.id, seconds, aspect), "Starting the preview…");
                  }}
                >
                  <Icon name="film" size={14} /> Render preview
                </button>
              </section>
              <section className="group">
                <h2>Export</h2>
                <p>Both tracks mixed. Cycles uses the GPU.</p>
                {job?.export_stale && <p className="stale-note">Shots, characters, titles or performance changed after this export. Export again to include them.</p>}
                <div className="field-row">
                  <label className="field">
                    <span>Size</span>
                    <select value={exportRes} onChange={(e) => setExportRes(e.target.value)}>
                      {(FORMATS.find((f) => f.id === aspect)?.sizes ?? []).map((size) => (
                        <option key={size} value={size}>{size.replace("x", "×")}</option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Samples</span>
                    <input
                      type="number"
                      min={4}
                      max={64}
                      value={exportSamples}
                      onChange={(e) => setExportSamples(e.target.value === "" ? "" : Number(e.target.value))}
                      onBlur={() => setExportSamples((v) => Math.min(64, Math.max(4, typeof v === "number" && Number.isFinite(v) ? v : 8)))}
                    />
                  </label>
                </div>
                <label className="field">
                  <span>Length (seconds)</span>
                  <input
                    type="number"
                    min={0}
                    max={7200}
                    value={exportSeconds}
                    onChange={(e) => setExportSeconds(e.target.value === "" ? "" : Number(e.target.value))}
                    onBlur={() => setExportSeconds((v) => Math.min(7200, Math.max(0, typeof v === "number" && Number.isFinite(v) ? v : 0)))}
                  />
                  <small>0 renders the whole cut.</small>
                </label>
                <label className="check"><input type="checkbox" checked={cycles} onChange={(e) => setCycles(e.target.checked)} /> Render with Cycles</label>
                <button
                  type="button"
                  className="primary with-icon wide"
                  disabled={!job || busy}
                  onClick={() => {
                    if (!job) return;
                    const samples = Math.min(64, Math.max(4, typeof exportSamples === "number" && Number.isFinite(exportSamples) ? exportSamples : 8));
                    const seconds = Math.min(7200, Math.max(0, typeof exportSeconds === "number" && Number.isFinite(exportSeconds) ? exportSeconds : 0));
                    setExportSamples(samples);
                    setExportSeconds(seconds);
                    run(() => api.exportJob(job.id, exportRes, samples, seconds, cycles, aspect), "Starting the export…");
                  }}
                >
                  <Icon name="export" size={14} /> Export
                </button>
                {job?.export_ready && <a className="button with-icon wide" href={"/api/jobs/" + job.id + "/file/export"} download={"Podcast3D-" + job.id + ".mp4"}><Icon name="download" size={14} /> Download export</a>}
              </section>
              {job && !!Object.keys(job.last_outputs || {}).length && (
                <section className="group">
                  <h2>Last outputs</h2>
                  <ul className="out-links">
                    {(["still", "preview", "export"] as const).map((kind) => {
                      const info = job.last_outputs?.[kind];
                      if (!info) return null;
                      return (
                        <li key={kind}>
                          <a href={"/api/jobs/" + job.id + "/file/" + kind + "?v=" + Math.round(info.mtime)} target="_blank" rel="noreferrer">
                            {kind[0].toUpperCase() + kind.slice(1)} · {info.path}
                          </a>
                          <small>{new Date(info.mtime * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</small>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}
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
    const eta = typeof job.eta_seconds === "number" ? " · ~" + fmtEta(job.eta_seconds) + " left" : "";
    return { kicker: names[job.phase] || "Rendering", label: (job.progress || "Rendering") + eta, pct, mode: "run" as const };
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
