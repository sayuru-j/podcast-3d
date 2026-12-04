import type { Job } from "./types";

export type Shot = Job["shots"][number];

// Mirrors the camera rig in scripts/build_scene.py (lenses) and the moves in scripts/render_chunk.py.
// Whole-episode cuts. The desk rebuilds the shot list from the two voices.
export const cutStyles = [
  { id: "podcast", name: "Podcast", blurb: "Locked-off. A two-shot, then a medium shot of whoever is talking." },
  { id: "cinematic", name: "Cinematic", blurb: "Shorter cuts, over-the-shoulder angles, and slow pushes." },
  { id: "interview", name: "Interview", blurb: "Stays close on the person speaking." },
  { id: "wide", name: "Wide", blurb: "Holds the wide shot and the two-shot." },
];

export const shotTypes = [
  { name: "Wide", cams: "Whole set", lens: 40, shows: "Both hosts and the desk. Every cut opens on a slow push-in for its first 3 seconds." },
  { name: "Two-shot", cams: "Both hosts", lens: 38, shows: "Both hosts from a low angle, with the feet kept in frame." },
  { name: "Table", cams: "Desk", lens: 40, shows: "Low and close to the desk, for the mics, mug, and papers." },
  { name: "Medium close-up", cams: "Per host", lens: 45, shows: "One host from the chest up, from the front three-quarter side." },
  { name: "Close-up", cams: "Per host", lens: 70, shows: "One host's face and shoulders, framed tight." },
  { name: "Over-the-shoulder", cams: "Per host", lens: 45, shows: "Past the other host's shoulder, framing the host who is speaking." },
];

export const cameraMoves = [
  { name: "Push", shows: "Creeps toward the subject, about a tenth of the distance over the shot." },
  { name: "Drift", shows: "Slides sideways a little, with a light handheld float on top." },
  { name: "Static", shows: "Holds still." },
];

// The nine cameras a shot can use, grouped for the palette.
export const palette = [
  { label: "Set", items: [
    { cam: "CamWide", name: "Wide", sub: "40 mm" },
    { cam: "CamTwo", name: "Two-shot", sub: "38 mm" },
    { cam: "CamTable", name: "Table", sub: "40 mm" },
  ] },
  { label: "Close-up", items: [
    { cam: "CamCU_Jotha", name: "Jotha", sub: "70 mm" },
    { cam: "CamCU_Hez", name: "Hez", sub: "70 mm" },
  ] },
  { label: "Medium close-up", items: [
    { cam: "CamMCU_Jotha", name: "Jotha", sub: "45 mm" },
    { cam: "CamMCU_Hez", name: "Hez", sub: "45 mm" },
  ] },
  { label: "Over the shoulder", items: [
    { cam: "CamOTS_Jotha", name: "On Jotha", sub: "45 mm" },
    { cam: "CamOTS_Hez", name: "On Hez", sub: "45 mm" },
  ] },
];

export const allCams = palette.flatMap((g) => g.items.map((i) => i.cam));

export const moveOptions = [
  { value: "static", label: "Static" },
  { value: "push", label: "Push" },
  { value: "drift", label: "Drift" },
];

const other = (host: string) => (host === "Jotha" ? "Hez" : "Jotha");

export function describeCam(cam: string): { title: string; lens: number | null } {
  if (cam === "CamWide") return { title: "Wide", lens: 40 };
  if (cam === "CamTwo") return { title: "Two-shot", lens: 38 };
  if (cam === "CamTable") return { title: "Table", lens: 40 };
  const hit = cam.match(/^Cam(MCU|CU|OTS)_(\w+)$/);
  if (!hit) return { title: cam, lens: null };
  const [, kind, host] = hit;
  if (kind === "CU") return { title: "Close-up · " + host, lens: 70 };
  if (kind === "MCU") return { title: "Medium close-up · " + host, lens: 45 };
  return { title: "Over " + other(host) + "'s shoulder · on " + host, lens: 45 };
}

export function summarizeCut(shots: Shot[]) {
  const rows = new Map<string, { cam: string; title: string; lens: number | null; count: number; seconds: number }>();
  for (const s of shots) {
    const row = rows.get(s.cam) ?? { cam: s.cam, ...describeCam(s.cam), count: 0, seconds: 0 };
    row.count += 1;
    row.seconds += s.t1 - s.t0;
    rows.set(s.cam, row);
  }
  return [...rows.values()];
}

export function activeCam(shots: Shot[], t: number) {
  const hit = shots.find((s) => t >= s.t0 && t < s.t1) || shots[shots.length - 1];
  return hit?.cam ?? "";
}
