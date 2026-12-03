const $ = (id) => document.getElementById(id);
const files = { jotha: null, hez: null };
let job = null;
let waves = { jotha: null, hez: null };
let playing = false;
let poll = null;

const audio = {
  jotha: new Audio(),
  hez: new Audio(),
};
audio.jotha.preload = "auto";
audio.hez.preload = "auto";

function clock(t) {
  if (!isFinite(t) || t < 0) t = 0;
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return m + ":" + s.toFixed(1).padStart(4, "0");
}

function say(text, bad) {
  $("note").textContent = bad ? "" : (text || "");
  $("err").hidden = !bad;
  $("err").textContent = bad ? text : "";
}

function bindDrop(who) {
  const zone = $("drop-" + who);
  const input = $("file-" + who);
  input.addEventListener("change", () => take(who, input.files[0]));
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("hot"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("hot"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("hot");
    take(who, e.dataTransfer.files[0]);
  });
}

function take(who, file) {
  if (!file) return;
  files[who] = file;
  $("name-" + who).textContent = file.name;
  $("drop-" + who).classList.add("has");
  $("analyze").disabled = !(files.jotha && files.hez);
}

bindDrop("jotha");
bindDrop("hez");

async function health() {
  try {
    const h = await (await fetch("/api/health")).json();
    const bits = [];
    bits.push(h.blender ? "Blender ready" : "Blender not found");
    bits.push(h.ffmpeg ? "ffmpeg ready" : "ffmpeg not found");
    if (h.busy) bits.push("a render is running");
    $("health").textContent = bits.join(" · ");
  } catch (e) {
    $("health").textContent = "the desk server is not responding";
  }
}

$("analyze").addEventListener("click", async () => {
  if (!files.jotha || !files.hez) return;
  $("analyze").disabled = true;
  say("Reading both tracks and cutting the episode…");
  const body = new FormData();
  body.append("jotha", files.jotha, files.jotha.name);
  body.append("hez", files.hez, files.hez.name);
  try {
    const res = await fetch("/api/jobs", { method: "POST", body });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "could not read the tracks");
    await openJob(data);
    history.replaceState(null, "", "/?job=" + data.id);
  } catch (e) {
    say(e.message, true);
  } finally {
    $("analyze").disabled = !(files.jotha && files.hez);
  }
});

async function openJob(data) {
  job = data;
  stopPoll();
  $("board").hidden = false;
  $("actions").hidden = false;
  $("meta").textContent = data.frames + " frames · " + data.shots.length + " shots";
  $("name-jotha").textContent = data.jotha_name;
  $("name-hez").textContent = data.hez_name;
  say(data.jotha_name + "  +  " + data.hez_name);
  drawShots();
  audio.jotha.src = "/api/jobs/" + data.id + "/audio/jotha";
  audio.hez.src = "/api/jobs/" + data.id + "/audio/hez";
  try {
    waves.jotha = await decode("/api/jobs/" + data.id + "/audio/jotha");
    waves.hez = await decode("/api/jobs/" + data.id + "/audio/hez");
  } catch (e) {
    say("the cut is ready, but the waveform could not be drawn: " + e.message, true);
  }
  paint();
  showMedia();
  if (data.phase === "previewing" || data.phase === "exporting" || data.phase === "stilling") watch();
  else showLog(data);
}

function duration() {
  if (!job) return 0;
  return Math.max(job.seconds || 0, audio.jotha.duration || 0, audio.hez.duration || 0);
}

function drawShots() {
  const host = $("shots");
  host.innerHTML = "";
  const total = job.seconds || 1;
  for (const s of job.shots) {
    const el = document.createElement("div");
    el.className = "shot " + (s.subject === "Jotha" || s.subject === "Hez" ? s.subject.toLowerCase() : "both");
    el.style.left = (100 * s.t0 / total) + "%";
    el.style.width = Math.max(0.4, 100 * (s.t1 - s.t0) / total) + "%";
    el.textContent = s.cam.replace("Cam", "") + " · " + s.move;
    el.title = s.cam + "  " + s.t0.toFixed(1) + "–" + s.t1.toFixed(1) + "s  " + (s.holder || "");
    host.appendChild(el);
  }
}

async function decode(url) {
  const ctx = new AudioContext();
  const buf = await ctx.decodeAudioData(await (await fetch(url)).arrayBuffer());
  await ctx.close();
  return buf.getChannelData(0).slice();
}

function paint() {
  for (const who of ["jotha", "hez"]) {
    const canvas = $("wave-" + who);
    const width = canvas.parentElement.clientWidth - 72;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(300, width) * dpr;
    canvas.height = 72 * dpr;
    canvas.style.width = Math.max(300, width) + "px";
    canvas.style.height = "72px";
    const g = canvas.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const data = waves[who];
    if (!data) continue;
    const w = canvas.clientWidth;
    const step = Math.max(1, Math.floor(data.length / w));
    const peaks = new Array(w);
    let loudest = 0.0001;
    for (let x = 0; x < w; x++) {
      let peak = 0;
      const a = x * step;
      for (let i = 0; i < step; i += 4) peak = Math.max(peak, Math.abs(data[a + i] || 0));
      peaks[x] = peak;
      if (peak > loudest) loudest = peak;
    }
    g.clearRect(0, 0, w, 72);
    g.fillStyle = who === "jotha" ? "#e2a15a" : "#3fbfb8";
    for (let x = 0; x < w; x++) {
      const h = Math.max(1, (peaks[x] / loudest) * 64);
      g.globalAlpha = peaks[x] / loudest > 0.18 ? 1 : 0.4;
      g.fillRect(x, (72 - h) / 2, 1, h);
    }
    g.globalAlpha = 1;
  }
  placeHead();
}

