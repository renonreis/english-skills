// Past talks (spec 0012): what the bot answers about them, and how their date and length read. Pure.

import { parseReview, type Review, type Turn } from "./live";

/** One row of the list. */
export interface TalkRow {
  id: number;
  startedAt: string;
  endedAt: string;
  scenario: string;
}

/** One page of the list, newest first; `more` when older talks exist. */
export interface TalkPage {
  talks: TalkRow[];
  more: boolean;
}

/** One whole talk; `review` is null when it has none. */
export interface Talk extends TalkRow {
  turns: Turn[];
  review: Review | null;
}

const record = (data: unknown): Record<string, unknown> | null =>
  typeof data === "object" && data !== null ? (data as Record<string, unknown>) : null;

function parseRow(data: unknown): TalkRow | null {
  const d = record(data);
  if (!d) return null;
  const { id, started_at, ended_at, scenario_name } = d;
  if (typeof id !== "number" || typeof started_at !== "string") return null;
  if (typeof ended_at !== "string" || typeof scenario_name !== "string") return null;
  return { id, startedAt: started_at, endedAt: ended_at, scenario: scenario_name };
}

/** The `/api/sessions` answer, or null when it is not one; a wrong row is left out. */
export function parseTalkPage(data: unknown): TalkPage | null {
  const d = record(data);
  if (!d || !Array.isArray(d.sessions) || typeof d.more !== "boolean") return null;
  return { talks: d.sessions.map(parseRow).filter((row) => row !== null), more: d.more };
}

function parseSavedTurn(data: unknown): Turn | null {
  const d = record(data);
  if (!d) return null;
  const { seq, speaker, text, interrupted } = d;
  if (typeof seq !== "number" || (speaker !== "learner" && speaker !== "tutor")) return null;
  if (typeof text !== "string" || typeof interrupted !== "boolean") return null;
  return { seq, speaker, text, interrupted, open: false };
}

/** The `/api/sessions/{id}` answer, or null when it is not one. */
export function parseTalk(data: unknown): Talk | null {
  const d = record(data);
  const row = parseRow(data);
  if (!d || !row || !Array.isArray(d.turns)) return null;
  return {
    ...row,
    turns: d.turns.map(parseSavedTurn).filter((turn) => turn !== null),
    review: d.review === null ? null : parseReview(d.review),
  };
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY_MS = 86_400_000;

const dayOf = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
const two = (n: number) => String(n).padStart(2, "0");

/** When a talk started, on this Mac's clock: "Today, 20:30", "Yesterday, 09:05", "Thu 10 Dec, 19:47". */
export function talkWhen(startedAt: string, now: Date): string {
  const at = new Date(startedAt);
  const time = `${two(at.getHours())}:${two(at.getMinutes())}`;
  // Rounded, so a day that is 23 or 25 hours long still counts as one.
  const days = Math.round((dayOf(now) - dayOf(at)) / DAY_MS);
  if (days === 0) return `Today, ${time}`;
  if (days === 1) return `Yesterday, ${time}`;
  const year = at.getFullYear() === now.getFullYear() ? "" : ` ${at.getFullYear()}`;
  return `${WEEKDAYS[at.getDay()]} ${at.getDate()} ${MONTHS[at.getMonth()]}${year}, ${time}`;
}

/** How long a talk lasted: "6 min", or "under 1 min". */
export function talkLength(startedAt: string, endedAt: string): string {
  const ms = new Date(endedAt).getTime() - new Date(startedAt).getTime();
  return ms < 60_000 ? "under 1 min" : `${Math.round(ms / 60_000)} min`;
}
