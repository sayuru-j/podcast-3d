import type { Aspect, Background, CaptionCue, Host, HostNames, Job, Look, Performance, Preset, RenderOptions, Titles } from "./types";
import { hostNamesOf } from "./types";
import { shortCamName } from "./shots";

async function read<T>(res: Response): Promise<T> {
  const data = (await res.json()) as T & { error?: string };
  if (!res.ok) throw new Error(data.error || "the desk could not do that");
  return data;
}

export const api = {
  health: () => fetch("/api/health").then((r) => read<{ blender: string | null; ffmpeg: boolean; busy: boolean }>(r)),
  jobs: () => fetch("/api/jobs").then((r) => read<Job[]>(r)),
  job: (id: string) => fetch("/api/jobs/" + id).then((r) => read<Job>(r)),
  look: () => fetch("/api/look").then((r) => read<Look>(r)),
  presets: () => fetch("/api/presets").then((r) => read<Preset[]>(r)),
  savePreset: (name: string, look: Look) =>
    fetch("/api/presets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, ...look }),
    }).then((r) => read<Preset[]>(r)),
  deletePreset: (id: string) => fetch("/api/presets/" + id, { method: "DELETE" }).then((r) => read<Preset[]>(r)),
  renameJob: (id: string, title: string) =>
    fetch("/api/jobs/" + id, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }).then((r) => read<Job>(r)),
  renameHosts: (id: string, names: HostNames) =>
    fetch("/api/jobs/" + id + "/hosts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(names),
    }).then((r) => read<Job>(r)),
  deleteJob: (id: string) => fetch("/api/jobs/" + id, { method: "DELETE" }).then((r) => read<{ ok: boolean }>(r)),
  saveShots: (id: string, shots: { cam: string; move: string; t0: number; move_speed?: number; hold?: boolean; punch?: number[] }[]) =>
    fetch("/api/jobs/" + id + "/shots", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shots }),
    }).then((r) => read<Job>(r)),
  resetShots: (id: string) => fetch("/api/jobs/" + id + "/shots", { method: "DELETE" }).then((r) => read<Job>(r)),
  applyStyle: (id: string, style: string) =>
    fetch("/api/jobs/" + id + "/style", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style }),
    }).then((r) => read<Job>(r)),
  setCharacter: (id: string, host: Host, files: File[]) => {
    const body = new FormData();
    for (const file of files) body.append("files", file, file.name);
    return fetch("/api/jobs/" + id + "/cast/" + host, { method: "POST", body }).then((r) => read<Job>(r));
  },
  resetCharacter: (id: string, host: Host) =>
    fetch("/api/jobs/" + id + "/cast/" + host, { method: "DELETE" }).then((r) => read<Job>(r)),
  create: (title: string, jotha: File, hez: File, hosts?: { jotha?: string; hez?: string }) => {
    const body = new FormData();
    body.append("title", title);
    body.append("jotha", jotha, jotha.name);
    body.append("hez", hez, hez.name);
    if (hosts?.jotha) body.append("jotha_host", hosts.jotha);
    if (hosts?.hez) body.append("hez_host", hosts.hez);
    return fetch("/api/jobs", { method: "POST", body }).then((r) => read<Job>(r));
  },
  still: (id: string, seconds: number, aspect?: Aspect) =>
    fetch("/api/jobs/" + id + "/still", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds, samples: 16, aspect }),
    }).then((r) => read<Job>(r)),
  saveLook: (id: string, look: Look) =>
    fetch("/api/jobs/" + id + "/look-save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(look),
    }).then((r) => read<Job>(r)),
  lookStill: (id: string, look: Look, seconds: number, aspect?: Aspect) =>
    fetch("/api/jobs/" + id + "/look", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...look, seconds, samples: 16, aspect }),
    }).then((r) => read<Job>(r)),
  preview: (id: string, seconds: number, aspect?: Aspect) =>
    fetch("/api/jobs/" + id + "/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds, aspect }),
    }).then((r) => read<Job>(r)),
  exportJob: (id: string, res: string, samples: number, seconds: number, cycles: boolean, aspect?: Aspect) =>
    fetch("/api/jobs/" + id + "/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ res, samples, seconds, cycles, aspect }),
    }).then((r) => read<Job>(r)),
  setPerformance: (id: string, knobs: Partial<Performance>) =>
    fetch("/api/jobs/" + id + "/performance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(knobs),
    }).then((r) => read<Job>(r)),
  setRenderOptions: (id: string, opts: Partial<RenderOptions>) =>
    fetch("/api/jobs/" + id + "/render-options", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(opts),
    }).then((r) => read<Job>(r)),
  setTitles: (id: string, titles: Partial<Titles>) =>
    fetch("/api/jobs/" + id + "/titles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(titles),
    }).then((r) => read<Job>(r)),
  // Send either the cue list or a pasted block ("0:05 Hello" / "0:05-0:09 Hello" / "5.5 Hello" per line).
  setCaptions: (id: string, input: { captions: CaptionCue[] } | { paste: string }) =>
    fetch("/api/jobs/" + id + "/captions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }).then((r) => read<Job>(r)),
  cancelJob: (id: string) =>
    fetch("/api/jobs/" + id + "/cancel", { method: "POST" }).then((r) => read<Job>(r)),
  punchAt: (id: string, seconds: number) =>
    fetch("/api/jobs/" + id + "/punch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds }),
    }).then((r) => read<Job>(r)),
  setBackground: (id: string, bg: Partial<Background>) =>
    fetch("/api/jobs/" + id + "/background", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bg),
    }).then((r) => read<Job>(r)),
  applyBackground: (id: string, bg: Partial<Background>, seconds: number, aspect?: Aspect) =>
    fetch("/api/jobs/" + id + "/background", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...bg, apply: true, seconds, samples: 16, aspect }),
    }).then((r) => read<Job>(r)),
  uploadBackground: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return fetch("/api/jobs/" + id + "/background", { method: "POST", body }).then((r) => read<Job>(r));
  },
  clearBackgroundFbx: (id: string) =>
    fetch("/api/jobs/" + id + "/background", { method: "DELETE" }).then((r) => read<Job>(r)),
};

export function clock(t: number) {
  if (!Number.isFinite(t) || t < 0) t = 0;
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return m + ":" + s.toFixed(1).padStart(4, "0");
}

export function shotAt(job: Job, t: number) {
  const hit = job.shots.find((s) => t >= s.t0 && t < s.t1) || job.shots[job.shots.length - 1];
  if (!hit) return "";
  return shortCamName(hit.cam, hostNamesOf(job)) + " · " + hit.move;
}
