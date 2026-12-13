// The past talks screen (spec 0012): the list, one talk with its review and transcript, and delete. It covers the
// talk view under the header like the voice screen, and keeps no copy of the history: the bot is asked each time.

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type BotInfo, deleteTalk, fetchTalk, fetchTalks, POLL_MS, writeTalkReview } from "../botLink";
import { REVIEW_TIMEOUT_MS, type Review, WRITING } from "../live";
import { type Talk, type TalkRow, talkLength, talkWhen } from "../pastTalks";
import { ReviewPanel, reviewAnnouncement, type View, ViewTabs } from "./Review";
import { Transcript } from "./Transcript";
import "./PastTalks.css";

interface Props {
  info: BotInfo;
  onBack: () => void;
  /** A talk was deleted: the main view drops the finished talk it shows. */
  onDeleted: () => void;
}

type List =
  | { kind: "loading" }
  | { kind: "ready"; talks: TalkRow[]; more: boolean }
  | { kind: "problem"; code: string };

/** The control the keyboard moves to once it is on screen. */
type Focus = "back" | "row" | "keep" | "delete";

const problemLine = (code: string, logPath: string): { line: string; help: string; retry: boolean } => {
  if (code === "history_off")
    return {
      line: "Saving is turned off, so there is no history.",
      help: "HISTORY_PATH=off turns it off.",
      retry: false,
    };
  if (code === "history_failed")
    return { line: "The history file could not be opened.", help: `Details are in ${logPath}.`, retry: false };
  return { line: "The tutor did not answer.", help: "Try again in a moment.", retry: true };
};

function Dots({ label }: { label: string }) {
  return (
    <div className="es-picker-message" role="status">
      <div className="es-review-dots" aria-hidden>
        <span className="es-dot" />
        <span className="es-dot" />
        <span className="es-dot" />
      </div>
      <p className="es-hint">{label}</p>
    </div>
  );
}

