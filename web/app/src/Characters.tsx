import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import type { Host, Job } from "./types";

const HOSTS: Host[] = ["Jotha", "Hez"];

type Props = {
  job: Job;
  busy: boolean;
  onPick: (host: Host, files: File[]) => void;
  onReset: (host: Host) => void;
};

// Each host can wear a different FBX skin. The sit-idle actions stay the standard ones.
export function Characters({ job, busy, onPick, onReset }: Props) {
  const inputs = useRef<Partial<Record<Host, HTMLInputElement | null>>>({});
  // Going back to the standard skin deletes the uploaded model, so it asks twice.
  const [armed, setArmed] = useState<Host | null>(null);
  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(null), 3000);
    return () => window.clearTimeout(timer);
  }, [armed]);
  useEffect(() => { setArmed(null); }, [job.id, busy]);
  return (
    <>
      <h2>Characters</h2>
      <p className="hint">Change a host's skin with an FBX. The actions stay the same.</p>
      {HOSTS.map((host) => {
        const entry = job.cast?.[host] ?? null;
        const label = entry ? entry.name.replace(/\.fbx$/i, "") : "Standard";
        const sure = armed === host;
        return (
          <div key={host} className={"cast-card " + host.toLowerCase() + (entry ? " custom" : "")} data-host={host}>
            <span><Icon name="cube" size={13} /> {host}</span>
            <strong title={entry ? entry.name : "The standard " + host}>{label}</strong>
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
              aria-label={host + " character FBX"}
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
