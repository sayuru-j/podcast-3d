import { useEffect, useState } from "react";
import { Icon } from "./icons";
import { activeCam, cameraMoves, describeCam, moveOptions, paletteFor, shotTypes, summarizeCut } from "./shots";
import { hostNamesOf, type Job } from "./types";

export type ShotPatch = { cam?: string; move?: string; move_speed?: number; hold?: boolean; punch?: number[] };

// Speed is a log scale (0.25x .. 4x) so 1x sits in the middle. The change is sent when the thumb is released.
function SpeedField({ value, disabled, onCommit }: { value: number; disabled: boolean; onCommit: (v: number) => void }) {
  const [draft, setDraft] = useState(Math.log2(value));
  useEffect(() => setDraft(Math.log2(value)), [value]);
  const speed = Math.pow(2, draft);
  const send = () => {
    const next = Math.round(speed * 100) / 100;
    if (Math.abs(next - value) > 1e-6) onCommit(next);
  };
  return (
    <label className="field">
      <span>Move speed · {speed.toFixed(2)}×</span>
      <input
        type="range"
        className="speed"
        min={-2}
        max={2}
        step={0.05}
        value={draft}
        disabled={disabled}
        onChange={(e) => setDraft(Number(e.target.value))}
        onPointerUp={send}
        onKeyUp={send}
        onBlur={send}
      />
      <small>Above 1× the push or drift ends early and holds; below 1× it only gets part-way.</small>
    </label>
  );
}

export function ShotGuide({
  job,
  time,
  selected,
  locked,
  onPatch,
  onDelete,
  onReset,
}: {
  job: Job | null;
  time: number;
  selected: number;
  locked: boolean;
  onPatch: (patch: ShotPatch) => void;
  onDelete: () => void;
  onReset: () => void;
}) {
  const names = hostNamesOf(job);
  const palette = paletteFor(names);
  const rows = job ? summarizeCut(job.shots, names) : [];
  const live = job ? activeCam(job.shots, time) : "";
  const pick = job && selected >= 0 ? job.shots[selected] : null;

  return (
    <div className="panel">
      {job && (
        <section className="group">
          <h2>Selected shot</h2>
          {!pick && <p>Click a shot on the Cut row to change its camera or move. Drag a camera from the Shots list onto the row to add one.</p>}
          {pick && (
            <>
              <p>
                <b className="ink">{describeCam(pick.cam, names).title}</b> · {pick.t0.toFixed(1)}–{pick.t1.toFixed(1)}s ({(pick.t1 - pick.t0).toFixed(1)}s)
              </p>
              <label className="field">
                <span>Camera</span>
                <select value={pick.cam} disabled={locked} onChange={(e) => onPatch({ cam: e.target.value })}>
                  {palette.map((g) => (
                    <optgroup key={g.label} label={g.label}>
                      {g.items.map((i) => (
                        <option key={i.cam} value={i.cam}>{g.label === "Set" ? i.name : g.label + " · " + i.name}</option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </label>
              <div className="field">
                <span>Move</span>
                <div className="segmented fill" role="group" aria-label="Camera move">
                  {moveOptions.map((m) => (
                    <button key={m.value} type="button" className={"seg " + (pick.move === m.value ? "on" : "")} disabled={locked} onClick={() => onPatch({ move: m.value })}>
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>
              <SpeedField value={pick.move_speed ?? 1} disabled={locked || pick.move === "static"} onCommit={(v) => onPatch({ move_speed: v })} />
              <label className="check">
                <input type="checkbox" checked={!!pick.hold} disabled={locked} onChange={(e) => onPatch({ hold: e.target.checked })} />
                Hold this shot (survives a recut, keeps its lower-third up)
              </label>
              <div className="field">
                <span>Punch-in · {(pick.punch || []).length ? (pick.punch || []).map((p) => p.toFixed(1) + "s").join(", ") : "none"}</span>
                <div className="field-row">
                  <button
                    type="button"
                    disabled={locked || time < pick.t0 || time >= pick.t1}
                    title={time >= pick.t0 && time < pick.t1 ? "Zoom in from the playhead to the end of the shot" : "Move the playhead onto this shot first"}
                    onClick={() => onPatch({ punch: [...(pick.punch || []), Math.round(time * 1000) / 1000] })}
                  >
                    Punch at playhead
                  </button>
                  <button type="button" disabled={locked || !(pick.punch || []).length} onClick={() => onPatch({ punch: [] })}>Clear punches</button>
                </div>
              </div>
              <button type="button" className="with-icon wide" disabled={locked || job.shots.length < 2} onClick={onDelete}>
                <Icon name="trash" size={14} /> Delete shot
              </button>
            </>
          )}
          {job.shots_edited && (
            <button type="button" className="with-icon wide" disabled={locked} onClick={onReset}>
              <Icon name="scissors" size={14} /> Reset to the auto cut
            </button>
          )}
        </section>
      )}

      <section className="group">
        <h2>Shot types</h2>
        <p>Each camera setup the cut can switch to.</p>
        <ul className="guide-list">
          {shotTypes.map((t) => (
            <li key={t.name} className="guide-card">
              <div className="guide-head">
                <b>{t.name}</b>
                <span className="lens">{t.lens} mm</span>
              </div>
              <small>{t.cams}</small>
              <p>{t.shows}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="group">
        <h2>Camera moves</h2>
        <ul className="guide-list">
          {cameraMoves.map((m) => (
            <li key={m.name} className="guide-card">
              <div className="guide-head"><b>{m.name}</b></div>
              <p>{m.shows}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="group">
        <h2>In this cut</h2>
        {!job && <p>Open a cut to see which shots it uses.</p>}
        {job && (
          <ul className="guide-list">
            {rows.map((r) => (
              <li key={r.cam} className={"guide-row" + (r.cam === live ? " on" : "")}>
                <span className="guide-title">{r.title}</span>
                <span className="muted">{r.count}×</span>
                <span className="muted">{r.seconds.toFixed(1)}s</span>
              </li>
            ))}
          </ul>
        )}
        {job && <p className="hint">The highlighted shot is under the playhead.</p>}
      </section>
    </div>
  );
}
