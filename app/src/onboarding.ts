// The first run steps (spec 0008): which one the window shows, and what it says. Pure: no I/O here.

import type { Health, MicPermission } from "./botLink";

/** A step that stands between the app and a talk; `mic-wait` is the moment before macOS has been read. */
export type Step = "mic-wait" | "mic-ask" | "mic-denied" | "key";

/** The `/health` codes the key form fixes. */
const KEY_CODES = ["gemini_key", "gemini_key_invalid"];

/** Whether what is missing is a working key. */
export const needsKey = (health: Health) => health.missing.some((code) => KEY_CODES.includes(code));

/** The step to show, or null for the usual window: microphone first, then the key (spec 0008, Which screen). */
export function onboardingStep(mic: MicPermission | null, phase: { kind: string; health?: Health }): Step | null {
  // A stopped tutor shows its own screen, and a talk that is on already has both.
  if (phase.kind === "failed" || phase.kind === "connecting" || phase.kind === "live") return null;
  if (mic === null) return "mic-wait";
  if (mic === "undetermined") return "mic-ask";
  if (mic === "denied") return "mic-denied";
  return phase.kind === "missing" && phase.health && needsKey(phase.health) ? "key" : null;
}

/** Whether Google turned the stored key down, rather than there being none. */
export const keyRejected = (health: Health) => health.missing.includes("gemini_key_invalid");

export const MIC_ASK_BLOCK = {
  label: "Microphone",
  title: "Let me hear you",
  line: "Sam listens while a talk is on. macOS asks you once.",
};

export const MIC_DENIED_BLOCK = {
  label: "Microphone",
  title: "I can’t hear you",
  line: "macOS is blocking the microphone for English Skills.",
};

export const keyBlock = (rejected: boolean) =>
  rejected
    ? {
        label: "Gemini key",
        title: "That key did not work",
        line: "Google rejected it. Copy all of it and paste it again.",
      }
    : {
        label: "Gemini key",
        title: "Paste your API key",
        line: "It is kept in your Mac’s Keychain and never shown again.",
      };

export const KEY_CHECK_BLOCK = {
  label: "Gemini key",
  title: "Checking your key",
  line: "Asking Google whether it works. This takes a few seconds.",
};
