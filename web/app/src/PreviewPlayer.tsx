import { Player, type PlayerRef } from "@remotion/player";
import { useEffect, useRef, useState, type RefObject } from "react";
import { AbsoluteFill, Html5Video } from "remotion";

const WIDTH = 1280;
const HEIGHT = 720;

function Clip({ src }: { src: string }) {
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Html5Video src={src} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
    </AbsoluteFill>
  );
}

// The preview plays on a frame clock at the project's frame rate, so the timeline playhead and the
// player always agree on the exact frame.
export function PreviewPlayer({ src, fps, startAt, playerRef }: {
  src: string;
  fps: number;
  startAt: number;
  playerRef: RefObject<PlayerRef | null>;
}) {
  const [frames, setFrames] = useState(0);
  const [failed, setFailed] = useState(false);
  const first = useRef(Math.max(0, Math.round(startAt * fps)));

  // The preview can be shorter than the cut, so read its real length before the player starts.
  useEffect(() => {
    let live = true;
    const probe = document.createElement("video");
    probe.preload = "metadata";
    probe.onloadedmetadata = () => {
      if (live && Number.isFinite(probe.duration)) setFrames(Math.max(1, Math.round(probe.duration * fps)));
    };
    probe.onerror = () => { if (live) setFailed(true); };
    probe.src = src;
    return () => { live = false; probe.removeAttribute("src"); probe.load(); };
  }, [src, fps]);

  if (failed) return <p className="still-empty">The preview could not be loaded.</p>;
  if (!frames) return <div className="preview-player loading" aria-busy="true" />;
  return (
    <Player
      ref={playerRef}
      className="preview-player"
      component={Clip}
      inputProps={{ src }}
      durationInFrames={frames}
      compositionWidth={WIDTH}
      compositionHeight={HEIGHT}
      fps={fps}
      initialFrame={Math.min(first.current, frames - 1)}
      // The desk's transport bar and timeline own the clock, the play button and the scrubbing,
      // so the player's own controls (a second clock and seek bar) are off.
      controls={false}
      clickToPlay
      doubleClickToFullscreen
      allowFullscreen
      spaceKeyToPlayOrPause={false}
      acknowledgeRemotionLicense
      // Same 16:9 fit as the still viewer. Inline, because the player's own inline width would win over the stylesheet.
      style={{ width: "min(100cqw, calc(100cqh * 16 / 9))" }}
    />
  );
}
