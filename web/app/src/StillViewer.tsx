import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "./icons";

const MIN = 1;
const MAX = 8;
const STEP = 1.25;

type View = { scale: number; x: number; y: number };
const home: View = { scale: 1, x: 0, y: 0 };

export function StillViewer({ src }: { src: string }) {
  const stage = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>(home);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);

  // Keep the picture covering the stage: pan never reveals more than the zoomed edge.
  const clamp = useCallback((v: View): View => {
    const box = stage.current?.getBoundingClientRect();
    if (!box) return v;
    const scale = Math.min(MAX, Math.max(MIN, v.scale));
    const limX = (box.width * (scale - 1)) / 2;
    const limY = (box.height * (scale - 1)) / 2;
    return { scale, x: Math.min(limX, Math.max(-limX, v.x)), y: Math.min(limY, Math.max(-limY, v.y)) };
  }, []);

  const zoomTo = useCallback((factor: number, cx = 0, cy = 0) => {
    setView((v) => {
      const scale = Math.min(MAX, Math.max(MIN, v.scale * factor));
      const k = scale / v.scale;
      return clamp({ scale, x: cx - (cx - v.x) * k, y: cy - (cy - v.y) * k });
    });
  }, [clamp]);

  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const box = el.getBoundingClientRect();
      const cx = e.clientX - box.left - box.width / 2;
      const cy = e.clientY - box.top - box.height / 2;
      zoomTo(e.deltaY < 0 ? STEP : 1 / STEP, cx, cy);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [zoomTo]);

  const percent = Math.round(view.scale * 100);

  return (
    <div className="still-viewer">
      <div
        ref={stage}
        className={"still-stage" + (view.scale > 1 ? " zoomed" : "") + (dragging ? " dragging" : "")}
        onPointerDown={(e) => {
          if (view.scale <= 1) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, ox: view.x, oy: view.y };
          setDragging(true);
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          setView((v) => clamp({ ...v, x: d.ox + e.clientX - d.x, y: d.oy + e.clientY - d.y }));
        }}
        onPointerUp={() => { drag.current = null; setDragging(false); }}
        onPointerCancel={() => { drag.current = null; setDragging(false); }}
        onDoubleClick={() => setView((v) => (v.scale > 1 ? home : clamp({ scale: 2, x: 0, y: 0 })))}
      >
        <img
          alt="Still of the playhead"
          draggable={false}
          src={src}
          style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}
        />
      </div>
      <div className="zoom-bar" role="group" aria-label="Zoom">
        <button type="button" aria-label="Zoom out" title="Zoom out" disabled={view.scale <= MIN} onClick={() => zoomTo(1 / STEP)}><Icon name="minus" size={14} /></button>
        <span className="zoom-pct" aria-live="polite">{percent}%</span>
        <button type="button" aria-label="Zoom in" title="Zoom in" disabled={view.scale >= MAX} onClick={() => zoomTo(STEP)}><Icon name="plus" size={14} /></button>
        <button type="button" aria-label="Fit to window" title="Fit to window" disabled={view.scale === 1} onClick={() => setView(home)}><Icon name="fit" size={14} /></button>
      </div>
    </div>
  );
}
