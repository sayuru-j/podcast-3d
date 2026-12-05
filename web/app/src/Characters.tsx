import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import { HOSTS, hostNamesOf, type Host, type HostNames, type Job } from "./types";

type Props = {
  job: Job;
  busy: boolean;
  onPick: (host: Host, files: File[]) => void;
  onReset: (host: Host) => void;
  onRename: (names: HostNames) => void;
};

// Each host can wear a different FBX skin. The sit-idle actions stay the standard ones.
export function Characters({ job, busy, onPick, onReset, onRename }: Props) {
  const inputs = useRef<Partial<Record<Host, HTMLInputElement | null>>>({});
  const names = hostNamesOf(job);
  const [draft, setDraft] = useState<HostNames>(() => ({
    Jotha: job.host_names?.Jotha ?? names.Jotha,
    Hez: job.host_names?.Hez ?? names.Hez,
  }));
  // Going back to the standard skin deletes the uploaded model, so it asks twice.
  const [armed, setArmed] = useState<Host | null>(null);
  useEffect(() => {
    const next = hostNamesOf(job);
    setDraft({
      Jotha: job.host_names?.Jotha ?? next.Jotha,
      Hez: job.host_names?.Hez ?? next.Hez,
    });
  }, [job.id, job.host_names?.Jotha, job.host_names?.Hez]);
  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(null), 3000);
    return () => window.clearTimeout(timer);
  }, [armed]);
  useEffect(() => { setArmed(null); }, [job.id, busy]);

  function commitName(host: Host) {
    const next = {
      ...hostNamesOf(job),
      [host]: draft[host].trim() || hostNamesOf(job)[host],
    };
    setDraft(next);
    if (next.Jotha !== names.Jotha || next.Hez !== names.Hez) onRename(next);
  }

  return (
    <>
      <h2>Characters</h2>
      <p className="hint">Name each host, then change a skin with an FBX. The actions stay the same.</p>
      {HOSTS.map((host) => {
        const entry = job.cast?.[host] ?? null;
        const label = entry ? entry.name.replace(/\.fbx$/i, "") : "Standard";
        const sure = armed === host;
        const seat = host === "Jotha" ? "jotha" : "hez";
        return (
          <div key={host} className={"cast-card " + seat + (entry ? " custom" : "")} data-host={host}>
            <input
              className="host-name"
              type="text"
              maxLength={40}
              aria-label="Character name"
              value={draft[host]}
              disabled={busy}
              onChange={(e) => setDraft((d) => ({ ...d, [host]: e.target.value }))}
              onBlur={() => commitName(host)}
              onKeyDown={(e) => {
                if (e.key === "Enter") { e.preventDefault(); (e.target as HTMLInputElement).blur(); }
              }}
            />
            <strong title={entry ? entry.name : "The standard character"}>{label}</strong>
            <div className="cast-actions">
              <button type="button" className="with-icon" disabled={busy} onClick={() => inputs.current[host]?.click()}>
                <Icon name="upload" size={13} /> Change FBX
              </button>
              {entry && (
                <button
                  type="button"
                  className={"with-icon quiet" + (sure ? " armed" : "")}
                  disabled={busy}
                  title="Put the standard character back"
                  onClick={() => {
                    if (sure) { setArmed(null); onReset(host); } else setArmed(host);
                  }}
                >
                  <Icon name={sure ? "check" : "close"} size={13} /> {sure ? "Remove skin?" : "Standard"}
                </button>
              )}
            </div>
            <input
              ref={(el) => { inputs.current[host] = el; }}
              type="file"
              accept=".fbx,.png"
              multiple
              hidden
              aria-label={draft[host] + " character FBX"}
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                e.target.value = "";
                if (files.length) onPick(host, files);
              }}
            />
          </div>
        );
      })}
    </>
  );
}
