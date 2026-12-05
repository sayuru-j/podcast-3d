import { useState } from "react";
import { Icon } from "./icons";
import type { Job } from "./types";

const audioTypes = "audio/*,.wav,.mp3,.m4a,.flac,.ogg";

export const projectTitle = (row: Job) => (row.title || row.jotha_name.replace(/\.[^.]+$/, "")).trim();

export function Home({
  jobs,
  reading,
  err,
  onOpen,
  onCreate,
  onRename,
  onRemove,
}: {
  jobs: Job[];
  reading: boolean;
  err: string;
  onOpen: (job: Job) => void;
  onCreate: (title: string, jotha: File, hez: File, hosts: { jotha: string; hez: string }) => void;
  onRename: (job: Job, title: string) => Promise<boolean>;
  onRemove: (job: Job) => Promise<void>;
}) {
  const [title, setTitle] = useState("");
  const [hostA, setHostA] = useState("");
  const [hostB, setHostB] = useState("");
  const [jotha, setJotha] = useState<File | null>(null);
  const [hez, setHez] = useState<File | null>(null);
  const [editingId, setEditingId] = useState("");
  const [draft, setDraft] = useState("");
  const [confirmId, setConfirmId] = useState("");

  const ready = !!jotha && !!hez && !reading;

  return (
    <main className="home">
      <section className="home-new">
        <h2>New project</h2>
        <p>Name the episode and both hosts, add one track each, and the desk cuts it for you.</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (jotha && hez && ready) onCreate(title.trim(), jotha, hez, { jotha: hostA.trim(), hez: hostB.trim() });
          }}
        >
          <label className="field">
            <span>Project name</span>
            <input type="text" maxLength={60} placeholder="Episode 12" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label className="field">
            <span>First host</span>
            <input type="text" maxLength={40} placeholder="Host A" value={hostA} onChange={(e) => setHostA(e.target.value)} />
          </label>
          <label className="drop jotha">
            <span><Icon name="mic" size={13} /> Track</span>
            <strong>{jotha?.name || "Choose their track"}</strong>
            <input type="file" accept={audioTypes} onChange={(e) => setJotha(e.target.files?.[0] || null)} />
          </label>
          <label className="field">
            <span>Second host</span>
            <input type="text" maxLength={40} placeholder="Host B" value={hostB} onChange={(e) => setHostB(e.target.value)} />
          </label>
          <label className="drop hez">
            <span><Icon name="mic" size={13} /> Track</span>
            <strong>{hez?.name || "Choose their track"}</strong>
            <input type="file" accept={audioTypes} onChange={(e) => setHez(e.target.files?.[0] || null)} />
          </label>
          <button type="submit" className="primary with-icon wide" disabled={!ready}>
            <Icon name="plus" size={15} />
            {reading ? "Creating…" : "Create project"}
          </button>
        </form>
        {err && <p className="home-err">{err}</p>}
      </section>

      <section className="home-list">
        <h2>Projects</h2>
        {!jobs.length && <p className="home-empty">No projects yet. Create the first one on the left.</p>}
        <ul className="projects">
          {jobs.map((row) => (
            <li key={row.id} className={"project" + (editingId === row.id || confirmId === row.id ? " open" : "")}>
              <button type="button" className="project-open" onClick={() => onOpen(row)} aria-label={"Open " + projectTitle(row)}>
                <span className="thumb">
                  {row.still_ready ? (
                    <img src={"/api/jobs/" + row.id + "/file/still?v=" + (row.still_rev || 1)} alt="" loading="lazy" />
                  ) : (
                    <Icon name="film" size={26} />
                  )}
                </span>
              </button>
              <div className="project-info">
                {editingId === row.id ? (
                  <form
                    id={"rename-" + row.id}
                    onSubmit={(e) => {
                      e.preventDefault();
                      void onRename(row, draft).then((done) => done && setEditingId(""));
                    }}
                  >
                    <input
                      type="text"
                      value={draft}
                      maxLength={60}
                      autoFocus
                      aria-label={"Name for " + projectTitle(row)}
                      onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Escape") setEditingId(""); }}
                    />
                  </form>
                ) : confirmId === row.id ? (
                  <b className="confirm">Delete {projectTitle(row)}?</b>
                ) : (
                  <>
                    <b>{projectTitle(row)}</b>
                    <small>
                      {(row.host_names?.Jotha || "Host A") + " · " + (row.host_names?.Hez || "Host B")}
                      {" · "}
                      {row.seconds.toFixed(1)}s · {row.shots.length} shots{row.shots_edited ? " · edited" : ""} ·{" "}
                      {new Date(row.created * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                    </small>
                  </>
                )}
              </div>
              <div className="project-actions">
                {confirmId === row.id ? (
                  <>
                    <button type="button" className="icon-btn danger" onClick={() => onRemove(row).then(() => setConfirmId(""))}>Delete</button>
                    <button type="button" className="icon-btn text" onClick={() => setConfirmId("")}>Keep</button>
                  </>
                ) : (
                  <>
                    <button
                      type={editingId === row.id ? "submit" : "button"}
                      form={editingId === row.id ? "rename-" + row.id : undefined}
                      className="icon-btn"
                      aria-label={editingId === row.id ? "Save name" : "Rename " + projectTitle(row)}
                      onClick={() => {
                        if (editingId !== row.id) {
                          setEditingId(row.id);
                          setDraft(projectTitle(row));
                          setConfirmId("");
                        }
                      }}
                    >
                      <Icon name={editingId === row.id ? "check" : "pencil"} size={13} />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={"Delete " + projectTitle(row)}
                      onClick={() => { setConfirmId(row.id); setEditingId(""); }}
                    >
                      <Icon name="trash" size={13} />
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
