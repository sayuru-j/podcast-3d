import { useEffect, useLayoutEffect, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from "react";
import { Icon } from "./icons";
import { CAM_MIME, insertShot, moveBoundary, placeSpan, snap, toSegs, type Seg } from "./shotEdit";
import { allCams, describeCam, seatClass, shortCamName } from "./shots";
import { hostNamesOf, type Job } from "./types";

type Peaks = { jotha: Float32Array | null; hez: Float32Array | null };

const MAX_ZOOM = 40;       // 1 = the whole episode fits the panel
const ZOOM_STEP = 1.5;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

// One loudness reference per track, so the waveform keeps its scale while panning and zooming.
const loudestCache = new WeakMap<Float32Array, number>();
function loudestOf(data: Float32Array) {
  let v = loudestCache.get(data);
  if (v === undefined) {
    v = 0.0001;
    for (let i = 0; i < data.length; i += 32) {
      const a = Math.abs(data[i]);
      if (a > v) v = a;
    }
    loudestCache.set(data, v);
  }
  return v;
}

// Draw the whole episode across the full content width so the waves scroll with the cut row.
// Cap the bitmap width so extreme zoom stays cheap; CSS stretches it to the lane.
function draw(canvas: HTMLCanvasElement, data: Float32Array | null, color: string, total: number) {
  const cssW = Math.round(canvas.clientWidth);
  const cssH = Math.round(canvas.clientHeight);
  if (cssW < 2 || cssH < 2) return;
  const dpr = window.devicePixelRatio || 1;
  const maxBitmap = 8192;
  const bitmapW = Math.min(cssW, maxBitmap);
  canvas.width = Math.round(bitmapW * dpr);
  canvas.height = Math.round(cssH * dpr);
  const g = canvas.getContext("2d");
  if (!g) return;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, bitmapW, cssH);
  if (!data) return;
  const loudest = loudestOf(data);
  const perSec = data.length / total;
  const span = (total * perSec) / bitmapW;
  const stride = Math.max(1, Math.floor(span / 48));
  const room = cssH - 8;
  g.fillStyle = color;
  for (let x = 0; x < bitmapW; x++) {
    const a = Math.floor(x * span);
    const b = Math.min(data.length, Math.floor(a + span));
    let peak = 0;
    for (let i = a; i < b; i += stride) peak = Math.max(peak, Math.abs(data[i]));
    const r = Math.min(1, peak / loudest);
    const h = Math.max(1, r * room);
    g.globalAlpha = r > 0.18 ? 1 : 0.4;
    g.fillRect(x, (cssH - h) / 2, 1, h);
  }
  g.globalAlpha = 1;
}

