export type Shot = {
  cam: string;
  move: string;
  subject: string;
  holder: string | null;
  t0: number;
  t1: number;
};

export type Job = {
  id: string;
  jotha_name: string;
  hez_name: string;
  title: string;
  seconds: number;
  fps: number;
  frames: number;
  shots: Shot[];
  phase: string;
  progress: string;
  error: string;
  preview_ready: boolean;
  export_ready: boolean;
  still_ready: boolean;
  still_seconds: number;
  still_rev: number;
  chunks_done: number;
  chunks_total: number;
  progress_pct?: number;
  log_tail: string[];
  created: number;
  shots_edited: boolean;
  shots_rev: number;
  shot_style: string;
  preview_stale: boolean;
  export_stale: boolean;
  cast: Record<Host, { name: string } | null>;
  cast_rev: number;
  look: Look | null;
};

export type Host = "Jotha" | "Hez";

export type Look = {
  key: number;
  graze: number;
  sides: number;
  amber: number;
  exposure: number;
};

export type Preset = Look & {
  id: string;
  name: string;
  builtin?: boolean;   // ships with the desk: listed first, cannot be removed
};

export const busyPhase = (phase: string) =>
  phase === "stilling" || phase === "previewing" || phase === "exporting" || phase === "analyzing" || phase === "casting";
