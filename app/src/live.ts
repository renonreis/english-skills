// Pure rules for the live view (spec 0003, Feature design and Value sourcing): who has the floor, the turns, the
// review, the clocks, and how a voice level becomes a wave amplitude. No I/O here, so each rule is easy to check alone.

/** Who has the floor while live (spec 0003, voice state machine). */
export type Voice = "your-turn" | "listening" | "thinking" | "speaking";

/** The client events the voice state machine reads. */
export type VoiceEvent = "user-started" | "user-stopped" | "bot-started" | "bot-stopped";

/** Next voice state; the last event wins on overlap, and talking over the tutor goes straight to listening. */
export function nextVoice(voice: Voice, event: VoiceEvent): Voice {
  switch (event) {
    case "user-started":
      return "listening";
    case "user-stopped":
      return voice === "listening" ? "thinking" : voice;
    case "bot-started":
      return "speaking";
    case "bot-stopped":
      return voice === "speaking" ? "your-turn" : voice;
  }
}

/** One turn of the talk as the bot sends it (spec 0007): the window holds these and draws them, nothing more. */
export interface Turn {
  seq: number;
  speaker: "learner" | "tutor";
  /** The whole text so far; empty while your turn waits for words. */
  text: string;
  /** True when Sam was cut off; always false for the learner. */
  interrupted: boolean;
  /** True while the turn can still change. */
  open: boolean;
}

/** The `turn` server message data as a Turn, or null for any wrong field (AC-9). */
export function parseTurn(data: unknown): Turn | null {
  if (typeof data !== "object" || data === null) return null;
  const d = data as Record<string, unknown>;
  if (d.type !== "turn" || typeof d.seq !== "number" || !Number.isInteger(d.seq) || d.seq < 1) return null;
  if (d.speaker !== "learner" && d.speaker !== "tutor") return null;
  if (typeof d.text !== "string" || typeof d.interrupted !== "boolean" || typeof d.open !== "boolean") return null;
  return { seq: d.seq, speaker: d.speaker, text: d.text, interrupted: d.interrupted, open: d.open };
}

/** The list with this turn's `seq` replaced or added, sorted by `seq`; a turn with no text that is closed is removed. */
export function applyTurn(turns: Turn[], turn: Turn): Turn[] {
  const rest = turns.filter((t) => t.seq !== turn.seq);
  if (!turn.text && !turn.open) return rest;
  return [...rest, turn].sort((a, b) => a.seq - b.seq);
}

/** The list without turns that have no text: a bubble still waiting when the talk ends goes away (AC-7). */
export const endPending = (turns: Turn[]): Turn[] => turns.filter((t) => t.text !== "");

/** What a review point is about, in the order the window shows the groups. */
export const REVIEW_KINDS = ["mistake", "phrase", "vocabulary"] as const;
export type ReviewKind = (typeof REVIEW_KINDS)[number];

/** One point of a review: your words, the better version, and why (spec 0011). */
export interface ReviewItem {
  kind: ReviewKind;
  quote: string;
  better: string;
  note: string | null;
}

/** A talk's review as the bot answers it (spec 0011). */
export interface Review {
  status: "working" | "ready" | "too_short" | "failed";
  /** Why it failed; null unless `status` is `failed`. */
  reason: string | null;
  items: ReviewItem[];
}

/** The review before the bot has answered. */
export const WRITING: Review = { status: "working", reason: null, items: [] };

/** How long the window waits for a review before it calls it failed (spec 0011). */
export const REVIEW_TIMEOUT_MS = 60_000;

function parseItem(data: unknown): ReviewItem | null {
  if (typeof data !== "object" || data === null) return null;
  const d = data as Record<string, unknown>;
  const kind = REVIEW_KINDS.find((k) => k === d.kind);
  if (!kind || typeof d.quote !== "string" || typeof d.better !== "string") return null;
  if (d.note !== null && typeof d.note !== "string") return null;
  return { kind, quote: d.quote, better: d.better, note: d.note };
}

/** The `/api/review` answer as a Review, or null for any wrong field; a wrong item is left out. */
export function parseReview(data: unknown): Review | null {
  if (typeof data !== "object" || data === null) return null;
  const d = data as Record<string, unknown>;
  const { status, reason, items } = d;
  if (status !== "working" && status !== "ready" && status !== "too_short" && status !== "failed") return null;
  if ((reason !== null && typeof reason !== "string") || !Array.isArray(items)) return null;
  return { status, reason, items: items.map(parseItem).filter((i) => i !== null) };
}

/** One scenario as the window lists it (spec 0010); the bot keeps the part and the opening to itself. */
export interface Scenario {
  id: string;
  name: string;
  /** Short enough for the header. */
  tag: string;
}

/** The default scenario, and the whole list until the bot has sent its own. */
export const FREE_TALK: Scenario = { id: "free_talk", name: "Free talk", tag: "free talk" };

function parseScenario(data: unknown): Scenario | null {
  if (typeof data !== "object" || data === null) return null;
  const d = data as Record<string, unknown>;
  if (typeof d.id !== "string" || typeof d.name !== "string" || typeof d.tag !== "string") return null;
  return { id: d.id, name: d.name, tag: d.tag };
}

/** `health.scenarios` as the list; free talk alone when it is missing, malformed, or lacks free talk. Never throws. */
export function parseScenarios(data: unknown): Scenario[] {
  if (!Array.isArray(data)) return [FREE_TALK];
  const list = data.map(parseScenario).filter((s) => s !== null);
  return list.length === data.length && list.some((s) => s.id === FREE_TALK.id) ? list : [FREE_TALK];
}

/** Media query for Reduce motion, the one source for the wave and for following the latest turn (AC-10). */
export const REDUCE_MOTION = "(prefers-reduced-motion: reduce)";

/** How close to the bottom, in px, still counts as following the latest turn (spec 0007). */
export const FOLLOW_SLACK_PX = 24;

/** Whether a scroller is at its bottom, within FOLLOW_SLACK_PX. */
export const atBottom = (scrollTop: number, scrollHeight: number, clientHeight: number) =>
  scrollHeight - scrollTop - clientHeight <= FOLLOW_SLACK_PX;

const pad2 = (n: number) => String(n).padStart(2, "0");

/** Session clock: mm:ss up to 59:59, then h:mm:ss (AC-12). */
export function formatSessionClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));

/** RMS of time domain samples mapped from -60 dB..0 dB to 0..1, clamped (spec 0003, Value sourcing: mic level). */
export function levelFromSamples(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const v of samples) sum += v * v;
  const rms = Math.sqrt(sum / samples.length);
  if (rms <= 0) return 0;
  const db = 20 * Math.log10(rms);
  return clamp01((db + 60) / 60);
}

/** What the wave shows. */
export type WaveMode = "idle" | "listening" | "thinking" | "speaking";

export const waveModeFor = (voice: Voice): WaveMode => (voice === "your-turn" ? "idle" : voice);

/** Wave speed per mode (spec 0003, VoiceWave). */
export const waveSpeed = (mode: WaveMode) => (mode === "idle" ? 0.02 : mode === "thinking" ? 0.03 : 0.08);

/** Wave amplitude for a level: thinking is fixed and low; otherwise follow the level with a small floor. */
export const waveAmplitude = (mode: WaveMode, level: number) =>
  mode === "thinking" ? 0.15 : clamp01(Math.max(0.05, mode === "idle" ? 0 : level * 1.4));

/** The one still frame drawn with Reduce motion on (AC-6). */
export const stillAmplitude = (mode: WaveMode) =>
  mode === "listening" || mode === "speaking" ? 0.5 : waveAmplitude(mode, 0);
