// The review after a talk (spec 0011): the Review and Transcript tabs, and the review itself. It draws what the
// bot answered and keeps no rule of its own about what counts as a mistake.

import { REVIEW_KINDS, type Review, type ReviewKind } from "../live";

/** Which of the two views is shown after a talk. */
export type View = "review" | "transcript";

const VIEWS: { view: View; label: string }[] = [
  { view: "review", label: "Review" },
  { view: "transcript", label: "Transcript" },
];

/** The two tabs shown after a talk; Review is picked first. */
export function ViewTabs({ view, onChange }: { view: View; onChange: (view: View) => void }) {
  return (
    <fieldset className="es-tabs" aria-label="After the talk">
      {VIEWS.map((tab) => (
        <button
          key={tab.view}
          type="button"
          // WebKit skips buttons on Tab unless they name a tab index or macOS Keyboard navigation is on.
          tabIndex={0}
          className="es-tab"
          aria-pressed={view === tab.view}
          onClick={() => onChange(tab.view)}
        >
          {tab.label}
        </button>
      ))}
    </fieldset>
  );
}

const GROUP_TITLES: Record<ReviewKind, string> = {
  mistake: "Mistakes",
  phrase: "Useful phrases",
  vocabulary: "New words",
};

const FAILURE_TEXT: Record<string, string> = {
  internet: "Gemini was not reachable. Check your internet connection.",
  gemini_quota: "You reached a Gemini free tier limit. Wait a minute.",
  gemini_key_invalid: "Google rejected your Gemini API key.",
  gemini_model: "The review model is not available to your key.",
  timeout: "Gemini took too long to answer.",
  gemini_error: "Gemini could not write it this time.",
};

/** What VoiceOver hears when the review's state changes. */
export const reviewAnnouncement = (review: Review): string =>
  ({
    working: "Writing your review",
    ready: "Your review is ready",
    too_short: "This talk was too short to review",
    failed: "The review could not be written",
  })[review.status];

function Body({ review, onRetry }: { review: Review; onRetry: () => void }) {
  if (review.status === "working")
    return (
      <div className="es-review-message">
        <div className="es-review-dots" aria-hidden>
          <span className="es-dot" />
          <span className="es-dot" />
          <span className="es-dot" />
        </div>
        <p className="es-review-quote">Writing your review…</p>
      </div>
    );
  if (review.status === "too_short")
    return (
      <div className="es-review-message">
        <p className="es-review-better">This talk was too short to review.</p>
        <p className="es-review-quote">Say a few more sentences next time and you will get feedback.</p>
      </div>
    );
  if (review.status === "failed")
    return (
      <div className="es-review-message">
        <p className="es-review-better">The review could not be written.</p>
        <p className="es-review-quote">{FAILURE_TEXT[review.reason ?? ""] ?? FAILURE_TEXT.gemini_error}</p>
        <button type="button" tabIndex={0} className="es-button es-inline es-review-retry" onClick={onRetry}>
          Try again
        </button>
      </div>
    );
  return (
    <>
      {review.items.length === 0 && <p className="es-review-better">Nothing to fix this time.</p>}
      {REVIEW_KINDS.map((kind) => {
        const items = review.items.filter((item) => item.kind === kind);
        if (items.length === 0) return null;
        return (
          <div key={kind} className="es-review-group">
            <h2 className="es-label">{GROUP_TITLES[kind]}</h2>
            <ul>
              {items.map((item) => (
                <li key={`${item.quote} ${item.better}`} className="es-review-item">
                  <p className="es-review-quote">You said “{item.quote}”</p>
                  <p className="es-review-better">{item.better}</p>
                  {item.note && <p className="es-review-note">{item.note}</p>}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      <p className="es-review-footnote">
        From Gemini’s transcript of your voice, which can tidy up mistakes, so some may be missing.
      </p>
    </>
  );
}

/** The review: a focusable region, so arrow keys and Page Up and Down scroll it (AC-11). */
export function ReviewPanel({ review, onRetry }: { review: Review; onRetry: () => void }) {
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrolling region must be reachable without a mouse (AC-11).
    <section className="es-review" aria-label="Review" tabIndex={0}>
      <Body review={review} onRetry={onRetry} />
    </section>
  );
}
