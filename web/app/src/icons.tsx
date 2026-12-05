import type { ReactNode } from "react";

const paths: Record<string, ReactNode> = {
  play: <path d="M8 5.2v13.6L19 12z" fill="currentColor" stroke="none" />,
  pause: <><path d="M8 5v14" /><path d="M16 5v14" /></>,
  image: <><rect x="4" y="5" width="16" height="14" rx="2" /><path d="m8 15 2.5-2.5L14 16l2-2 2 2" /><circle cx="9" cy="9" r="1" fill="currentColor" stroke="none" /></>,
  film: <><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 4v16M16 4v16M4 9h4M4 15h4M16 9h4M16 15h4" /></>,
  cube: <><path d="M12 3 4 7.5v9L12 21l8-4.5v-9z" /><path d="M4 7.5 12 12l8-4.5M12 12v9" /></>,
  camera: <><path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h2L9 5h6l1.5 2h2A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z" /><circle cx="12" cy="12.5" r="3.5" /></>,
  scissors: <><circle cx="6" cy="7" r="2.5" /><circle cx="6" cy="17" r="2.5" /><path d="M8.2 8.3 19 17M8.2 15.7 19 7" /></>,
  wave: <path d="M3 12h1.5M7 9v6M11 5v14M15 8v8M19 10.5v3M21.5 12H21" />,
  sun: <><circle cx="12" cy="12" r="3.5" /><path d="M12 3.5v2M12 18.5v2M3.5 12h2M18.5 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" /></>,
  upload: <><path d="M12 16V6" /><path d="m8 9 4-4 4 4" /><path d="M5 19h14" /></>,
  download: <><path d="M12 5v10" /><path d="m8 12 4 4 4-4" /><path d="M5 19h14" /></>,
  mic: <><rect x="9" y="3.5" width="6" height="11" rx="3" /><path d="M6.5 11a5.5 5.5 0 0 0 11 0M12 16.5V20M9 20h6" /></>,
  sliders: <><path d="M4 8h16M4 16h16" /><circle cx="9" cy="8" r="2" fill="var(--bg)" /><circle cx="15" cy="16" r="2" fill="var(--bg)" /></>,
  export: <><path d="M14 4h6v6" /><path d="M10 14 20 4" /><path d="M19 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h6" /></>,
  grid: <><rect x="4" y="4" width="6.5" height="6.5" rx="1.5" /><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" /><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" /><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" /></>,
  bookmark: <path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1z" />,
  trash: <><path d="M5 7h14M10 4h4M7 7l1 12a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1l1-12" /><path d="M10 11v5M14 11v5" /></>,
  close: <><path d="M7 7l10 10M17 7 7 17" /></>,
  check: <path d="M5 12.5 9.5 17 19 7" />,
  plus: <><path d="M12 5v14M5 12h14" /></>,
  minus: <path d="M5 12h14" />,
  fit: <><path d="M4 9V5h4M20 9V5h-4M4 15v4h4M20 15v4h-4" /></>,
  undo: <><path d="M9 14 4 9l5-5" /><path d="M4 9h10a6 6 0 0 1 0 12h-3" /></>,
  redo: <><path d="m15 14 5-5-5-5" /><path d="M20 9H10a6 6 0 0 0 0 12h3" /></>,
  pencil: <><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="m13 5 4 4" /></>,
  chevronLeft: <path d="M14 6 8 12l6 6" />,
  chevronRight: <path d="M10 6l6 6-6 6" />,
};

export function Icon({ name, size = 16 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}
