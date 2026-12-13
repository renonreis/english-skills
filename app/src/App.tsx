// The tutor window (spec 0001 lifecycle, spec 0003 look): start the bot, wait for ready, then talk over local
// WebRTC. Every state uses the same frame: header, a scrolling stage, and pinned actions; a talk adds the transcript,
// and after it a Review tab beside the transcript (spec 0011).
// A first run goes through the microphone and the API key before it (spec 0008).

import { LogLevel, logger, PipecatClient, RTVIEvent } from "@pipecat-ai/client-js";
import { PipecatClientAudio, PipecatClientProvider } from "@pipecat-ai/client-react";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { listen } from "@tauri-apps/api/event";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import {
  authHeaders,
  type BotInfo,
  botUrl,
  checkHealth,
  fetchVoice,
  getBotInfo,
  getMicPermission,
  type Health,
  type MicPermission,
  openKeyPage,
  openMicSettings,
  POLL_MS,
  probeMicrophone,
  READY_TIMEOUT_MS,
  recheckHealth,
  restartBot,
  saveApiKey,
} from "./botLink";
import {
  applyTurn,
  endPending,
  FREE_TALK,
  formatSessionClock,
  nextVoice,
  parseScenarios,
  parseTurn,
  type Scenario,
  type Turn,
  type Voice,
  type VoiceEvent,
  waveModeFor,
} from "./live";
import { LocalMicManager } from "./localMedia";
import {
  KEY_CHECK_BLOCK,
  keyBlock,
  keyRejected,
  MIC_ASK_BLOCK,
  MIC_DENIED_BLOCK,
  needsKey,
  onboardingStep,
  type Step,
} from "./onboarding";
import { ChoiceRow } from "./ui/ChoiceRow";
import { HeadphonesIcon, WarningIcon } from "./ui/icons";
import { KeyForm } from "./ui/KeyForm";
import { Notice } from "./ui/Notice";
import { PastTalks } from "./ui/PastTalks";
import { ReviewPanel, reviewAnnouncement, type View, ViewTabs } from "./ui/Review";
import { StatusPill, type Tone } from "./ui/StatusPill";
import { TalkButton } from "./ui/TalkButton";
import { Transcript } from "./ui/Transcript";
import { VoicePicker } from "./ui/VoicePicker";
import { VoiceWave } from "./ui/VoiceWave";
import { useReview } from "./useReview";
import { accentLabel, type VoiceChoice } from "./voices";
import "./App.css";

type Phase =
  | { kind: "starting"; checkingKey?: boolean }
  | { kind: "missing"; health: Health }
  | { kind: "failed"; reason: string }
  | { kind: "ready" }
  | { kind: "mic-blocked" }
  | { kind: "connecting" }
  | { kind: "live" }
  | { kind: "disconnected" };

// One line per item /health reports missing (spec 0004, Window).
const MISSING_TEXT: Record<string, string> = {
  gemini_key: "Your Gemini API key is not set.",
  gemini_key_invalid: "Google rejected your Gemini API key.",
  internet: "Gemini is not reachable. Check your internet connection.",
  gemini_down: "Gemini is not answering right now. It will retry by itself.",
  gemini_model: "This Gemini model is not available to your key.",
  gemini_quota: "You reached a Gemini free tier limit. Wait a minute.",
  keychain: "The Keychain could not be read.",
};

const missingLine = (code: string) => MISSING_TEXT[code] ?? `Missing: ${code}.`;

// These do not recover by themselves: they need the app opened again (spec 0004, Window).
const needsReopen = (health: Health) => health.missing.some((m) => m === "gemini_model" || m === "keychain");

// Why Gemini ended a talk, by the bot's `engine_error` code (spec 0004, Window); shown on Disconnected.
const ENGINE_ERROR_TEXT: Record<string, string> = {
  gemini_quota: "The talk ended: you reached a Gemini free tier limit. Wait a minute, then press Start.",
  gemini_key_invalid: "The talk ended: Google rejected your API key.",
  internet: "The talk ended: the connection to Gemini was lost. Check your internet, then press Start.",
  gemini_voice: "The talk ended: Google does not offer this voice any more. Choose another voice, then press Start.",
  gemini_error: "The talk ended: Gemini closed the session. Press Start to try again.",
};

