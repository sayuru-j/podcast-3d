import { useEffect, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from "react";
import { Icon } from "./icons";
import { CAM_MIME, insertShot, moveBoundary, placeSpan, snap, subjectOf, toSegs, type Seg } from "./shotEdit";
import { allCams, describeCam } from "./shots";
import type { Job } from "./types";

type Peaks = { jotha: Float32Array | null; hez: Float32Array | null };

function draw(canvas: HTMLCanvasElement, data: Float32Array | null, color: string) {
  const width = canvas.clientWidth;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(200, width) * dpr;
  canvas.height = 48 * dpr;
  const g = canvas.getContext("2d");
  if (!g) return;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, width, 48);
  if (!data || width < 2) return;
  const step = Math.max(1, Math.floor(data.length / width));
  const peaks = new Array<number>(width);
  let loudest = 0.0001;
  for (let x = 0; x < width; x++) {
    let peak = 0;
    const a = x * step;
    for (let i = 0; i < step; i += 4) peak = Math.max(peak, Math.abs(data[a + i] || 0));
    peaks[x] = peak;
    if (peak > loudest) loudest = peak;
  }
  g.fillStyle = color;
  for (let x = 0; x < width; x++) {
    const h = Math.max(1, (peaks[x] / loudest) * 40);
    g.globalAlpha = peaks[x] / loudest > 0.18 ? 1 : 0.4;
    g.fillRect(x, (48 - h) / 2, 1, h);
  }
  g.globalAlpha = 1;
}

// Pick the smallest friendly step that keeps the ruler to about ten labels.
function rulerTicks(total: number) {
  const step = [1, 2, 5, 10, 15, 30, 60, 120, 300].find((s) => total / s <= 10) ?? 600;
  const ticks: number[] = [];
  for (let t = 0; t < total - 1e-6; t += step) ticks.push(t);
  return ticks;
}

function clockLabel(t: number) {
  return Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
}

function shortName(cam: string) {
  return cam.replace("Cam", "").replace("_", " ");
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
  const jRef = useRef<HTMLCanvasElement>(null);
  const hRef = useRef<HTMLCanvasElement>(null);
  const total = job.seconds || 1;
  const [scrubbing, setScrubbing] = useState(false);
  const movedInScrub = useRef(false);
  const [draft, setDraft] = useState<Seg[] | null>(null);
  const [ghost, setGhost] = useState<{ t0: number; t1: number; cam: string } | null>(null);
  const segs = draft ?? toSegs(job.shots);

  useEffect(() => {
    const paint = () => {
      if (jRef.current) draw(jRef.current, peaks.jotha, "#ffb020");
      if (hRef.current) draw(hRef.current, peaks.hez, "#2ad4c8");
    };
    paint();
    window.addEventListener("resize", paint);
    return () => window.removeEventListener("resize", paint);
  }, [peaks]);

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

  // Press on a lane or the playhead, then drag left or right to scrub. The whole drag follows the
  // pointer, even when it leaves the lane.
  function beginScrub(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const hit = e.target as HTMLElement;
    const lane = (hit.closest(".lane-track") || (hit.closest(".playhead") ? e.currentTarget.querySelector(".lane-track") : null)) as HTMLElement | null;
    if (!lane) return;
    e.preventDefault();
    movedInScrub.current = false;
    const startX = e.clientX;
    seek(e.clientX, lane);
    setScrubbing(true);
    const move = (ev: PointerEvent) => {
      if (Math.abs(ev.clientX - startX) > 3) movedInScrub.current = true;
      seek(ev.clientX, lane);
    };
    const finish = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      setScrubbing(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }

  return (
    <div className={"timeline" + (scrubbing ? " scrubbing" : "")} onPointerDown={beginScrub}>
      <div className="lane ruler-lane">
        <span>Time</span>
        <div className="ruler" aria-hidden="true">
          {rulerTicks(total).map((t) => (
            <em key={t} style={{ left: (100 * t) / total + "%" }}>{clockLabel(t)}</em>
          ))}
        </div>
      </div>
      <div className="lane">
        <span><Icon name="scissors" size={12} /> Cut</span>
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
            onCommit(next.segs, next.index, "Added " + describeCam(cam).title + " at " + next.segs[next.index].t0.toFixed(1) + "s.");
          }}
        >
          {segs.map((s, i) => {
            const who = subjectOf(s.cam);
            return (
              <div
                key={i}
                className={"shot " + (who === "Jotha" || who === "Hez" ? who.toLowerCase() : "both") + (i === selected ? " sel" : "")}
                style={{ left: (100 * s.t0) / total + "%", width: Math.max(0.4, (100 * (s.t1 - s.t0)) / total) + "%" }}
                title={describeCam(s.cam).title + " · " + s.move + "  " + s.t0.toFixed(1) + "–" + s.t1.toFixed(1) + "s"}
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
            <div
              className="shot-ghost"
              style={{ left: (100 * ghost.t0) / total + "%", width: (100 * (ghost.t1 - ghost.t0)) / total + "%" }}
            >
              {shortName(ghost.cam)} · {snap(ghost.t0).toFixed(1)}s
            </div>
          )}
        </div>
      </div>
      <div className="lane">
        <span className="jotha"><Icon name="mic" size={12} /> Jotha</span>
        <canvas ref={jRef} className="lane-track" />
      </div>
      <div className="lane">
        <span className="hez"><Icon name="mic" size={12} /> Hez</span>
        <canvas ref={hRef} className="lane-track" />
      </div>
      <div className="playhead" style={{ left: `calc(88px + (100% - 100px) * ${Math.min(1, time / total)})` }} />
    </div>
  );
}
