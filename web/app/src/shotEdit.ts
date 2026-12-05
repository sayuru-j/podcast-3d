import type { Job } from "./types";

// The cut row is one unbroken run of shots from 0 to the end of the episode.
// Every edit below returns a new run with no gaps and no overlaps.

export const MIN_SHOT = 0.5;
export const NEW_SHOT = 2;
export const CAM_MIME = "application/x-podcast3d-camera";

export type Seg = {
  cam: string;
  move: string;
  t0: number;
  t1: number;
  fresh?: boolean;
  move_speed?: number;
  hold?: boolean;
  punch?: number[];       // seconds, absolute
};

// Keeps the per-shot settings that are not the default, so a trim or a move does not lose them.
function extras(s: Seg): Pick<Seg, "move_speed" | "hold" | "punch"> {
  const out: Pick<Seg, "move_speed" | "hold" | "punch"> = {};
  if (s.move_speed !== undefined && Math.abs(s.move_speed - 1) > 1e-6) out.move_speed = s.move_speed;
  if (s.hold) out.hold = true;
  if (s.punch && s.punch.length) out.punch = [...s.punch];
  return out;
}

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const round = (n: number) => Math.round(n * 1000) / 1000;
export const snap = (n: number) => Math.round(n * 10) / 10;

export function toSegs(shots: Job["shots"]): Seg[] {
  return shots.map((s) => ({ cam: s.cam, move: s.move, t0: s.t0, t1: s.t1, ...extras(s) }));
}

export function subjectOf(cam: string) {
  const hit = cam.match(/_(\w+)$/);
  return hit ? hit[1] : "both";
}

export function toShots(segs: Seg[]): Job["shots"] {
  return segs.map((s) => ({
    cam: s.cam, move: s.move, subject: subjectOf(s.cam), holder: null, t0: s.t0, t1: s.t1,
    move_speed: s.move_speed ?? 1, hold: !!s.hold, punch: (s.punch || []).filter((p) => p >= s.t0 && p < s.t1),
  }));
}

export function toEdits(segs: Seg[]) {
  return segs.map((s) => {
    const row: { cam: string; move: string; t0: number; move_speed?: number; hold?: boolean; punch?: number[] } = {
      cam: s.cam, move: s.move, t0: round(s.t0),
    };
    if (s.move_speed !== undefined) row.move_speed = s.move_speed;
    if (s.hold !== undefined) row.hold = s.hold;
    // Only punches that still sit inside the shot; one that a trim pushed out is dropped.
    if (s.punch) row.punch = s.punch.filter((p) => p >= s.t0 - 1e-6 && p < s.t1);
    return row;
  });
}

// Where a new shot lands when dropped with its start at `at`.
export function placeSpan(at: number, total: number) {
  const len = Math.min(NEW_SHOT, total);
  const t0 = clamp(snap(at), 0, Math.max(0, total - len));
  let t1 = t0 + len;
  if (total - t1 < MIN_SHOT) t1 = total;
  return { t0, t1 };
}

// Joins any sliver shorter than the minimum onto its neighbour, then pins the run to 0..total.
function tidy(segs: Seg[], total: number) {
  const out = [...segs].sort((a, b) => a.t0 - b.t0);
  for (let guard = 0; guard < out.length * 2 + 4 && out.length > 1; guard++) {
    const i = out.findIndex((s) => !s.fresh && s.t1 - s.t0 < MIN_SHOT - 1e-6);
    if (i < 0) break;
    const s = out[i];
    if (i > 0) out[i - 1] = { ...out[i - 1], t1: s.t1 };
    else out[i + 1] = { ...out[i + 1], t0: s.t0 };
    out.splice(i, 1);
  }
  out[0] = { ...out[0], t0: 0 };
  out[out.length - 1] = { ...out[out.length - 1], t1: total };
  const fresh = out.findIndex((s) => s.fresh);
  return { segs: out.map((s) => ({ cam: s.cam, move: s.move, t0: round(s.t0), t1: round(s.t1), ...extras(s) })), index: fresh };
}

export function insertShot(segs: Seg[], cam: string, move: string, at: number, total: number) {
  const { t0, t1 } = placeSpan(at, total);
  const out: Seg[] = [];
  for (const s of segs) {
    if (s.t1 <= t0 + 1e-6 || s.t0 >= t1 - 1e-6) {
      out.push(s);
      continue;
    }
    if (s.t0 < t0 - 1e-6) out.push({ ...s, t1: t0 });
    if (s.t1 > t1 + 1e-6) out.push({ ...s, t0: t1 });
  }
  out.push({ cam, move, t0, t1, fresh: true });
  return tidy(out, total);
}

// Slides the boundary between shot i and shot i + 1.
export function moveBoundary(segs: Seg[], i: number, t: number) {
  if (i < 0 || i >= segs.length - 1) return segs;
  const at = round(clamp(snap(t), segs[i].t0 + MIN_SHOT, segs[i + 1].t1 - MIN_SHOT));
  return segs.map((s, k) => (k === i ? { ...s, t1: at } : k === i + 1 ? { ...s, t0: at } : s));
}

// The neighbour takes over the freed time, so the row stays unbroken.
export function removeShot(segs: Seg[], i: number, total: number) {
  if (segs.length < 2 || i < 0 || i >= segs.length) return { segs, index: i };
  const out = [...segs];
  const gone = out[i];
  if (i > 0) out[i - 1] = { ...out[i - 1], t1: gone.t1 };
  else out[i + 1] = { ...out[i + 1], t0: gone.t0 };
  out.splice(i, 1);
  const next = tidy(out, total);
  return { segs: next.segs, index: Math.min(i, next.segs.length - 1) };
}

export function patchShot(segs: Seg[], i: number, patch: Partial<Pick<Seg, "cam" | "move" | "move_speed" | "hold" | "punch">>) {
  return segs.map((s, k) => (k === i ? { ...s, ...patch } : s));
}

export function shotIndexAt(segs: Seg[], t: number) {
  const hit = segs.findIndex((s) => t >= s.t0 && t < s.t1);
  return hit >= 0 ? hit : segs.length - 1;
}