const engineErrorLine = (code: string) => ENGINE_ERROR_TEXT[code] ?? ENGINE_ERROR_TEXT.gemini_error;

const COUNT_WORDS = ["", "One thing is", "Two things are", "Three things are", "Four things are", "Five things are"];
const missingTitle = (n: number) => `${COUNT_WORDS[n] ?? `${n} things are`} missing`;

interface Block {
  label: string;
  title: string;
  line: string;
  tutor?: boolean;
}

const VOICE_BLOCK: Record<Voice, Block> = {
  "your-turn": { label: "You", title: "Your turn", line: "Say something. The tutor is listening." },
  listening: { label: "You", title: "Listening", line: "Pause when you finish. It answers right away." },
  thinking: { label: "Tutor", title: "Thinking", line: "Working on a reply.", tutor: true },
  speaking: { label: "Tutor", title: "Speaking", line: "Talk over it any time to cut in.", tutor: true },
};

function blockFor(phase: Phase, voice: Voice, step: Step | null, scenario: string): Block {
  if (step === "mic-ask") return MIC_ASK_BLOCK;
  if (step === "mic-denied") return MIC_DENIED_BLOCK;
  if (step === "key" && phase.kind === "missing") return keyBlock(keyRejected(phase.health));
  if (step === "mic-wait" || phase.kind === "starting") {
    if (phase.kind === "starting" && phase.checkingKey) return KEY_CHECK_BLOCK;
    return { label: "Setup", title: "Getting ready", line: "Checking your Gemini key and connection." };
  }
  switch (phase.kind) {
    case "connecting":
      return { label: scenario, title: "Connecting", line: "Opening the line to the tutor." };
    case "ready":
      return {
        label: scenario,
        title: "Ready when you are",
        line: "Press Start and say hello. Free tier: Google may use what you say to improve its products.",
      };
    case "missing":
      return {
        label: "Setup",
        title: missingTitle(phase.health.missing.length),
        line: missingLine(phase.health.missing[0] ?? ""),
      };
    case "mic-blocked":
      return MIC_DENIED_BLOCK;
    case "failed":
      return { label: "Error", title: "The tutor stopped", line: `${phase.reason} Restart usually fixes it.` };
    case "disconnected":
      return {
        label: scenario,
        title: "Connection dropped",
        line: "The tutor is still running. Press Start to talk again.",
      };
    case "live":
      return VOICE_BLOCK[voice];
  }
}

function pillFor(phase: Phase, clock: string, step: Step | null): { tone: Tone; label: string } {
  if (step === "mic-ask" || step === "key") return { tone: "warning", label: "Setup needed" };
  if (step === "mic-denied") return { tone: "negative", label: "Mic blocked" };
  if (step === "mic-wait") return { tone: "informative", label: "Starting" };
  switch (phase.kind) {
    case "starting":
      return { tone: "informative", label: "Starting" };
    case "ready":
      return { tone: "neutral", label: "Ready" };
    case "connecting":
      return { tone: "neutral", label: "Connecting" };
    case "missing":
      return { tone: "warning", label: "Setup needed" };
    case "mic-blocked":
      return { tone: "negative", label: "Mic blocked" };
    case "failed":
      return { tone: "negative", label: "Stopped" };
    case "disconnected":
      return { tone: "warning", label: "Disconnected" };
    case "live":
      return { tone: "positive", label: `Live · ${clock}` };
  }
}

/** Shown under the transcript on `echo_suspected`; it stays until the next Start, Stop, or Disconnected (AC-9). */
const ECHO_NOTICE = (
  <Notice tone="informative" icon={<HeadphonesIcon />} title="The tutor may be hearing itself" body="Use headphones." />
);

const silent = () => 0;

const KEY_FORM_ID = "es-key-form";

/** The microphone screen's note: your voice leaves the Mac, said before macOS asks (spec 0008, AC-1). */
const VOICE_NOTICE = (
  <Notice
    tone="informative"
    title="Where your voice goes"
    body="To Google’s Gemini, only during a talk. On the free tier Google may use what you say to improve its products."
  />
);