// The smallest friendly step that keeps about ten labels in view.
function rulerStep(visible: number) {
  return [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find((s) => visible / s <= 10) ?? 600;
}

function clockLabel(t: number, step: number) {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return m + ":" + (step < 1 ? s.toFixed(1).padStart(4, "0") : String(Math.floor(s)).padStart(2, "0"));
}

export function Timeline({
  job,
  peaks,
  time,
  onSeek,
  selected,
  onSelect,
  onCommit,
  dragCam,
  newMove,
  locked,
}: {
  job: Job;
  peaks: Peaks;
  time: number;
  onSeek: (t: number) => void;
  selected: number;
  onSelect: (i: number) => void;
  onCommit: (segs: Seg[], pick: number, message: string) => void;
  dragCam: string | null;
  newMove: string;
  locked: boolean;
}) {
  const names = hostNamesOf(job);
  const shortName = (cam: string) => shortCamName(cam, names);
  const jRef = useRef<HTMLCanvasElement>(null);
  const hRef = useRef<HTMLCanvasElement>(null);
  const vpRef = useRef<HTMLDivElement>(null);
  const navRef = useRef<HTMLDivElement>(null);
  const total = job.seconds || 1;
  const [scrubbing, setScrubbing] = useState(false);
  const scrubbingRef = useRef(false);
  const movedInScrub = useRef(false);
  const [draft, setDraft] = useState<Seg[] | null>(null);
  const [ghost, setGhost] = useState<{ t0: number; t1: number; cam: string } | null>(null);
  const segs = draft ?? toSegs(job.shots);

  // View: zoom 1 shows the whole episode, higher zooms show a window that scrolls inside the panel.
  const [zoom, setZoomState] = useState(1);
  const zoomRef = useRef(1);
  const anchor = useRef<{ t: number; x: number } | null>(null);   // the time that must stay under panel x
  const [view, setView] = useState({ left: 0, vw: 0, vh: 0 });
  const [navDrag, setNavDrag] = useState(false);
  const frame = useRef(0);

  const readView = () => {
    const vp = vpRef.current;
    if (!vp) return;
    setView((v) => (v.left === vp.scrollLeft && v.vw === vp.clientWidth && v.vh === vp.clientHeight ? v : { left: vp.scrollLeft, vw: vp.clientWidth, vh: vp.clientHeight }));
  };

  function zoomTo(next: number, atX?: number) {
    const vp = vpRef.current;
    if (!vp) return;
    const z = clamp(next, 1, MAX_ZOOM);
    if (Math.abs(z - zoomRef.current) < 1e-6) return;
    let x = atX;
    if (x === undefined) {   // buttons and keys zoom around the playhead, or the middle when it is out of view
      const px = (time / total) * vp.scrollWidth - vp.scrollLeft;
      x = px >= 0 && px <= vp.clientWidth ? px : vp.clientWidth / 2;
    }
    const t = anchor.current ? anchor.current.t : ((vp.scrollLeft + x) / vp.scrollWidth) * total;
    anchor.current = { t, x };
    zoomRef.current = z;
    setZoomState(z);
  }

  // Show exactly this window of the episode (start and size are fractions); used by the navigator edges.
  function showWindow(start: number, size: number) {
    const z = clamp(1 / size, 1, MAX_ZOOM);
    anchor.current = { t: start * total, x: 0 };
    zoomRef.current = z;
    setZoomState(z);
  }

  const zoomToRef = useRef(zoomTo);
  zoomToRef.current = zoomTo;

  // After the content width changes, put the anchored time back under the same panel position.
  useLayoutEffect(() => {
    const vp = vpRef.current;
    if (!vp) return;
    const a = anchor.current;
    anchor.current = null;
    if (a) vp.scrollLeft = (a.t / total) * vp.scrollWidth - a.x;
    readView();
  }, [zoom, total]);

  useEffect(() => {
    const vp = vpRef.current;
    if (!vp) return;
    const watch = new ResizeObserver(readView);
    watch.observe(vp);
    // The dock grip changes the lane height; watch the wave rows so the canvases redraw.
    if (jRef.current?.parentElement) watch.observe(jRef.current.parentElement);
    if (hRef.current?.parentElement) watch.observe(hRef.current.parentElement);
    return () => watch.disconnect();
  }, []);

  // Ctrl or Alt + wheel zooms at the cursor; the plain wheel pans a zoomed timeline.
  useEffect(() => {
    const vp = vpRef.current;
    if (!vp) return;
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) {
        e.preventDefault();
        zoomToRef.current(zoomRef.current * Math.exp(-e.deltaY * 0.0022), e.clientX - vp.getBoundingClientRect().left);
      } else if (zoomRef.current > 1) {
        e.preventDefault();
        vp.scrollLeft += Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      }
    };
    vp.addEventListener("wheel", onWheel, { passive: false });
    return () => vp.removeEventListener("wheel", onWheel);
  }, []);

  // = and - zoom, \ fits the whole episode (the same keys most editors use).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable)) return;
      if (e.key === "=" || e.key === "+") { e.preventDefault(); zoomToRef.current(zoomRef.current * ZOOM_STEP); }
      else if (e.key === "-" || e.key === "_") { e.preventDefault(); zoomToRef.current(zoomRef.current / ZOOM_STEP); }
      else if (e.key === "\\") { e.preventDefault(); zoomToRef.current(1); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Keep the playhead in view while it moves (playback, keys, clicks), except while it is being dragged.
  useEffect(() => {
    const vp = vpRef.current;
    if (!vp || zoomRef.current <= 1 || scrubbingRef.current) return;
    const x = (time / total) * vp.scrollWidth;
    if (x < vp.scrollLeft + 6 || x > vp.scrollLeft + vp.clientWidth - 24) vp.scrollLeft = x - vp.clientWidth * 0.25;
  }, [time, total]);

  // Waveforms repaint when the data, zoom width or lane height changes.
  useLayoutEffect(() => {
    if (jRef.current) draw(jRef.current, peaks.jotha, "#ffb020", total);
    if (hRef.current) draw(hRef.current, peaks.hez, "#2ad4c8", total);
  }, [peaks, zoom, view.vw, view.vh, total]);

  const timeAt = (clientX: number, el: HTMLElement) => {
    const rect = el.getBoundingClientRect();
    return total * Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  };

  const seek = (clientX: number, el: HTMLElement) => onSeek(timeAt(clientX, el));

  const cameraOf = (e: DragEvent) => {
    const named = e.dataTransfer.getData(CAM_MIME) || dragCam || "";
    return allCams.includes(named) ? named : "";
  };
  const carriesCamera = (e: DragEvent) => !!dragCam || Array.from(e.dataTransfer.types).includes(CAM_MIME);

  function startTrim(e: ReactPointerEvent<HTMLElement>, i: number) {
    e.stopPropagation();
    if (locked) return;
    e.preventDefault();
    const handle = e.currentTarget;
    const lane = handle.closest(".lane-track") as HTMLElement;
    const base = toSegs(job.shots);
    let latest = base;
    try {
      handle.setPointerCapture(e.pointerId);
    } catch {
      // Without capture the drag still follows the pointer while it stays over the handle.
    }
    const move = (ev: PointerEvent) => {
      latest = moveBoundary(base, i, timeAt(ev.clientX, lane));
      setDraft(latest);
    };
    const finish = () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", finish);
      handle.removeEventListener("pointercancel", finish);
      setDraft(null);
      if (latest[i].t1 !== base[i].t1) onCommit(latest, i, "Trimmed " + shortName(latest[i].cam) + " to " + latest[i].t1.toFixed(1) + "s.");
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", finish);
  }

  // Press on the ruler, a lane or the playhead, then drag left or right to scrub. The whole drag follows
  // the pointer, even when it leaves the lane, and a zoomed timeline scrolls along at its edges.
  function beginScrub(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const hit = e.target as HTMLElement;
    if (!hit.closest(".lane-track, .ruler, .playhead")) return;
    const content = e.currentTarget;
    e.preventDefault();
    movedInScrub.current = false;
    const startX = e.clientX;
    seek(e.clientX, content);
    scrubbingRef.current = true;
    setScrubbing(true);
    const move = (ev: PointerEvent) => {
      if (Math.abs(ev.clientX - startX) > 3) movedInScrub.current = true;
      const vp = vpRef.current;
      if (vp && zoomRef.current > 1) {
        const r = vp.getBoundingClientRect();
        if (ev.clientX > r.right - 24) vp.scrollLeft += 18;
        else if (ev.clientX < r.left + 24) vp.scrollLeft -= 18;
      }
      seek(ev.clientX, content);
    };
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      scrubbingRef.current = false;
      setScrubbing(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }

  // Navigator: the thumb is the visible window. Drag it to pan, drag an edge to expand or squeeze.
  function dragNav(e: ReactPointerEvent<HTMLElement>, mode: "pan" | "left" | "right") {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    const vp = vpRef.current;
    const nav = navRef.current;
    if (!vp || !nav) return;
    const trackW = nav.getBoundingClientRect().width;
    const x0 = e.clientX;
    const size0 = vp.clientWidth / vp.scrollWidth;
    const start0 = vp.scrollLeft / vp.scrollWidth;
    const end0 = start0 + size0;
    const least = 1 / MAX_ZOOM;
    setNavDrag(true);
    const move = (ev: PointerEvent) => {
      const dx = (ev.clientX - x0) / trackW;
      if (mode === "pan") vp.scrollLeft = (start0 + dx) * vp.scrollWidth;
      else if (mode === "left") {
        const start = clamp(start0 + dx, 0, end0 - least);
        showWindow(start, end0 - start);
      } else {
        const end = clamp(end0 + dx, start0 + least, 1);
        showWindow(start0, end - start0);
      }
    };
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      setNavDrag(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }

  function clickNav(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || zoom <= 1) return;
    const vp = vpRef.current;
    if (!vp) return;
    const r = e.currentTarget.getBoundingClientRect();
    const frac = (e.clientX - r.left) / r.width;
    vp.scrollLeft = (frac - vp.clientWidth / vp.scrollWidth / 2) * vp.scrollWidth;
  }

  const step = rulerStep(total / zoom);
  const ticks: number[] = [];
  for (let t = 0; t < total - 1e-6; t += step) ticks.push(t);
  const thumbStart = view.vw ? view.left / (view.vw * zoom) : 0;
  const pct = (v: number) => 100 * v + "%";

  return (
    <div className={"timeline" + (scrubbing ? " scrubbing" : "")}>
      <div className="tl-body">
        <div className="tl-labels" aria-hidden="true">
          <span className="tl-label">Time</span>
          <span className="tl-label"><Icon name="scissors" size={12} /> Cut</span>
          <span className="tl-label jotha"><Icon name="mic" size={12} /> {names.Jotha}</span>
          <span className="tl-label hez"><Icon name="mic" size={12} /> {names.Hez}</span>
        </div>

        <div
          className="tl-viewport"
          ref={vpRef}
          onScroll={() => {
            if (!frame.current) frame.current = requestAnimationFrame(() => { frame.current = 0; readView(); });
          }}
        >
          <div className="tl-content" style={{ width: pct(zoom) }} onPointerDown={beginScrub}>
            <div className="tl-lanes">
              <div className="ruler" aria-hidden="true">
                {ticks.map((t) => (
                  <em key={t} style={{ left: pct(t / total) }}>{clockLabel(t, step)}</em>
                ))}
              </div>
              <div
                className={"lane-track shots" + (ghost ? " receiving" : "") + (dragCam && !locked ? " droppable" : "")}
                data-testid="cut-row"
                onDragOver={(e) => {
                  if (locked || !carriesCamera(e)) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = "copy";
                  const cam = cameraOf(e);
                  if (!cam) return;
                  const span = placeSpan(timeAt(e.clientX, e.currentTarget), total);
                  setGhost((g) => (g && g.t0 === span.t0 && g.t1 === span.t1 && g.cam === cam ? g : { ...span, cam }));
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setGhost(null);
                }}
                onDrop={(e) => {
                  if (locked) return;
                  e.preventDefault();
                  const cam = cameraOf(e);
                  setGhost(null);
                  if (!cam) return;
                  const at = timeAt(e.clientX, e.currentTarget);
                  const next = insertShot(toSegs(job.shots), cam, newMove, at, total);
                  onCommit(next.segs, next.index, "Added " + describeCam(cam, names).title + " at " + next.segs[next.index].t0.toFixed(1) + "s.");
                }}
              >
                {segs.map((s, i) => {
                  return (
                    <div
                      key={i}
                      className={"shot " + seatClass(s.cam) + (s.hold ? " held" : "") + (i === selected ? " sel" : "")}
                      style={{ left: pct(s.t0 / total), width: Math.max(0.4, (100 * (s.t1 - s.t0)) / total) + "%" }}
                      title={describeCam(s.cam, names).title + " · " + s.move + (s.move_speed && s.move_speed !== 1 ? " " + s.move_speed + "×" : "") + (s.hold ? " · held" : "") + (s.punch?.length ? " · punch" : "") + "  " + s.t0.toFixed(1) + "–" + s.t1.toFixed(1) + "s"}
                      onClick={() => {
                        // A scrub that starts on a shot should not also select it.
                        if (movedInScrub.current) movedInScrub.current = false;
                        else onSelect(i);
                      }}
                    >
                      <span className="shot-name">{shortName(s.cam)} · {s.move}</span>
                      {i < segs.length - 1 && !locked && (
                        <i className="shot-trim" aria-label={"Trim " + shortName(s.cam)} onPointerDown={(e) => startTrim(e, i)} />
                      )}
                    </div>
                  );
                })}
                {ghost && (
                  <div className="shot-ghost" style={{ left: pct(ghost.t0 / total), width: pct((ghost.t1 - ghost.t0) / total) }}>
                    {shortName(ghost.cam)} · {snap(ghost.t0).toFixed(1)}s
                  </div>
                )}
              </div>
              <div className="lane-track wave wave-jotha">
                <canvas ref={jRef} />
              </div>
              <div className="lane-track wave wave-hez">
                <canvas ref={hRef} />
              </div>
            </div>
            <div className="playhead" style={{ left: pct(Math.min(1, time / total)) }} />
          </div>
        </div>
      </div>

      <div className="tl-foot">
        <div className="tl-zoom" role="group" aria-label="Timeline zoom">
          <button type="button" aria-label="Zoom out" title="Zoom out (-)" disabled={zoom <= 1} onClick={() => zoomTo(zoom / ZOOM_STEP)}>
            <Icon name="minus" size={12} />
          </button>
          <button type="button" aria-label="Zoom in" title="Zoom in (=)" disabled={zoom >= MAX_ZOOM} onClick={() => zoomTo(zoom * ZOOM_STEP)}>
            <Icon name="plus" size={12} />
          </button>
          <button type="button" aria-label="Fit the whole episode" title="Fit all (\)" disabled={zoom <= 1} onClick={() => zoomTo(1)}>
            <Icon name="fit" size={12} />
          </button>
        </div>
        <div className={"tl-nav" + (zoom > 1 ? " zoomed" : "") + (navDrag ? " dragging" : "")} ref={navRef} onPointerDown={clickNav} data-testid="timeline-nav">
          <div
            className="tl-thumb"
            style={{ left: pct(thumbStart), width: pct(1 / zoom) }}
            title={zoom > 1 ? "Drag to pan, drag an edge to expand or squeeze, double-click to fit" : "The whole episode"}
            onPointerDown={(e) => zoom > 1 && dragNav(e, "pan")}
            onDoubleClick={() => zoomTo(1)}
          >
            <i className="tl-edge left" onPointerDown={(e) => dragNav(e, "left")} />
            <i className="tl-edge right" onPointerDown={(e) => dragNav(e, "right")} />
          </div>
        </div>
      </div>
    </div>
  );
}
