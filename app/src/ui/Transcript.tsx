// The live transcript (spec 0007; AC-1, AC-2, AC-4, AC-5, AC-10): a stack of turns that follows the latest one
// while you are at the bottom and lets go when you scroll up. It draws the list it is given and keeps no rule of
// its own about speakers or cuts.

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { atBottom, REDUCE_MOTION, type Turn } from "../live";
import { TranscriptBubble } from "./TranscriptBubble";

interface Props {
  turns: Turn[];
  /** Start at the latest turn and stay there (a talk as it happens); false starts at the top (a saved one). */
  follow?: boolean;
}

/** A smooth scroll that has not reported its end after this long is treated as finished. */
const SMOOTH_SCROLL_MAX_MS = 600;

/** One turn: your words boxed on the right (three dots while waiting), Sam's as large text (dimmed and labeled when cut). */
function TurnRow({ turn }: { turn: Turn }) {
  if (turn.speaker === "learner") {
    if (!turn.text && !turn.open) return null;
    return <TranscriptBubble speaker="you" text={turn.text} pending={!turn.text} />;
  }
  if (!turn.text) return null;
  return <TranscriptBubble speaker="tutor" text={turn.text} cutOff={turn.interrupted} />;
}

/**
 * The stack. It is a focusable region, so arrow keys, Page Up, and Page Down scroll it (AC-10), and it is not
 * announced while it grows (aria-live off). The Latest button sits below it, outside the scrolling part (AC-5).
 */
export function Transcript({ turns, follow = true }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const following = useRef(follow);
  // True while our own smooth scroll runs, so its in between positions are not read as you scrolling up.
  const autoScrolling = useRef(false);
  const settle = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [showLatest, setShowLatest] = useState(false);

  const jumpToLatest = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const smooth = !matchMedia(REDUCE_MOTION).matches;
    autoScrolling.current = smooth;
    clearTimeout(settle.current);
    if (smooth) settle.current = setTimeout(() => (autoScrolling.current = false), SMOOTH_SCROLL_MAX_MS);
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "instant" });
  }, []);

  // A new Start empties the list: follow again from the first turn.
  useLayoutEffect(() => {
    if (turns.length === 0) {
      following.current = follow;
      setShowLatest(false);
    }
  }, [turns.length, follow]);

  // New text or a new turn: stay at the bottom while following.
  // biome-ignore lint/correctness/useExhaustiveDependencies: the list itself is the trigger, its text grows in place.
  useLayoutEffect(() => {
    if (following.current) jumpToLatest();
  }, [turns, jumpToLatest]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const bottom = atBottom(el.scrollTop, el.scrollHeight, el.clientHeight);
    if (autoScrolling.current) {
      if (bottom) autoScrolling.current = false;
      return;
    }
    following.current = bottom;
    setShowLatest(!bottom);
  };

  // You took the wheel, a finger, or a key: from here a position away from the bottom is your choice.
  const takeOver = () => {
    autoScrolling.current = false;
  };

  const latest = () => {
    following.current = true;
    setShowLatest(false);
    jumpToLatest();
  };

  return (
    <div className="es-transcript">
      <section
        ref={scroller}
        className="es-stack"
        aria-label="Conversation"
        aria-live="off"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrolling region must be reachable without a mouse (AC-10).
        tabIndex={0}
        onScroll={onScroll}
        onWheel={takeOver}
        onTouchStart={takeOver}
        onPointerDown={takeOver}
        onKeyDown={takeOver}
      >
        {turns.map((turn) => (
          <TurnRow key={turn.seq} turn={turn} />
        ))}
      </section>
      {showLatest && (
        <button type="button" tabIndex={0} className="es-button es-inline es-latest" onClick={latest}>
          Latest
        </button>
      )}
    </div>
  );
}
