// The app's phase in one word, top right of the header (spec 0003, StatusPill).

/** A status tone; green, yellow, and red appear only in pills and notices. */
export type Tone = "informative" | "neutral" | "positive" | "warning" | "negative";

/** Dot plus label in a tone, for example "Ready" or "Live · 04:12". */
export function StatusPill({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span className={`es-pill es-tone-${tone}`}>
      <span className="es-pill-dot" aria-hidden />
      {label}
    </span>
  );
}
