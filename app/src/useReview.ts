// Asks the bot for a finished talk's review until it is written or the window gives up (spec 0011).

import { useCallback, useEffect, useRef, useState } from "react";
import { type BotInfo, fetchReview, POLL_MS } from "./botLink";
import { REVIEW_TIMEOUT_MS, type Review, WRITING } from "./live";

/** The review of `talk` (writing until the bot says otherwise) and a way to ask again after a failure. */
export function useReview(info: BotInfo | null, talk: string | null): { review: Review; retry: () => void } {
  const [answer, setAnswer] = useState<{ talk: string; review: Review } | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Set by Try again, read once by the next round of asking.
  const retrying = useRef(false);

  // biome-ignore lint/correctness/useExhaustiveDependencies: `attempt` is the trigger to ask again.
  useEffect(() => {
    if (!info || !talk) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const since = Date.now();
    const ask = async (again: boolean) => {
      const review = await fetchReview(info, talk, again);
      if (cancelled) return;
      if (review && review.status !== "working") setAnswer({ talk, review });
      else if (Date.now() - since > REVIEW_TIMEOUT_MS)
        setAnswer({ talk, review: { status: "failed", reason: "timeout", items: [] } });
      else timer = setTimeout(() => ask(false), POLL_MS);
    };
    const again = retrying.current;
    retrying.current = false;
    ask(again);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [info, talk, attempt]);

  const retry = useCallback(() => {
    retrying.current = true;
    setAnswer(null);
    setAttempt((n) => n + 1);
  }, []);

  return { review: answer && answer.talk === talk ? answer.review : WRITING, retry };
}
