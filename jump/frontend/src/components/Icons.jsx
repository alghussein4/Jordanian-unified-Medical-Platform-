// Inline SVG icons — no icon library dep.
const baseProps = {
  width: 18, height: 18, viewBox: "0 0 24 24",
  fill: "none", stroke: "currentColor", strokeWidth: 1.6,
  strokeLinecap: "round", strokeLinejoin: "round",
};

export const Icon = {
  Logo: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M12 21s-7-4.35-7-10a4 4 0 0 1 7-2.65A4 4 0 0 1 19 11c0 5.65-7 10-7 10z" />
    </svg>
  ),
  Dashboard: (p) => (
    <svg {...baseProps} {...p}>
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </svg>
  ),
  Users: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="9" cy="8" r="3.2" />
      <circle cx="17" cy="9.5" r="2.5" />
      <path d="M3 20c.6-3.3 3-5.5 6-5.5s5.4 2.2 6 5.5" />
      <path d="M14.5 18.5c.5-2.4 2.4-4 4.5-4 1.4 0 2.7.6 3.5 1.7" />
    </svg>
  ),
  Doc: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" /><path d="M9 13h6M9 17h4" />
    </svg>
  ),
  Image: (p) => (
    <svg {...baseProps} {...p}>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <circle cx="8.5" cy="10" r="1.5" />
      <path d="M3 17l5-5 4 4 4-3 5 5" />
    </svg>
  ),
  Brain: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M9 4a3 3 0 0 0-3 3v0a3 3 0 0 0-2 5.5 3 3 0 0 0 2 5.5v0a3 3 0 0 0 3 3h6a3 3 0 0 0 3-3 3 3 0 0 0 2-5.5 3 3 0 0 0-2-5.5 3 3 0 0 0-3-3h-2" />
      <path d="M12 4v16" />
    </svg>
  ),
  Heart: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M20.8 7.6a5 5 0 0 0-8.8-3.2A5 5 0 0 0 3.2 7.6c0 6.4 8.8 12 8.8 12s8.8-5.6 8.8-12z" />
    </svg>
  ),
  Donor: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="8" r="3" />
      <path d="M5 21c0-3.5 3-6 7-6s7 2.5 7 6" />
      <path d="M12 11v6M9.5 14.5h5" />
    </svg>
  ),
  Beaker: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M9 3v6L4 19a2 2 0 0 0 1.8 3h12.4A2 2 0 0 0 20 19l-5-10V3" />
      <path d="M8 3h8M8 14h8" />
    </svg>
  ),
  Coord: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="12" r="3.2" />
      <path d="M3.2 12a8.8 8.8 0 0 1 17.6 0" />
      <path d="M5 18a8.8 8.8 0 0 0 14 0" />
    </svg>
  ),
  Map: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z" />
      <path d="M9 4v16M15 6v16" />
    </svg>
  ),
  Settings: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="12" r="2.6" />
      <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
    </svg>
  ),
  Logout: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
      <path d="M16 17l5-5-5-5" />
      <path d="M21 12H9" />
    </svg>
  ),
  Sun: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  ),
  Moon: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
    </svg>
  ),
  Search: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="11" cy="11" r="7" />
      <path d="M20 20l-3.5-3.5" />
    </svg>
  ),
  Plus: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M12 5v14M5 12h14" />
    </svg>
  ),
  Check: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M5 12l5 5L20 7" />
    </svg>
  ),
  Alert: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M12 3l10 18H2z" />
      <path d="M12 10v5M12 18v.5" />
    </svg>
  ),
  Clock: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </svg>
  ),
  ArrowRight: (p) => (
    <svg {...baseProps} {...p}>
      <path d="M5 12h14M13 5l7 7-7 7" />
    </svg>
  ),
  Globe: (p) => (
    <svg {...baseProps} {...p}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
    </svg>
  ),
};