/** The past talks screen, from the line under the header to the bottom buttons. */
export function PastTalks({ info, onBack, onDeleted }: Props) {
  const [list, setList] = useState<List>({ kind: "loading" });
  const [olderBusy, setOlderBusy] = useState(false);
  // The talk you opened, then what the bot answered about it (null while it is asked).
  const [openRow, setOpenRow] = useState<TalkRow | null>(null);
  const [talk, setTalk] = useState<Talk | null>(null);
  const [talkFailed, setTalkFailed] = useState(false);
  const [view, setView] = useState<View>("review");
  const [asking, setAsking] = useState(false);
  const [deleteFailed, setDeleteFailed] = useState(false);
  // Bumped by Try again.
  const [round, setRound] = useState(0);
  const openId = useRef<number | null>(null);
  // The row the keyboard goes back to.
  const lastRow = useRef<number | null>(null);
  const focusNext = useRef<Focus | null>("back");
  const writingSince = useRef(0);
  // The talk whose review request is on its way: asking about it now could still answer "no review".
  const requesting = useRef<number | null>(null);
  const deleting = useRef(false);
  const screen = useRef<HTMLDivElement>(null);

  // biome-ignore lint/correctness/useExhaustiveDependencies: round asks again after Try again.
  useEffect(() => {
    let stale = false;
    setList({ kind: "loading" });
    fetchTalks(info).then((page) => {
      if (stale) return;
      if (typeof page === "string") return setList({ kind: "problem", code: page });
      lastRow.current = page.talks[0]?.id ?? null;
      focusNext.current = lastRow.current === null ? "back" : "row";
      setList({ kind: "ready", ...page });
    });
    return () => {
      stale = true;
    };
  }, [info, round]);

  // Move the focus once the control it wants is drawn.
  useLayoutEffect(() => {
    const want = focusNext.current;
    if (!want) return;
    const selector = want === "row" ? `[data-talk="${lastRow.current}"]` : `[data-focus="${want}"]`;
    const el = screen.current?.querySelector<HTMLElement>(selector);
    if (!el) return;
    focusNext.current = null;
    el.focus();
  });

  const showOlder = async () => {
    if (list.kind !== "ready" || olderBusy) return;
    setOlderBusy(true);
    const page = await fetchTalks(info, list.talks[list.talks.length - 1]);
    setOlderBusy(false);
    if (typeof page === "string") return;
    lastRow.current = page.talks[0]?.id ?? lastRow.current;
    focusNext.current = "row";
    setList({ kind: "ready", talks: [...list.talks, ...page.talks], more: page.more });
  };

  const load = useCallback(
    async (id: number) => {
      const answer = await fetchTalk(info, id);
      if (openId.current !== id) return;
      if (answer) setTalk(answer);
      else setTalkFailed(true);
    },
    [info],
  );

  const open = (row: TalkRow) => {
    openId.current = row.id;
    lastRow.current = row.id;
    writingSince.current = Date.now();
    focusNext.current = "back";
    setOpenRow(row);
    setTalk(null);
    setTalkFailed(false);
    setView("review");
    load(row.id);
  };

  const close = () => {
    openId.current = null;
    focusNext.current = "row";
    setOpenRow(null);
    setAsking(false);
    setDeleteFailed(false);
  };

  // While a review is being written, ask again until it is there or the window gives up.
  useEffect(() => {
    if (talk?.review?.status !== "working" || requesting.current === talk.id) return;
    const timer = setTimeout(() => {
      if (Date.now() - writingSince.current > REVIEW_TIMEOUT_MS)
        setTalk({ ...talk, review: { status: "failed", reason: "timeout", items: [] } });
      else load(talk.id);
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [talk, load]);

  const write = async () => {
    if (!talk) return;
    const { id } = talk;
    writingSince.current = Date.now();
    // The button that was pressed is about to go away.
    focusNext.current = "back";
    requesting.current = id;
    setTalk({ ...talk, review: WRITING });
    const review: Review = await writeTalkReview(info, id);
    requesting.current = null;
    if (openId.current === id) setTalk((t) => t && { ...t, review });
  };

  const keep = () => {
    focusNext.current = "delete";
    setAsking(false);
    setDeleteFailed(false);
  };

  const remove = async () => {
    if (!openRow || deleting.current || list.kind !== "ready") return;
    deleting.current = true;
    const gone = await deleteTalk(info, openRow.id);
    deleting.current = false;
    if (!gone) return setDeleteFailed(true);
    const index = list.talks.findIndex((t) => t.id === openRow.id);
    const talks = list.talks.filter((t) => t.id !== openRow.id);
    lastRow.current = (talks[index] ?? talks[talks.length - 1])?.id ?? null;
    close();
    focusNext.current = lastRow.current === null ? "back" : "row";
    setList({ ...list, talks });
    onDeleted();
  };

  // Esc goes back one step: the question, the talk, the list.
  const back = asking ? keep : openRow ? close : onBack;
  const backRef = useRef(back);
  backRef.current = back;
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.repeat) return;
      e.preventDefault();
      backRef.current();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const now = new Date();
  const meta = (row: TalkRow) => `${talkWhen(row.startedAt, now)} · ${talkLength(row.startedAt, row.endedAt)}`;

  const listBody = () => {
    if (list.kind === "loading") return <Dots label="Loading talks…" />;
    if (list.kind === "problem") {
      const problem = problemLine(list.code, info.log_path);
      return (
        <div className="es-picker-message" role="alert">
          <p className="es-picker-line es-past-line">{problem.line}</p>
          <p className="es-state-line">{problem.help}</p>
          {problem.retry && (
            <button
              type="button"
              tabIndex={0}
              className="es-button es-ghost es-past-action"
              onClick={() => setRound((n) => n + 1)}
            >
              Try again
            </button>
          )}
        </div>
      );
    }
    if (list.talks.length === 0 && !list.more)
      return (
        <div className="es-picker-message">
          <p className="es-picker-line es-past-line">No talks yet.</p>
          <p className="es-state-line">A talk shows up here after you say something and press Stop.</p>
        </div>
      );
    return (
      <div className="es-talks">
        <ul>
          {list.talks.map((row) => (
            <li key={row.id}>
              <button type="button" tabIndex={0} className="es-talk-row" data-talk={row.id} onClick={() => open(row)}>
                <span className="es-voice-name">{row.scenario}</span>
                <span className="es-voice-details">{meta(row)}</span>
              </button>
            </li>
          ))}
        </ul>
        {list.more && (
          <button type="button" tabIndex={0} className="es-button es-ghost es-past-action" onClick={showOlder}>
            {olderBusy ? "Loading…" : "Show older"}
          </button>
        )}
      </div>
    );
  };

  const reviewBody = (shown: Talk) =>
    shown.review ? (
      <ReviewPanel review={shown.review} onRetry={write} />
    ) : (
      <section className="es-review" aria-label="Review">
        <div className="es-review-message">
          <p className="es-picker-line es-past-line">This talk has no review.</p>
          <p className="es-review-quote">Gemini can write one from the saved transcript.</p>
          <button type="button" tabIndex={0} className="es-button es-ghost es-past-action" onClick={write}>
            Write the review
          </button>
        </div>
      </section>
    );

  return (
    <div ref={screen} className="es-picker es-past">
      {openRow ? (
        <section className="es-picker-body" aria-label={openRow.scenario}>
          <div className="es-state">
            <p className="es-label">{meta(openRow)}</p>
            <h1 className="es-state-title es-past-title">{openRow.scenario}</h1>
          </div>
          {talk ? (
            <>
              <ViewTabs view={view} onChange={setView} />
              {view === "review" ? reviewBody(talk) : <Transcript turns={talk.turns} follow={false} />}
            </>
          ) : talkFailed ? (
            <p className="es-picker-message es-picker-line" role="alert">
              This talk could not be read. Go back and open it again.
            </p>
          ) : (
            <Dots label="Loading the talk…" />
          )}
        </section>
      ) : (
        <section className="es-picker-body" aria-label="Past talks">
          <div className="es-state">
            <p className="es-label">History</p>
            <h1 className="es-state-title">Past talks</h1>
          </div>
          {listBody()}
        </section>
      )}

      {asking && openRow ? (
        <footer className="es-past-question">
          <p id="es-delete-question">Delete this talk? This cannot be undone.</p>
          {deleteFailed && (
            <p className="es-picker-error" role="alert">
              Could not delete it. Try again.
            </p>
          )}
          <div className="es-actions">
            {/* Keep it sits where Delete was, so a double click on Delete deletes nothing. */}
            <button
              type="button"
              tabIndex={0}
              aria-describedby="es-delete-question"
              className="es-button es-past-half es-danger"
              onClick={remove}
            >
              Delete talk
            </button>
            <button
              type="button"
              tabIndex={0}
              data-focus="keep"
              aria-describedby="es-delete-question"
              className="es-button es-ghost es-past-half"
              onClick={keep}
            >
              Keep it
            </button>
          </div>
        </footer>
      ) : (
        <footer className="es-actions">
          <button
            type="button"
            tabIndex={0}
            data-focus="back"
            className="es-button es-ghost es-past-back"
            onClick={openRow ? close : onBack}
          >
            Back
          </button>
          {openRow && talk && (
            <button
              type="button"
              tabIndex={0}
              data-focus="delete"
              className="es-button es-ghost es-danger-text"
              onClick={() => {
                focusNext.current = "keep";
                setAsking(true);
              }}
            >
              Delete
            </button>
          )}
        </footer>
      )}

      <p className="es-announce" role="status">
        {openRow && talk?.review ? reviewAnnouncement(talk.review) : ""}
      </p>
    </div>
  );
}
