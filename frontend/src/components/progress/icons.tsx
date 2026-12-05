const base = { width: 16, height: 16, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2.4, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true };

export const LockIcon = ({ open = false, size = 16 }: { open?: boolean; size?: number }) => (
  <svg {...base} width={size} height={size}>
    <rect x="5" y="11" width="14" height="10" rx="2" />
    <path className={open ? "zs-unlock-shackle" : undefined} d="M8 11V8a4 4 0 0 1 8 0v3" />
  </svg>
);
export const CheckIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size}><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>);
export const PlayIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size} fill="currentColor"><path d="M8 5.5v13l11-6.5z" /></svg>);
export const DotIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size}><circle cx="12" cy="12" r="5" /></svg>);
export const BoltIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size} fill="currentColor" strokeWidth={1}><path d="M13 2L4 14h6l-1 8 9-12h-6z" /></svg>);
export const FlameIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size} fill="currentColor" strokeWidth={1}><path d="M12 2c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-4-1-6 1-10z" /></svg>);
export const StarIcon = ({ size = 16, filled = true }: { size?: number; filled?: boolean }) => (
  <svg {...base} width={size} height={size} fill={filled ? "currentColor" : "none"} strokeWidth={1.6}><path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z" /></svg>
);
export const BookIcon = ({ size = 16 }: { size?: number }) => (<svg {...base} width={size} height={size}><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19a2 2 0 0 1 2-2h13" /></svg>);
