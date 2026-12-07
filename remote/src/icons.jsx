// One stroke icon set, 24 grid, 2px round strokes (the SF Symbols weight the rest of iOS uses).
const I = ({ d, children, size = 22, ...p }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...p}>
    {d ? <path d={d} /> : children}
  </svg>
);

export const Power = (p) => <I d="M12 3v8M6.3 6.8a8 8 0 1 0 11.4 0" {...p} />;
export const Back = (p) => <I d="M15 5l-7 7 7 7" {...p} />;
export const Home = (p) => <I d="M4 10.5 12 4l8 6.5V20h-5.5v-6h-5v6H4z" {...p} />;
export const Minus = (p) => <I d="M5 12h14" {...p} />;
export const Plus = (p) => <I d="M5 12h14M12 5v14" {...p} />;
export const Chevron = (p) => <I d="M6 15l6-6 6 6" {...p} />;
export const Mic = (p) => <I {...p}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></I>;
export const Pause = (p) => <I {...p} strokeWidth="2.6"><path d="M9 6v12M15 6v12" /></I>;
export const PlayPause = (p) => <I {...p}><path d="M4 6.5v11l7.5-5.5z" fill="currentColor" /><path d="M15 7v10M19.5 7v10" strokeWidth="2.4" /></I>;
export const Play = (p) => <I {...p}><path d="M8 5.5v13l11-6.5z" fill="currentColor" /></I>;
export const Replay = (p) => <I {...p}><path d="M4 12a8 8 0 1 0 2.4-5.7" /><path d="M4 4v4h4" /><text x="12" y="15.2" fontSize="7.5" fontWeight="700" textAnchor="middle" fill="currentColor" stroke="none" fontFamily="-apple-system,system-ui">10</text></I>;
export const Forward = (p) => <I {...p}><path d="M20 12a8 8 0 1 1-2.4-5.7" /><path d="M20 4v4h-4" /><text x="12" y="15.2" fontSize="7.5" fontWeight="700" textAnchor="middle" fill="currentColor" stroke="none" fontFamily="-apple-system,system-ui">10</text></I>;
export const Prev = (p) => <I {...p}><path d="M6 5v14" /><path d="M19 5.5v13L9 12z" fill="currentColor" /></I>;
export const Next = (p) => <I {...p}><path d="M18 5v14" /><path d="M5 5.5v13L15 12z" fill="currentColor" /></I>;
export const Speaker = (p) => <I d="M4 9.5v5h3.5L12 18V6L7.5 9.5z" {...p} />;
export const Muted = (p) => <I {...p}><path d="M4 9.5v5h3.5L12 18V6L7.5 9.5z" /><path d="M16 9.5l5 5M21 9.5l-5 5" /></I>;
export const More = (p) => <I {...p}><circle cx="5.5" cy="12" r="1.2" fill="currentColor" /><circle cx="12" cy="12" r="1.2" fill="currentColor" /><circle cx="18.5" cy="12" r="1.2" fill="currentColor" /></I>;
export const Remote = (p) => <I {...p}><rect x="6" y="2.5" width="12" height="19" rx="5" /><circle cx="12" cy="8.5" r="2.5" /><path d="M12 15v2" /></I>;
export const Grid = (p) => <I {...p}><rect x="3.5" y="3.5" width="7" height="7" rx="2" /><rect x="13.5" y="3.5" width="7" height="7" rx="2" /><rect x="3.5" y="13.5" width="7" height="7" rx="2" /><rect x="13.5" y="13.5" width="7" height="7" rx="2" /></I>;
export const Moon = (p) => <I d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" {...p} />;
export const Globe = (p) => <I {...p}><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.8 2.6 4 5.6 4 9s-1.2 6.4-4 9c-2.8-2.6-4-5.6-4-9s1.2-6.4 4-9z" /></I>;
export const Keyboard = (p) => <I {...p}><rect x="2.5" y="6" width="19" height="12" rx="3" /><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7.5 14h9" /></I>;
export const Captions = (p) => <I {...p}><rect x="2.5" y="5" width="19" height="14" rx="3" /><path d="M10 10.2a2.4 2.4 0 1 0 0 3.6M17 10.2a2.4 2.4 0 1 0 0 3.6" /></I>;
// LG's pointer: an arrow cursor.
export const Cursor = (p) => <I d="M6 3.5l12.5 7.6-5.6 1.4 3.3 6.2-2.4 1.3-3.3-6.2L6 17.6z" {...p} />;
export const Input = (p) => <I {...p}><rect x="2.5" y="4" width="19" height="13" rx="2.5" /><path d="M8 21h8M12 7.5v6M9.5 11l2.5 2.5 2.5-2.5" /></I>;
export const Screen = (p) => <I {...p}><rect x="2.5" y="4" width="19" height="13" rx="2.5" /><path d="M8 21h8M12 17v4" /></I>;
export const Gear = (p) => <I {...p}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></I>;
export const Close = (p) => <I d="M6 6l12 12M18 6 6 18" {...p} />;
export const Grip = (p) => <I d="M5 9h14M5 15h14" {...p} />;
export const Pencil = (p) => <I d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4" {...p} />;
// An app tile's own icon (#320): the TV home's input tile icons (tv-home/web/app.js ICONS), same paths
export const LOOK_ICONS = ['ps5', 'xbox', 'switch', 'hdmi', 'cable', 'pc'];
const LOOK_PATHS = {
  ps5: <><path d="M7 6v12M17 6v12M7 10h10M7 14h10" /><circle cx="12" cy="12" r="8.5" /></>,
  xbox: <><circle cx="12" cy="12" r="8.5" /><path d="M7.5 7.5c2.5 2.5 6.5 2.5 9 0M7.5 16.5c2.5-2.5 6.5-2.5 9 0M7 8c2 3.5 2 4.5 0 8M17 8c-2 3.5-2 4.5 0 8" /></>,
  switch: <><rect x="5" y="4" width="6" height="16" rx="3" /><rect x="13" y="4" width="6" height="16" rx="3" /></>,
  hdmi: <><path d="M4 8h16v5l-3 4H7l-3-4z" /><path d="M8 8v3M11 8v3M13 8v3M16 8v3" /></>,
  cable: <><rect x="2.5" y="9" width="19" height="8" rx="1.5" /><path d="M6 13h3M17 13h1M8.5 9L6 5M15.5 9L18 5" /></>,
  pc: <><rect x="2.5" y="4" width="19" height="12" rx="1.5" /><path d="M8 20.5h8M12 16v4.5" /></>,
};
export const LookIcon = ({ name, ...p }) => <I strokeWidth="1.8" {...p}>{LOOK_PATHS[name] || LOOK_PATHS.hdmi}</I>;
export const Send = (p) => <I d="M12 19V5M6 11l6-6 6 6" {...p} />;
export const Wifi = (p) => <I {...p}><path d="M2 8.5a15 15 0 0 1 20 0M5.5 12.2a10 10 0 0 1 13 0M9 15.8a5 5 0 0 1 6 0" /><circle cx="12" cy="19" r="1" fill="currentColor" /></I>;
export const Sparkle = (p) => <I d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" {...p} />;
export const People = (p) => <I {...p}><circle cx="9" cy="8" r="3.2" /><path d="M3 19.5a6 6 0 0 1 12 0" /><circle cx="17" cy="9" r="2.6" /><path d="M15.5 14.2a5 5 0 0 1 5.5 4.8" /></I>;
export const Lock = (p) => <I {...p}><rect x="5" y="10.5" width="14" height="10" rx="2.5" /><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3" /></I>;
