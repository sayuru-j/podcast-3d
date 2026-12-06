export type Shot = {
  cam: string;
  move: string;
  subject: string;
  holder: string | null;
  t0: number;
  t1: number;
  move_speed?: number;   // 0.25..4, 1 = the move runs the whole shot
  hold?: boolean;        // the cut keeps this shot when the episode is recut
  punch?: number[];      // punch-in times in seconds (absolute)
};

export type Host = "Jotha" | "Hez";

export type HostNames = Record<Host, string>;

export const HOSTS: Host[] = ["Jotha", "Hez"];

export const DEFAULT_HOST_NAMES: HostNames = { Jotha: "Host A", Hez: "Host B" };

export function hostNamesOf(job: { host_names?: Partial<HostNames> | null } | null | undefined): HostNames {
  return {
    Jotha: (job?.host_names?.Jotha || "").trim() || DEFAULT_HOST_NAMES.Jotha,
    Hez: (job?.host_names?.Hez || "").trim() || DEFAULT_HOST_NAMES.Hez,
  };
}

export type Job = {
  id: string;
  jotha_name: string;
  hez_name: string;
  host_names: HostNames;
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
  performance?: Performance;
  titles?: Titles;
  captions?: CaptionCue[];
  titles_rev?: number;
  performance_rev?: number;
  render_opts?: { fast: number; lean: number; rate: FrameRate };
  /** frames a stopped preview/export left on disk; the next run resumes them when nothing changed */
  resume_frames?: Partial<Record<"preview" | "export", number>>;
  aspect?: Aspect;
  format_res?: string;
  eta_seconds?: number | null;
  last_outputs?: Partial<Record<"still" | "preview" | "export", OutputInfo>>;
  background?: Background;
  background_rev?: number;
  background_presets?: BackgroundPresetInfo[];
};

export type Background = {
  preset: string;
  hide_studio: boolean;
  uniform_scale: boolean;
  scale: number;
  sx: number;
  sy: number;
  sz: number;
  x: number;
  y: number;
  z: number;
  fbx_name: string;
};

export type BackgroundPresetInfo = {
  id: string;
  name: string;
  kind: "light" | "dark" | "dream_light" | "dream_dark" | string;
};

export const FALLBACK_BG_PRESETS: BackgroundPresetInfo[] = [
  { id: "studio", name: "Studio Dark", kind: "dark" },
  { id: "dark_void", name: "Dark Void", kind: "dark" },
  { id: "charcoal", name: "Charcoal", kind: "dark" },
  { id: "cool_night", name: "Cool Night", kind: "dark" },
  { id: "teal_stage", name: "Teal Stage", kind: "dark" },
  { id: "soft_light", name: "Soft Light", kind: "light" },
  { id: "warm_day", name: "Warm Day", kind: "light" },
  { id: "dream_dusk", name: "Dream Dusk", kind: "dream_dark" },
  { id: "dream_ember", name: "Dream Ember", kind: "dream_dark" },
  { id: "dream_aurora", name: "Dream Aurora", kind: "dream_dark" },
  { id: "dream_mist", name: "Dream Mist", kind: "dream_light" },
  { id: "dream_dawn", name: "Dream Dawn", kind: "dream_light" },
  { id: "dream_haze", name: "Dream Haze", kind: "dream_light" },
];

export const DEFAULT_BACKGROUND: Background = {
  preset: "studio",
  hide_studio: false,
  uniform_scale: true,
  scale: 1,
  sx: 1,
  sy: 1,
  sz: 1,
  x: 0,
  y: 0,
  z: 0,
  fbx_name: "",
};

export type Aspect = "16x9" | "1x1" | "9x16";

export type Performance = {
  jaw: number;
  gesture: number;
  look_partner: number;
  blink: number;
};

export const DEFAULT_PERFORMANCE: Performance = { jaw: 0.55, gesture: 1, look_partner: 0.5, blink: 1 };

export type FrameRate = "full" | "twos" | "half";

/** Output-tab speed options. fast: Eevee 8-16 samples, no raytracing, hard shadows. lean: no motion blur, small
 *  shadow maps, 1080p cap. rate: full 24 fps, twos (characters held 2 frames), half (12 fps). */
export type RenderOptions = { fast: boolean; lean: boolean; rate: FrameRate };
export const DEFAULT_RENDER_OPTIONS: RenderOptions = { fast: true, lean: true, rate: "full" };

export type Titles = {
  intro: string;
  outro: string;
  lower_thirds: boolean;
};

export type CaptionCue = {
  t0: number;
  t1: number;
  text: string;
};

export type OutputInfo = {
  path: string;
  mtime: number;
  kind: "still" | "preview" | "export";
};

export type Look = {
  key: number;
  graze: number;
  sides: number;
  amber: number;
  exposure: number;
  cove: number;    // 0 warm brown .. 1 cool gray-blue
  props: number;   // 1 shows the desk props, 0 clears the desk
  cel: number;     // 1 Spider-Verse cel shading, 0 realistic (default)
  mood: number;    // 1 mood-light look (coloured suns, hard cel, ink hull); replaces cel
  mood_sun: string;  // '#rrggbb' sun colour
  mood_key: string;  // '#rrggbb' key colour
  mood_ink: number;  // outline thickness in metres
  mood_gobo: number; // 1 sun through a window frame (one pool of light), 0 clean sun
};

export type Preset = Look & {
  id: string;
  name: string;
  builtin?: boolean;   // ships with the desk: listed first, cannot be removed
};

export const busyPhase = (phase: string) =>
  phase === "stilling" || phase === "previewing" || phase === "exporting" || phase === "analyzing" || phase === "casting";
