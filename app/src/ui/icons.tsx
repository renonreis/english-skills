// Small line icons from the Paper artboards; they draw in currentColor so the notice's tone colors them.

const common = { width: 16, height: 16, viewBox: "0 0 16 16", fill: "none" } as const;

/** A warning triangle (setup rows, failed echo test). */
export const WarningIcon = () => (
  <svg {...common} aria-hidden="true">
    <path d="M8 2.5l6 11H2l6-11z" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
    <path d="M8 7v3" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
    <circle cx="8" cy="11.8" r="0.8" fill="currentColor" />
  </svg>
);

/** Headphones (echo suspected). */
export const HeadphonesIcon = () => (
  <svg {...common} aria-hidden="true">
    <path d="M3 9.5V8a5 5 0 0 1 10 0v1.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
    <rect x="2.5" y="9" width="3" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.4" />
    <rect x="10.5" y="9" width="3" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.4" />
  </svg>
);

/** A check mark (echo test passed). */
export const CheckIcon = () => (
  <svg {...common} aria-hidden="true">
    <path d="M3 8.5l3 3 7-7" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
