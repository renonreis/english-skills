// How the window finds and checks the bot (spec 0001, lifecycle and AC-1, AC-3).

import { invoke } from "@tauri-apps/api/core";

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
}

export const POLL_MS = 500;
export const READY_TIMEOUT_MS = 90_000;

export const getBotInfo = () => invoke<BotInfo>("bot_info");
export const restartBot = () => invoke<BotInfo>("restart_bot");
export const openMicSettings = () => invoke<void>("open_mic_settings");

export const botUrl = (info: BotInfo, path: string) => `http://127.0.0.1:${info.port}${path}`;

export const authHeaders = (info: BotInfo) =>
  new Headers({ Authorization: `Bearer ${info.token}` });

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
    stream.getTracks().forEach((t) => t.stop());
    return settings;
  } catch (e) {
    console.warn("Microphone request failed", e);
    return "denied";
  }
}
