// What was said (spec 0003, TranscriptBubble; spec 0007): the tutor talks big, you talk boxed.

interface Props {
  speaker: "you" | "tutor";
  text: string;
  muted?: boolean;
  /** A reply you cut off: dimmed, with the CUT OFF label (spec 0007, AC-4). */
  cutOff?: boolean;
  /** Three dots while your words are being transcribed. */
  pending?: boolean;
  /** Character range [start, end) shown in the link color (later features supply it). */
  highlight?: [number, number];
}

/** One utterance. Never announced while it grows (aria-live off); VoiceOver can still read it with its cursor. */
export function TranscriptBubble({ speaker, text, muted, cutOff, pending, highlight }: Props) {
  const body = highlight ? (
    <>
      {text.slice(0, highlight[0])}
      <mark className="es-highlight">{text.slice(highlight[0], highlight[1])}</mark>
      {text.slice(highlight[1])}
    </>
  ) : (
    text
  );

  if (speaker === "you") {
    return (
      <div className="es-bubble-row" aria-live="off">
        {pending ? (
          <div className="es-bubble es-bubble-pending" role="img" aria-label="Transcribing">
            <span className="es-dot" />
            <span className="es-dot" />
            <span className="es-dot" />
          </div>
        ) : (
          <p className={`es-bubble${muted ? " es-muted" : ""}`}>{body}</p>
        )}
      </div>
    );
  }

  return (
    <div className="es-caption" aria-live="off">
      <p className={`es-caption-text${muted || cutOff ? " es-muted" : ""}`}>{body}</p>
      {cutOff && <span className="es-label">Cut off</span>}
    </div>
  );
}
