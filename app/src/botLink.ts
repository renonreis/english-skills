// How the window finds and checks the bot (spec 0001, lifecycle and AC-1, AC-3).

import { invoke } from "@tauri-apps/api/core";
import { parseReview, type Review } from "./live";
import { parseTalk, parseTalkPage, type Talk, type TalkPage, type TalkRow } from "./pastTalks";
import type { VoiceChoice, VoiceList } from "./voices";

export interface BotInfo {
  port: number;
  token: string;
  log_path: string;
  error: string | null;
}

export interface Health {
  status: "loading" | "ready" | "missing" | "failed";
  missing: string[];
  fix: string | null;
  /** The scenarios the bot offers (spec 0010), read with `parseScenarios`; absent when the bot did not answer. */
  scenarios?: unknown;
}

export const POLL_MS = 500;
export const READY_TIMEOUT_MS = 90_000;

export const getBotInfo = () => invoke<BotInfo>("bot_info");
export const restartBot = () => invoke<BotInfo>("restart_bot");
export const openMicSettings = () => invoke<void>("open_mic_settings");

/** What macOS has decided about the microphone; reading it never asks (spec 0008). */
export type MicPermission = "undetermined" | "granted" | "denied";
export const getMicPermission = () => invoke<MicPermission>("mic_permission");
/** Store the Gemini API key in the Keychain; rejects with a line safe to show (spec 0008). */
export const saveApiKey = (key: string) => invoke<void>("save_api_key", { key });
export const openKeyPage = () => invoke<void>("open_key_page");

export const botUrl = (info: BotInfo, path: string) => `http://127.0.0.1:${info.port}${path}`;

export const authHeaders = (info: BotInfo) => new Headers({ Authorization: `Bearer ${info.token}` });

/** One health check; a refused connection while the bot boots reads as "loading". */
export async function checkHealth(info: BotInfo): Promise<Health> {
  try {
    const r = await fetch(botUrl(info, "/health"), { headers: authHeaders(info) });
    if (!r.ok) return { status: "failed", missing: [], fix: `Health check answered ${r.status}` };
    return (await r.json()) as Health;
  } catch {
    return { status: "loading", missing: [], fix: null };
  }
}

/** One talk's review, or null when the bot cannot answer now; `retry` asks again for a failed one (spec 0011). */
export async function fetchReview(info: BotInfo, talk: string, retry = false): Promise<Review | null> {
  try {
    const r = await fetch(botUrl(info, `/api/review/${encodeURIComponent(talk)}`), {
      method: retry ? "POST" : "GET",
      headers: authHeaders(info),
    });
    return r.ok ? parseReview(await r.json()) : null;
  } catch {
    return null;
  }
}

/** Tell the bot the key changed, so its next health answer is a fresh one (spec 0008). */
export async function recheckHealth(info: BotInfo): Promise<void> {
  try {
    await fetch(botUrl(info, "/api/recheck"), { method: "POST", headers: authHeaders(info) });
  } catch (e) {
    console.warn("Recheck failed", e);
  }
}

/**
 * Ask for the microphone with echo cancellation on, then release it.
 * Returns the settings the web view actually applied, or "denied".
 */
export async function probeMicrophone(): Promise<MediaTrackSettings | "denied"> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const settings = stream.getAudioTracks()[0]?.getSettings() ?? {};
    for (const t of stream.getTracks()) t.stop();
    return settings;
  } catch (e) {
    console.warn("Microphone request failed", e);
    return "denied";
  }
}

/** The voice the next talk uses, or null when the bot cannot say (spec 0009). */
export async function fetchVoice(info: BotInfo): Promise<VoiceChoice | null> {
  try {
    const r = await fetch(botUrl(info, "/api/voice"), { headers: authHeaders(info) });
    return r.ok ? ((await r.json()) as VoiceChoice) : null;
  } catch {
    return null;
  }
}

/** Google's preset voices as the bot lists them, or why there are none (spec 0009). */
export async function fetchVoices(info: BotInfo): Promise<VoiceList> {
  try {
    const r = await fetch(botUrl(info, "/api/voices"), { headers: authHeaders(info) });
    return r.ok ? ((await r.json()) as VoiceList) : { voices: [], missing: null };
  } catch {
    return { voices: [], missing: null };
  }
}

/** Keep a listed voice for the talks to come; the choice as saved, or null when it was not (spec 0009). */
export async function saveVoice(info: BotInfo, voice: string): Promise<VoiceChoice | null> {
  const headers = authHeaders(info);
  headers.set("content-type", "application/json");
  try {
    const r = await fetch(botUrl(info, "/api/voice"), { method: "PUT", headers, body: JSON.stringify({ voice }) });
    return r.ok ? ((await r.json()) as VoiceChoice) : null;
  } catch {
    return null;
  }
}

/** The bot's `detail` for a request it refused, as one code. */
async function refusal(r: Response): Promise<string> {
  const body = await r.json().catch(() => null);
  return typeof body?.detail === "string" ? body.detail : "unreachable";
}

/** One page of past talks, older than `before` when given; or why there is none, as a code (spec 0012). */
export async function fetchTalks(info: BotInfo, before?: TalkRow): Promise<TalkPage | string> {
  const query = before ? `?before_at=${encodeURIComponent(before.startedAt)}&before_id=${before.id}` : "";
  try {
    const r = await fetch(botUrl(info, `/api/sessions${query}`), { headers: authHeaders(info) });
    if (!r.ok) return await refusal(r);
    return parseTalkPage(await r.json()) ?? "unreachable";
  } catch {
    return "unreachable";
  }
}

/** One whole past talk, or null when the bot cannot give it (spec 0012). */
export async function fetchTalk(info: BotInfo, id: number): Promise<Talk | null> {
  try {
    const r = await fetch(botUrl(info, `/api/sessions/${id}`), { headers: authHeaders(info) });
    return r.ok ? parseTalk(await r.json()) : null;
  } catch {
    return null;
  }
}

/** Delete a past talk; true when it is gone, also when it already was (spec 0012). */
export async function deleteTalk(info: BotInfo, id: number): Promise<boolean> {
  try {
    const r = await fetch(botUrl(info, `/api/sessions/${id}`), { method: "DELETE", headers: authHeaders(info) });
    return r.ok || r.status === 404;
  } catch {
    return false;
  }
}

/** Ask for a past talk's review; how it stands now, or a failed one saying why it was not asked (spec 0012). */
export async function writeTalkReview(info: BotInfo, id: number): Promise<Review> {
  const failed = (reason: string): Review => ({ status: "failed", reason, items: [] });
  try {
    const r = await fetch(botUrl(info, `/api/sessions/${id}/review`), { method: "POST", headers: authHeaders(info) });
    if (!r.ok) return failed(await refusal(r));
    return parseReview(await r.json()) ?? failed("gemini_error");
  } catch {
    return failed("gemini_error");
  }
}