const MIC_BLOCKED_NOTICE = (
  <Notice
    tone="warning"
    title="Allow it in System Settings"
    command="Privacy & Security › Microphone"
    action={{ label: "Open", onPress: openMicSettings }}
    body="Turn on English Skills, then press Try again. If this screen stays, quit and open the app again."
  />
);

export default function App() {
  const [info, setInfo] = useState<BotInfo | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "starting" });
  const [voice, setVoice] = useState<Voice>("your-turn");
  // The turns the bot sent, drawn as they are (spec 0007). Cleared at Start and on a bot restart, never at Stop.
  const [turns, setTurns] = useState<Turn[]>([]);
  // The last talk's id, which its review is asked with (spec 0011). Cleared like the turns.
  const [talk, setTalk] = useState<string | null>(null);
  const [view, setView] = useState<View>("review");
  const [echoSuspected, setEchoSuspected] = useState(false);
  // The voice the next talk uses, and whether the voice screen is open (spec 0009).
  const [voiceChoice, setVoiceChoice] = useState<VoiceChoice | null>(null);
  const [picking, setPicking] = useState(false);
  // Whether the past talks screen is open (spec 0012).
  const [browsing, setBrowsing] = useState(false);
  // The last `engine_error` code of this talk; Disconnected shows its line until the next Start (AC-9).
  const [engineError, setEngineError] = useState<string | null>(null);
  const [liveSince, setLiveSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [client, setClient] = useState<PipecatClient | null>(null);
  // What the bot offers to practice, and your pick: kept while the app is open, never saved (spec 0010, AC-2).
  const [scenarios, setScenarios] = useState<Scenario[]>([FREE_TALK]);
  const [scenarioId, setScenarioId] = useState(FREE_TALK.id);
  // What macOS says about the microphone; null until it is read (spec 0008).
  const [micPermission, setMicPermission] = useState<MicPermission | null>(null);
  const [asking, setAsking] = useState(false);
  const [micFailed, setMicFailed] = useState(false);
  const [keyTyped, setKeyTyped] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);
  const [savingKey, setSavingKey] = useState(false);
  // Bumped after a key is saved, so health answers asked for before it are dropped.
  const [checkRound, setCheckRound] = useState(0);
  const startedAt = useRef(Date.now());
  // Bumped on every Start, Stop, Disconnected, and failure: events from an older talk change nothing (AC-11).
  const session = useRef(0);
  const mic = useRef<LocalMicManager | null>(null);
  const level = useRef<() => number>(silent);
  const talkButton = useRef<HTMLButtonElement>(null);
  const restartButton = useRef<HTMLButtonElement>(null);
  const micButton = useRef<HTMLButtonElement>(null);
  const voiceButton = useRef<HTMLButtonElement>(null);
  // Set when you leave the voice screen, so the focus goes back to its button.
  const returnToVoiceButton = useRef(false);
  const historyButton = useRef<HTMLButtonElement>(null);
  const returnToHistoryButton = useRef(false);
  // The Space keydown the window acted on; its keyup must not press the focused TalkButton a second time.
  const swallowSpaceUp = useRef(false);

  // The wave reads your microphone while you hold the floor, the tutor's level while it speaks, else nothing.
  useEffect(() => {
    level.current =
      voice === "listening"
        ? () => mic.current?.micLevel() ?? 0
        : voice === "speaking"
          ? () => mic.current?.botLevel() ?? 0
          : silent;
  }, [voice]);

  /** Back to a quiet live view: wave at rest, no clock, no notice, levels at 0. The turns stay for reading back. */
  const resetLive = useCallback(() => {
    session.current++;
    setVoice("your-turn");
    setTurns(endPending);
    setEchoSuspected(false);
    setLiveSince(null);
    level.current = silent;
  }, []);

  // Find the bot, then poll /health until it is ready (or fails).
  const boot = useCallback(async (fresh: BotInfo) => {
    setInfo(fresh);
    startedAt.current = Date.now();
    setPhase(fresh.error ? { kind: "failed", reason: fresh.error } : { kind: "starting" });
  }, []);

  useEffect(() => {
    getBotInfo().then(boot);
    const unlisten = listen<number>("bot-exited", (e) => {
      resetLive();
      setPhase({ kind: "failed", reason: `The bot process exited (code ${e.payload}).` });
    });
    return () => {
      unlisten.then((f) => f());
    };
  }, [boot, resetLive]);

  // Read the permission until it is granted, so a change in System Settings moves the window on (AC-3).
  useEffect(() => {
    if (micPermission === "granted") return;
    let stale = false;
    const read = () =>
      getMicPermission()
        .catch((e): MicPermission => {
          // Without an answer, fall back to asking at Start.
          console.warn("Could not read the microphone permission", e);
          return "granted";
        })
        .then((permission) => {
          if (!stale) setMicPermission(permission);
        });
    read();
    const timer = setInterval(read, POLL_MS);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [micPermission]);

  const polling = phase.kind === "starting" || phase.kind === "missing";
  // biome-ignore lint/correctness/useExhaustiveDependencies: checkRound restarts the poll after a key is saved.
  useEffect(() => {
    if (!info || !polling) return;
    let stale = false;
    const timer = setInterval(async () => {
      const health = await checkHealth(info);
      if (stale) return;
      if (health.status === "ready") {
        const list = parseScenarios(health.scenarios);
        setScenarios(list);
        // A restarted bot may no longer offer your pick.
        setScenarioId((id) => (list.some((s) => s.id === id) ? id : FREE_TALK.id));
        setPhase({ kind: "ready" });
      } else if (health.status === "missing") setPhase({ kind: "missing", health });
      else if (health.status === "failed") setPhase({ kind: "failed", reason: health.fix ?? "The bot failed." });
      else if (Date.now() - startedAt.current > READY_TIMEOUT_MS)
        setPhase({ kind: "failed", reason: "The bot did not get ready within 90 seconds." });
    }, POLL_MS);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [info, polling, checkRound]);

  /** Ask the bot for a fresh answer and wait for it on the checking screen (spec 0008). */
  const checkKeyAgain = useCallback(async (bot: BotInfo) => {
    await recheckHealth(bot);
    startedAt.current = Date.now();
    setPhase({ kind: "starting", checkingKey: true });
    setCheckRound((round) => round + 1);
  }, []);

  // A Start the bot refuses over the key (removed or rejected since Ready) ends here as Disconnected, once the
  // client gives up retrying: show the key screen instead (spec 0008).
  useEffect(() => {
    if (!info || phase.kind !== "disconnected") return;
    let stale = false;
    checkHealth(info).then((health) => {
      if (!stale && health.status === "missing" && needsKey(health)) setPhase({ kind: "missing", health });
    });
    return () => {
      stale = true;
    };
  }, [info, phase.kind]);

  // A talk Google ended over the key leads back to the key screen (spec 0008, AC-5).
  useEffect(() => {
    if (info && phase.kind === "disconnected" && engineError === "gemini_key_invalid") checkKeyAgain(info);
  }, [info, phase.kind, engineError, checkKeyAgain]);

  const saveKey = async (key: string) => {
    if (!info) return;
    setKeyError(null);
    setSavingKey(true);
    try {
      await saveApiKey(key);
      await checkKeyAgain(info);
    } catch (e) {
      setKeyError(String(e));
    } finally {
      setSavingKey(false);
    }
  };

  // Allow microphone and Try again: getUserMedia is what makes macOS ask (spec 0008, AC-1).
  const askMicrophone = async () => {
    setAsking(true);
    setMicFailed(false);
    const probe = await probeMicrophone();
    const permission = probe === "denied" ? await getMicPermission().catch(() => null) : "granted";
    if (permission) setMicPermission(permission);
    setMicFailed(probe === "denied" && permission === "undetermined");
    setAsking(false);
  };

  const step = onboardingStep(micPermission, phase);

  // Each microphone screen puts the focus on its button (AC-9).
  useEffect(() => {
    if ((step === "mic-ask" && !asking) || step === "mic-denied") micButton.current?.focus();
  }, [step, asking]);

  // Tutor stopped's Restart button takes focus when it appears (AC-4).
  useEffect(() => {
    if (phase.kind === "failed") restartButton.current?.focus();
  }, [phase.kind]);

  // The voice can be changed between talks only: in Ready and Disconnected (spec 0009, AC-6).
  const voicePhase = step === null && (phase.kind === "ready" || phase.kind === "disconnected") ? phase.kind : null;
  const showPicker = picking && voicePhase !== null && info !== null;
  // Past talks open between talks only, like the voice screen (spec 0012, AC-1).
  const showHistory = browsing && voicePhase !== null && info !== null;
  useEffect(() => {
    if (voicePhase) return;
    setPicking(false);
    setBrowsing(false);
  }, [voicePhase]);

  // Read the choice for the button each time the window enters Ready or Disconnected.
  useEffect(() => {
    if (!info || !voicePhase) return;
    let stale = false;
    fetchVoice(info).then((choice) => {
      if (!stale) setVoiceChoice(choice);
    });
    return () => {
      stale = true;
    };
  }, [info, voicePhase]);

  useEffect(() => {
    if (showPicker || !returnToVoiceButton.current) return;
    returnToVoiceButton.current = false;
    voiceButton.current?.focus();
  }, [showPicker]);

  const closePicker = () => {
    returnToVoiceButton.current = true;
    setPicking(false);
  };

  useEffect(() => {
    if (showHistory || !returnToHistoryButton.current) return;
    returnToHistoryButton.current = false;
    historyButton.current?.focus();
  }, [showHistory]);

  // One tick a second drives the session clock.
  const ticking = liveSince !== null;
  useEffect(() => {
    if (!ticking) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [ticking]);

  const start = async () => {
    if (!info) return;
    // Create the level meter's AudioContext inside the click (or key) that started the talk.
    const manager = new LocalMicManager();
    manager.primeAudio();
    const probe = await probeMicrophone();
    if (probe === "denied") {
      await manager.disconnect();
      // Turned off since the window read it: the denied screen recovers by itself once you allow it again.
      const permission = await getMicPermission().catch(() => null);
      if (permission === "denied") setMicPermission(permission);
      else setPhase({ kind: "mic-blocked" });
      return;
    }
    console.info("Microphone settings", JSON.stringify(probe));
    resetLive();
    setTurns([]);
    setTalk(null);
    setView("review");
    setEngineError(null);
    const current = session.current;
    const live =
      <A extends unknown[]>(fn: (...args: A) => void) =>
      (...args: A) => {
        if (session.current === current) fn(...args);
      };
    const onVoice = (event: VoiceEvent) => live(() => setVoice((v) => nextVoice(v, event)));
    mic.current = manager;
    setPhase({ kind: "connecting" });
    logger.setLevel(LogLevel.DEBUG);
    console.info("Connecting to", botUrl(info, "/api/offer"));
    const pc = new PipecatClient({
      transport: new SmallWebRTCTransport({
        iceServers: [],
        // Offline: the default media manager loads Daily's script from the web.
        mediaManager: manager as never,
      }),
      enableMic: true,
      enableCam: false,
    });
    pc.on(RTVIEvent.UserStartedSpeaking, onVoice("user-started"));
    pc.on(RTVIEvent.UserStoppedSpeaking, onVoice("user-stopped"));
    pc.on(RTVIEvent.BotStartedSpeaking, onVoice("bot-started"));
    pc.on(RTVIEvent.BotStoppedSpeaking, onVoice("bot-stopped"));
    // The bot's remote audio track: the tutor's level is measured on it (spec 0003, Value sourcing).
    pc.on(
      RTVIEvent.TrackStarted,
      live((track: MediaStreamTrack, participant?: { local?: boolean }) => {
        if (track.kind === "audio" && !participant?.local) manager.meterBotTrack(track);
      }),
    );
    pc.on(
      RTVIEvent.Disconnected,
      live(() => {
        resetLive();
        setPhase((p) => (p.kind === "live" || p.kind === "connecting" ? { kind: "disconnected" } : p));
      }),
    );
    pc.on(
      RTVIEvent.ServerMessage,
      live((data: { type?: string; code?: string; id?: unknown }) => {
        if (data.type === "echo_suspected") setEchoSuspected(true);
        else if (data.type === "talk" && typeof data.id === "string") setTalk(data.id);
        else if (data.type === "engine_error") setEngineError(data.code ?? "gemini_error");
        else if (data.type === "turn") {
          const turn = parseTurn(data);
          if (turn) setTurns((list) => applyTurn(list, turn));
        }
      }),
    );
    setClient(pc);
    try {
      await pc.connect({
        webrtcRequestParams: {
          endpoint: botUrl(info, "/api/offer"),
          headers: authHeaders(info),
          // Each choice made before Start is one key of this (spec 0010).
          requestData: { scenario: scenarioId },
        },
      });
      if (session.current !== current) return;
      setLiveSince(Date.now());
      setPhase({ kind: "live" });
    } catch (e) {
      console.error("Connect failed", e);
      if (session.current !== current) return;
      resetLive();
      setPhase({ kind: "failed", reason: `Could not connect to the bot: ${String(e)}` });
    }
  };

  const stop = async () => {
    resetLive();
    setPhase({ kind: "ready" });
    const pc = client;
    setClient(null);
    mic.current = null;
    await pc?.disconnect();
  };

  /** Give up on a talk that is still connecting. The mic closes first, so a connect still on its way goes no further. */
  const cancel = async () => {
    resetLive();
    setTurns([]);
    setTalk(null);
    setPhase({ kind: "ready" });
    const pc = client;
    const manager = mic.current;
    setClient(null);
    mic.current = null;
    await manager?.close();
    await pc?.disconnect();
  };

  const restart = async () => {
    resetLive();
    setTurns([]);
    setTalk(null);
    await client?.disconnect().catch(() => {});
    setClient(null);
    mic.current = null;
    boot(await restartBot());
  };

  // Space starts or stops from anywhere, once per press; Esc stops a live talk (AC-4) or cancels a connecting one,
  // where Space does nothing, so a second press cannot undo your Start.
  // Nothing starts a talk while a first run step is on screen (spec 0008, AC-9).
  // Nor while the voice screen is open: there Esc closes it (spec 0009, AC-10). The past talks screen handles Esc
  // itself (spec 0012, AC-7).
  const keyPhase = showPicker ? "picking" : showHistory ? "history" : step ? "onboarding" : phase.kind;
  const keyActions = useRef({ start, stop, cancel, closePicker, phase: keyPhase });
  keyActions.current = { start, stop, cancel, closePicker, phase: keyPhase };
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      const { start: begin, stop: end, cancel: giveUp, closePicker: close, phase: kind } = keyActions.current;
      if (e.key === "Escape") {
        if (kind === "picking") close();
        if (kind === "live" || kind === "connecting") {
          e.preventDefault();
          if (kind === "live") end();
          else giveUp();
        }
        return;
      }
      if (e.key !== " ") return;
      const focused = document.activeElement;
      // Another button has focus: Space presses it the native way. A dropdown opens with it (spec 0010, AC-10).
      if (focused instanceof HTMLButtonElement && focused !== talkButton.current) return;
      if (focused instanceof HTMLSelectElement) return;
      if (kind === "ready" || kind === "disconnected") begin();
      else if (kind === "live") end();
      else if (kind !== "connecting") return;
      e.preventDefault();
      swallowSpaceUp.current = focused === talkButton.current;
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === " " && swallowSpaceUp.current) {
        e.preventDefault();
        swallowSpaceUp.current = false;
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, []);

  const isLive = phase.kind === "live";
  // The picker is hidden while a talk is on, so a live talk's scenario is still this one (spec 0010, AC-8).
  const scenario = scenarios.find((s) => s.id === scenarioId) ?? FREE_TALK;
  const block = blockFor(phase, voice, step, scenario.name);
  const pill = pillFor(phase, liveSince === null ? "00:00" : formatSessionClock(now - liveSince), step);
  const checkingKey = phase.kind === "starting" && phase.checkingKey === true;
  const waveDim = phase.kind === "starting" || phase.kind === "connecting" || phase.kind === "disconnected";
  // Compact while a talk is on screen: connecting, live, and after it while there is something to read back
  // (spec 0007, AC-6, AC-7; spec 0011).
  const afterTalk = phase.kind === "ready" || phase.kind === "disconnected";
  const finishedTalk = step === null && afterTalk ? talk : null;
  const compact =
    phase.kind === "connecting" || isLive || (step === null && afterTalk && (turns.length > 0 || talk !== null));
  const { review, retry } = useReview(info, finishedTalk);
  // Where the Scenario dropdown is on screen, the header and the state label do not say the scenario again (spec 0010,
  // AC-8). The voice and past talks screens cover it, so the header tag shows there.
  const choosing = voicePhase !== null && !showPicker && !showHistory;
  // After a talk the review needs the room: the two choices share a row, and "Ready when you are" is only read out,
  // while a title that says something went wrong stays (spec 0011, AC-11).
  const reviewing = voicePhase !== null && compact;
  const quiet = reviewing && voicePhase === "ready";
  // No wave once a talk has a review: it would be a flat line taking the review's room (spec 0011, AC-11).
  const showWave =
    !finishedTalk &&
    (step === null || step === "mic-wait") &&
    !checkingKey &&
    ["starting", "connecting", "ready", "disconnected", "live"].includes(phase.kind);

  let stageNotice: ReactNode = null;
  if (step === "mic-ask") {
    stageNotice = (
      <>
        {VOICE_NOTICE}
        {micFailed && (
          <Notice
            tone="warning"
            icon={<WarningIcon />}
            title="macOS did not open the microphone."
            body="Check that one is connected, then try again."
          />
        )}
      </>
    );
  } else if (step === "mic-denied" || phase.kind === "mic-blocked") {
    stageNotice = MIC_BLOCKED_NOTICE;
  } else if (step === "key" && phase.kind === "missing") {
    stageNotice = (
      <>
        <KeyForm
          id={KEY_FORM_ID}
          rejected={keyRejected(phase.health)}
          onTyped={setKeyTyped}
          onSave={saveKey}
          onGetKey={() => openKeyPage().catch((e) => setKeyError(String(e)))}
        />
        {keyError && (
          <div role="alert">
            <Notice tone="negative" icon={<WarningIcon />} title={keyError} />
          </div>
        )}
      </>
    );
  } else if (step === null && phase.kind === "missing") {
    const reopen = needsReopen(phase.health);
    const help = reopen ? "Then quit and open the app again." : "This screen recovers by itself once it finishes.";
    const noFixTitle = !reopen
      ? "This screen recovers by itself"
      : phase.health.missing.includes("gemini_model")
        ? "Edit gemini_model in config.toml, then quit and open the app again."
        : "Quit and open the app again";
    stageNotice = phase.health.fix ? (
      <Notice tone="warning" title="Run this in a terminal" command={phase.health.fix} body={help} />
    ) : (
      <Notice tone="warning" title={noFixTitle} />
    );
  } else if (phase.kind === "disconnected" && engineError) {
    stageNotice = <Notice tone="warning" icon={<WarningIcon />} title={engineErrorLine(engineError)} />;
  } else if (phase.kind === "failed") {
    stageNotice = (
      <Notice
        tone="negative"
        title="Details are in the log"
        command={info?.log_path ?? "~/Library/Logs/english-skills/"}
        body="If it keeps failing, run scripts/setup again."
      />
    );
  }

  return (
    <div className={`es-window${showPicker || showHistory ? " es-window-picking" : ""}`}>
      <header className="es-header">
        <div className="es-brand">
          <span className="es-app-name">English Skills</span>
          {!choosing && <span className="es-tag">{scenario.tag}</span>}
        </div>
        <StatusPill tone={pill.tone} label={pill.label} />
      </header>

      <main className="es-scroll">
        <section
          className={`es-stage${compact ? " es-stage-compact" : ""}${quiet && !showWave ? " es-stage-bare" : ""}`}
        >
          {showWave && <VoiceWave mode={isLive ? waveModeFor(voice) : "idle"} dim={waveDim} levelRef={level} />}
          {/* Hidden, never removed: the title is a live region. */}
          <div className={quiet ? "es-visually-hidden" : "es-state"}>
            {!voicePhase && <p className={`es-label${block.tutor ? " es-label-tutor" : ""}`}>{block.label}</p>}
            <h1 className="es-state-title" aria-live="polite" aria-atomic="true">
              {block.title}
            </h1>
            <p className="es-state-line">{block.line}</p>
          </div>
          {!compact && stageNotice}
        </section>

        {finishedTalk && <ViewTabs view={view} onChange={setView} />}
        {compact &&
          (finishedTalk && view === "review" ? (
            <ReviewPanel review={review} onRetry={retry} />
          ) : (
            <Transcript turns={turns} />
          ))}
        {compact && (echoSuspected || stageNotice) && (
          <div className="es-under">
            {echoSuspected && ECHO_NOTICE}
            {stageNotice}
          </div>
        )}
        {step === null && phase.kind === "missing" && (
          <section className="es-bottom" aria-label="What is missing">
            <ul className="es-rows">
              {phase.health.missing.map((code) => (
                <li key={code} className="es-row">
                  <span className="es-row-icon">
                    <WarningIcon />
                  </span>
                  {missingLine(code)}
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>

      {voicePhase && (
        <div className={`es-choices${reviewing ? " es-choices-inline" : ""}`}>
          <ChoiceRow
            label="Scenario"
            labelHidden={reviewing}
            options={scenarios}
            value={scenario.id}
            onChange={setScenarioId}
          />
          <div className="es-voice-row">
            <button
              ref={voiceButton}
              type="button"
              tabIndex={0}
              className="es-button es-ghost es-voice-button"
              onClick={() => setPicking(true)}
            >
              <span className={reviewing && voiceChoice ? "es-visually-hidden" : "es-label"}>Voice</span>
              {voiceChoice && (
                <span className="es-voice-button-value">
                  {voiceChoice.name}
                  <span className={reviewing ? "es-visually-hidden" : undefined}>
                    {" "}
                    · {accentLabel(voiceChoice.language)}
                  </span>
                </span>
              )}
            </button>
          </div>
        </div>
      )}

      <footer className="es-actions">
        {voicePhase && (
          <button
            ref={historyButton}
            type="button"
            tabIndex={0}
            className="es-button es-ghost"
            onClick={() => setBrowsing(true)}
          >
            History
          </button>
        )}
        {step === "mic-ask" ? (
          <button
            ref={micButton}
            type="button"
            className="es-button es-primary es-talk"
            disabled={asking}
            onClick={askMicrophone}
          >
            {asking ? "Waiting for macOS…" : "Allow microphone"}
          </button>
        ) : step === "mic-denied" || phase.kind === "mic-blocked" ? (
          <button
            ref={micButton}
            type="button"
            className="es-button es-primary es-talk"
            onClick={step === "mic-denied" ? askMicrophone : start}
          >
            Try again
          </button>
        ) : step === "key" ? (
          <button
            type="submit"
            form={KEY_FORM_ID}
            className="es-button es-primary es-talk"
            disabled={!keyTyped || savingKey}
          >
            Save key
          </button>
        ) : phase.kind === "failed" ? (
          <button ref={restartButton} type="button" className="es-button es-primary es-talk" onClick={restart}>
            Restart the tutor
          </button>
        ) : (
          <TalkButton
            ref={talkButton}
            action={isLive ? "stop" : phase.kind === "connecting" ? "cancel" : "start"}
            disabled={step !== null || !["ready", "disconnected", "connecting", "live"].includes(phase.kind)}
            onPress={isLive ? stop : phase.kind === "connecting" ? cancel : start}
          />
        )}
      </footer>

      {showPicker && (
        <VoicePicker
          info={info}
          onBack={closePicker}
          onSaved={(choice) => {
            setVoiceChoice(choice);
            closePicker();
          }}
        />
      )}

      {showHistory && (
        <PastTalks
          info={info}
          onBack={() => {
            returnToHistoryButton.current = true;
            setBrowsing(false);
          }}
          onDeleted={() => {
            // The finished talk on the main view may be the one just deleted (spec 0012, AC-6).
            setTalk(null);
            setTurns([]);
            setView("review");
          }}
        />
      )}

      {/* Always mounted, so each change of the review is announced once (spec 0011, AC-11). */}
      <p className="es-announce" role="status">
        {finishedTalk ? reviewAnnouncement(review) : ""}
      </p>

      {client && (
        <PipecatClientProvider client={client}>
          <PipecatClientAudio />
        </PipecatClientProvider>
      )}
    </div>
  );
}
