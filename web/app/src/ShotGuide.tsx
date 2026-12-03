import { Icon } from "./icons";
import { activeCam, cameraMoves, describeCam, moveOptions, palette, shotTypes, summarizeCut } from "./shots";
import type { Job } from "./types";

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
  onPatch: (patch: { cam?: string; move?: string }) => void;
  onDelete: () => void;
  onReset: () => void;
}) {
  const rows = job ? summarizeCut(job.shots) : [];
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
                <b className="ink">{describeCam(pick.cam).title}</b> · {pick.t0.toFixed(1)}–{pick.t1.toFixed(1)}s ({(pick.t1 - pick.t0).toFixed(1)}s)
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
