import type { Host, HostNames, Job } from "./types";
import { DEFAULT_HOST_NAMES } from "./types";

export type Shot = Job["shots"][number];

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

// The nine cameras a shot can use, grouped for the palette. Item names are filled per project.
const paletteBase = [
  { label: "Set", items: [
    { cam: "CamWide", name: "Wide", sub: "40 mm" },
    { cam: "CamTwo", name: "Two-shot", sub: "38 mm" },
    { cam: "CamTable", name: "Table", sub: "40 mm" },
  ] },
  { label: "Close-up", items: [
    { cam: "CamCU_Jotha", name: "Host A", sub: "70 mm" },
    { cam: "CamCU_Hez", name: "Host B", sub: "70 mm" },
  ] },
  { label: "Medium close-up", items: [
    { cam: "CamMCU_Jotha", name: "Host A", sub: "45 mm" },
    { cam: "CamMCU_Hez", name: "Host B", sub: "45 mm" },
  ] },
  { label: "Over the shoulder", items: [
    { cam: "CamOTS_Jotha", name: "On Host A", sub: "45 mm" },
    { cam: "CamOTS_Hez", name: "On Host B", sub: "45 mm" },
  ] },
];

export const allCams = paletteBase.flatMap((g) => g.items.map((i) => i.cam));

export const moveOptions = [
  { value: "static", label: "Static" },
  { value: "push", label: "Push" },
  { value: "drift", label: "Drift" },
];

const other = (host: string) => (host === "Jotha" ? "Hez" : "Jotha");

function camHost(cam: string): Host | null {
  const hit = cam.match(/^Cam(?:MCU|CU|OTS)_(Jotha|Hez)$/);
  return hit ? (hit[1] as Host) : null;
}

function itemName(cam: string, names: HostNames) {
  const hit = cam.match(/^Cam(MCU|CU|OTS)_(Jotha|Hez)$/);
  if (!hit) return null;
  const [, kind, host] = hit;
  const label = names[host as Host];
  return kind === "OTS" ? "On " + label : label;
}

export function paletteFor(names?: HostNames | null) {
  const n = names || DEFAULT_HOST_NAMES;
  return paletteBase.map((group) => ({
    ...group,
    items: group.items.map((item) => {
      const name = itemName(item.cam, n);
      return name ? { ...item, name } : item;
    }),
  }));
}

/** @deprecated Prefer paletteFor(hostNamesOf(job)) so chip labels follow the project. */
export const palette = paletteFor(DEFAULT_HOST_NAMES);

export function describeCam(cam: string, names?: HostNames | null): { title: string; lens: number | null } {
  const n = names || DEFAULT_HOST_NAMES;
  if (cam === "CamWide") return { title: "Wide", lens: 40 };
  if (cam === "CamTwo") return { title: "Two-shot", lens: 38 };
  if (cam === "CamTable") return { title: "Table", lens: 40 };
  const hit = cam.match(/^Cam(MCU|CU|OTS)_(Jotha|Hez)$/);
  if (!hit) return { title: cam, lens: null };
  const [, kind, host] = hit;
  const self = n[host as Host];
  const peer = n[other(host) as Host];
  if (kind === "CU") return { title: "Close-up · " + self, lens: 70 };
  if (kind === "MCU") return { title: "Medium close-up · " + self, lens: 45 };
  return { title: "Over " + peer + "'s shoulder · on " + self, lens: 45 };
}

export function shortCamName(cam: string, names?: HostNames | null) {
  const n = names || DEFAULT_HOST_NAMES;
  if (cam === "CamWide") return "Wide";
  if (cam === "CamTwo") return "Two";
  if (cam === "CamTable") return "Table";
  const hit = cam.match(/^Cam(MCU|CU|OTS)_(Jotha|Hez)$/);
  if (!hit) return cam.replace("Cam", "").replace("_", " ");
  const [, kind, host] = hit;
  const self = n[host as Host];
  if (kind === "CU") return "CU " + self;
  if (kind === "MCU") return "MCU " + self;
  return "OTS " + self;
}

export function summarizeCut(shots: Shot[], names?: HostNames | null) {
  const rows = new Map<string, { cam: string; title: string; lens: number | null; count: number; seconds: number }>();
  for (const s of shots) {
    const row = rows.get(s.cam) ?? { cam: s.cam, ...describeCam(s.cam, names), count: 0, seconds: 0 };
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

export function seatClass(cam: string) {
  const host = camHost(cam);
  return host ? host.toLowerCase() : "both";
}
