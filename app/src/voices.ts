// Sam's voice and accent in the window (spec 0009): the shapes the bot answers with, the accent names, and the
// voice screen's filters and lines. The bot owns the list's order and the saved choice.

/** The voice the next talk uses. */
export interface VoiceChoice {
  voice: string;
  language: string;
  name: string;
}

/** One of Google's preset voices as the bot lists it. */
export interface PresetVoice {
  id: string;
  name: string;
  language: string;
  accent: string;
  gender: string;
  pitch: string;
  description: string;
}

/** The list, or `missing`: why there is none (a `/health` code, or null when the bot did not say). */
export interface VoiceList {
  voices: PresetVoice[];
  missing: string | null;
}

/** The accents offered, by the locale each voice carries. */
export const ACCENTS = [
  { language: "en-US", label: "American" },
  { language: "en-GB", label: "British" },
  { language: "en-AU", label: "Australian" },
  { language: "en-IN", label: "Indian" },
] as const;

/** The gender filter; a neutral voice shows under All only. */
export const GENDERS = [
  { value: "all", label: "All" },
  { value: "female", label: "Female" },
  { value: "male", label: "Male" },
] as const;

export type Gender = (typeof GENDERS)[number]["value"];

/** The accent word for a locale. */
export const accentLabel = (language: string) =>
  ACCENTS.find((accent) => accent.language === language)?.label ?? language;

/** Google takes `Kore` and `kore` alike. */
export const sameVoice = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();

/** The voices of one accent and gender, in the order the bot sent them. */
export const filterVoices = (voices: PresetVoice[], language: string, gender: Gender) =>
  voices.filter((voice) => voice.language === language && (gender === "all" || voice.gender === gender));

/** Google's accent word, gender, and pitch on one line. */
export const voiceDetails = (voice: PresetVoice) =>
  [voice.accent, voice.gender, voice.pitch && `${voice.pitch} pitch`].filter(Boolean).join(" · ");

/** The short details of a voice that is not marked: where the accent is from, and the gender. */
export const voiceSummary = (voice: PresetVoice) =>
  [voice.accent.replace(/ English$/, ""), voice.gender].filter(Boolean).join(" · ");

const NO_LIST_TEXT: Record<string, string> = {
  internet: "Gemini is not reachable. Check your internet connection.",
  gemini_down: "Gemini is not answering right now.",
  gemini_key: "Your Gemini API key is not set.",
  gemini_key_invalid: "Google rejected your Gemini API key.",
  gemini_quota: "You reached a Gemini free tier limit. Wait a minute.",
  gemini_model: "This Gemini model is not available to your key.",
  keychain: "The Keychain could not be read.",
};

/** The one line that says why there is no list. */
export const noListLine = (missing: string | null) => NO_LIST_TEXT[missing ?? ""] ?? "The voices could not be loaded.";
