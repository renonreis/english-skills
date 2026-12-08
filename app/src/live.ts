// Pure rules for the live view (spec 0003, Feature design and Value sourcing): who has the floor, the caption,
// the clocks, and how a voice level becomes a wave amplitude. No I/O here, so each rule is easy to check alone.

/** Who has the floor while live (spec 0003, voice state machine). */
export type Voice = "your-turn" | "listening" | "held" | "thinking" | "speaking";

/** The client events the voice state machine reads. */
export type VoiceEvent = "user-started" | "user-stopped" | "bot-started" | "bot-stopped" | "turn-held" | "turn-resumed";

/** Next voice state; the last event wins on overlap, and talking over the tutor goes straight to listening. */
export function nextVoice(voice: Voice, event: VoiceEvent): Voice {
  switch (event) {
    case "user-started":
      return "listening";
    case "turn-held":
      return voice === "listening" ? "held" : voice;
    case "turn-resumed":
      return voice === "held" ? "listening" : voice;
    case "user-stopped":
      return voice === "listening" || voice === "held" ? "thinking" : voice;
    case "bot-started":
      return "speaking";
    case "bot-stopped":
      return voice === "speaking" ? "your-turn" : voice;
  }
}

/** The tutor caption: the text of its current reply, and whether the next spoken text starts a new one. */
export interface Caption {
  text: string;
  startNew: boolean;
}

export const EMPTY_CAPTION: Caption = { text: "", startNew: true };

/** You started speaking: keep the last caption on screen, but the next spoken text starts a new one (AC-7). */
export const captionOnUserSpeech = (caption: Caption): Caption => ({ ...caption, startNew: true });

/** One spoken BotOutput: start a new caption or grow the current one, trimmed and joined with one space (AC-7). */
export function captionOnSpoken(caption: Caption, text: string): Caption {
  const part = text.trim();
  if (!part) return caption;
  if (caption.startNew || !caption.text) return { text: part, startNew: false };
  return { text: `${caption.text} ${part}`, startNew: false };
}

/** The caption is muted unless the tutor is speaking its current reply. */
export const captionMuted = (caption: Caption, voice: Voice) => caption.startNew || voice !== "speaking";

const pad2 = (n: number) => String(n).padStart(2, "0");

/** Session clock: mm:ss up to 59:59, then h:mm:ss (AC-12). */
export function formatSessionClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
}

/** Echo test clock: m:ss from 0:00, counting on past 0:30 until the result (AC-9). */
export function formatEchoClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${pad2(total % 60)}`;
}

/** The echo test clip's nominal length, the length the bot's ECHO_TEST_TEXT aims for. */
export const ECHO_TEST_NOMINAL_MS = 30_000;

/** How full the echo test bar is: fills over 30 s, then stays full until the result. */
export const echoProgress = (elapsedMs: number) => Math.min(1, Math.max(0, elapsedMs / ECHO_TEST_NOMINAL_MS));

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

/** What the wave shows. The held turn is "listening" drawn dimmed. */
export type WaveMode = "idle" | "listening" | "thinking" | "speaking";

export const waveModeFor = (voice: Voice): WaveMode =>
  voice === "your-turn" ? "idle" : voice === "held" ? "listening" : voice;

/** Wave speed per mode (spec 0003, VoiceWave). */
export const waveSpeed = (mode: WaveMode) => (mode === "idle" ? 0.02 : mode === "thinking" ? 0.03 : 0.08);

/** Wave amplitude for a level: thinking is fixed and low; otherwise follow the level with a small floor. */
export const waveAmplitude = (mode: WaveMode, level: number) =>
  mode === "thinking" ? 0.15 : clamp01(Math.max(0.05, mode === "idle" ? 0 : level * 1.4));

/** The one still frame drawn with Reduce motion on (AC-6). */
export const stillAmplitude = (mode: WaveMode) =>
  mode === "listening" || mode === "speaking" ? 0.5 : waveAmplitude(mode, 0);