function now() {
  return audio.jotha.currentTime || audio.hez.currentTime || 0;
}

function shotAt(t) {
  if (!job || !job.shots || !job.shots.length) return "";
  const hit = job.shots.find((s) => t >= s.t0 && t < s.t1) || job.shots[job.shots.length - 1];
  return hit.cam.replace("Cam", "") + " · " + hit.move;
}

function placeHead() {
  const total = duration() || 1;
  const track = $("wave-jotha");
  const left = 72 + (track.clientWidth * Math.min(1, now() / total));
  $("playhead").style.left = left + "px";
  $("time").textContent = clock(now()) + " / " + clock(total);
  const here = now();
  const shot = shotAt(here);
  $("still-at").textContent = "Playhead " + clock(here) + (shot ? " · " + shot : "");
}

function seek(clientX) {
  const rect = $("wave-jotha").getBoundingClientRect();
  const t = duration() * Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  audio.jotha.currentTime = Math.min(t, audio.jotha.duration || t);
  audio.hez.currentTime = Math.min(t, audio.hez.duration || t);
  placeHead();
}

$("timeline").addEventListener("pointerdown", (e) => seek(e.clientX));
$("play").addEventListener("click", async () => {
  if (!job) return;
  if (playing) {
    audio.jotha.pause();
    audio.hez.pause();
    playing = false;
    $("play").textContent = "Play";
    return;
  }
  try {
    await Promise.all([audio.jotha.play(), audio.hez.play()]);
    playing = true;
    $("play").textContent = "Pause";
  } catch (e) {
    say("the browser blocked playback: " + e.message, true);
  }
});

function tick() {
  if (playing && audio.jotha.paused && audio.hez.paused) {
    playing = false;
    $("play").textContent = "Play";
  }
  if (job) placeHead();
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
window.addEventListener("resize", () => { if (job) paint(); });

function showLog(data) {
  const lines = data.log_tail || [];
  $("log").hidden = !lines.length && !data.progress;
  $("log").textContent = (data.progress ? data.progress + "\n" : "") + lines.join("\n");
  if (data.error) say(data.error, true);
}

function showMedia() {
  const video = $("preview");
  if (job.preview_ready) {
    video.hidden = false;
    const src = "/api/jobs/" + job.id + "/file/preview";
    if (!video.src.includes(src)) video.src = src;
  }
  const link = $("download");
  if (job.export_ready) {
    link.hidden = false;
    link.href = "/api/jobs/" + job.id + "/file/export";
    link.download = "Podcast3D-" + job.id + ".mp4";
  }
  const img = $("still");
  if (job.still_ready) {
    img.hidden = false;
    const src = "/api/jobs/" + job.id + "/file/still?v=" + (job.still_rev || 1);
    if (img.getAttribute("src") !== src) img.src = src;
  }
}

function buttons(busy) {
  $("still-go").disabled = busy;
  $("preview-go").disabled = busy;
  $("export-go").disabled = busy;
  $("still-go").textContent = busy && job.phase === "stilling" ? "Rendering still…" : "Render still";
  $("preview-go").textContent = busy && job.phase === "previewing" ? "Rendering preview…" : "Render preview";
  $("export-go").textContent = busy && job.phase === "exporting" ? "Exporting…" : "Export MP4";
}

function watch() {
  stopPoll();
  buttons(true);
  poll = setInterval(async () => {
    const data = await (await fetch("/api/jobs/" + job.id)).json();
    job = data;
    showLog(data);
    const busy = data.phase === "previewing" || data.phase === "exporting" || data.phase === "stilling";
    buttons(busy);
    if (!busy) {
      stopPoll();
      showMedia();
      if (!data.error) say(data.progress || "ready");
      health();
    }
  }, 2000);
}

function stopPoll() {
  if (poll) clearInterval(poll);
  poll = null;
}

async function start(kind, payload) {
  say(kind === "preview" ? "Starting the low-res preview…" : kind === "still" ? "Rendering the still…" : "Starting the export…");
  const res = await fetch("/api/jobs/" + job.id + "/" + kind, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    say(data.error || "could not start", true);
    return;
  }
  job = data;
  job.phase = kind === "preview" ? "previewing" : kind === "still" ? "stilling" : "exporting";
  watch();
  health();
}

$("still-go").addEventListener("click", () => {
  if (!job) return;
  start("still", { seconds: now(), samples: Number($("still-samples").value) || 16 });
});

$("preview-go").addEventListener("click", () => {
  if (!job) return;
  start("preview", { seconds: Number($("preview-seconds").value) || 8 });
});
$("export-go").addEventListener("click", () => {
  if (!job) return;
  start("export", {
    res: $("export-res").value,
    samples: Number($("export-samples").value) || 8,
    seconds: Number($("export-seconds").value) || 0,
    cycles: $("export-cycles").checked,
  });
});

const params = new URLSearchParams(location.search);
if (params.get("job")) {
  fetch("/api/jobs/" + params.get("job")).then(async (res) => {
    if (!res.ok) return;
    await openJob(await res.json());
  });
}
health();
