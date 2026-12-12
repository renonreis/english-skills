// The tutor window (spec 0001 lifecycle, spec 0003 look): start the bot, wait for ready, then talk over local
// WebRTC. Every state uses the same frame: header, a scrolling stage, and pinned actions; a talk adds the transcript,
// and after it a Review tab beside the transcript (spec 0011).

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
  getBotInfo,
  type Health,
  openMicSettings,
  POLL_MS,
  probeMicrophone,
  READY_TIMEOUT_MS,
  restartBot,
} from "./botLink";
import {
  applyTurn,
  endPending,
  formatSessionClock,
  nextVoice,
  parseTurn,
  type Turn,
  type Voice,
  type VoiceEvent,
  waveModeFor,
} from "./live";
import { LocalMicManager } from "./localMedia";
import { HeadphonesIcon, WarningIcon } from "./ui/icons";
import { Notice } from "./ui/Notice";
import { ReviewPanel, reviewAnnouncement, type View, ViewTabs } from "./ui/Review";
import { StatusPill, type Tone } from "./ui/StatusPill";
import { TalkButton } from "./ui/TalkButton";
import { Transcript } from "./ui/Transcript";
import { VoiceWave } from "./ui/VoiceWave";
import { useReview } from "./useReview";
import "./App.css";

type Phase =
  | { kind: "starting" }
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
  gemini_key_invalid: "The talk ended: Google rejected your API key. Run scripts/setup --key.",
  internet: "The talk ended: the connection to Gemini was lost. Check your internet, then press Start.",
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

function blockFor(phase: Phase, voice: Voice): Block {
  switch (phase.kind) {
    case "starting":
      return { label: "Setup", title: "Getting ready", line: "Checking your Gemini key and connection." };
    case "connecting":
      return { label: "Free talk", title: "Connecting", line: "Opening the line to the tutor." };
    case "ready":
      return {
        label: "Free talk",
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
      return {
        label: "Microphone",
        title: "I can’t hear you",
        line: "macOS is blocking the microphone for English Skills.",
      };
    case "failed":
      return { label: "Error", title: "The tutor stopped", line: `${phase.reason} Restart usually fixes it.` };
    case "disconnected":
      return {
        label: "Free talk",
        title: "Connection dropped",
        line: "The tutor is still running. Press Start to talk again.",
      };
    case "live":
      return VOICE_BLOCK[voice];
  }
}

function pillFor(phase: Phase, clock: string): { tone: Tone; label: string } {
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
  // The last `engine_error` code of this talk; Disconnected shows its line until the next Start (AC-9).
  const [engineError, setEngineError] = useState<string | null>(null);
  const [liveSince, setLiveSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [client, setClient] = useState<PipecatClient | null>(null);
  const startedAt = useRef(Date.now());
  // Bumped on every Start, Stop, Disconnected, and failure: events from an older talk change nothing (AC-11).
  const session = useRef(0);
  const mic = useRef<LocalMicManager | null>(null);
  const level = useRef<() => number>(silent);
  const talkButton = useRef<HTMLButtonElement>(null);
  const restartButton = useRef<HTMLButtonElement>(null);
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

  const polling = phase.kind === "starting" || phase.kind === "missing";
  useEffect(() => {
    if (!info || !polling) return;
    const timer = setInterval(async () => {
      const health = await checkHealth(info);
      if (health.status === "ready") setPhase({ kind: "ready" });
      else if (health.status === "missing") setPhase({ kind: "missing", health });
      else if (health.status === "failed") setPhase({ kind: "failed", reason: health.fix ?? "The bot failed." });
      else if (Date.now() - startedAt.current > READY_TIMEOUT_MS)
        setPhase({ kind: "failed", reason: "The bot did not get ready within 90 seconds." });
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [info, polling]);

  // Tutor stopped's Restart button takes focus when it appears (AC-4).
  useEffect(() => {
    if (phase.kind === "failed") restartButton.current?.focus();
  }, [phase.kind]);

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
      setPhase({ kind: "mic-blocked" });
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
        webrtcRequestParams: { endpoint: botUrl(info, "/api/offer"), headers: authHeaders(info) },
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

  const restart = async () => {
    resetLive();
    setTurns([]);
    setTalk(null);
    await client?.disconnect().catch(() => {});
    setClient(null);
    mic.current = null;
    boot(await restartBot());
  };

  // Space starts or stops from anywhere, once per press; Esc stops a live talk (AC-4).
  const keyActions = useRef({ start, stop, phase: phase.kind });
  keyActions.current = { start, stop, phase: phase.kind };
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      const { start: begin, stop: end, phase: kind } = keyActions.current;
      if (e.key === "Escape") {
        if (kind === "live") {
          e.preventDefault();
          end();
        }
        return;
      }
      if (e.key !== " ") return;
      const focused = document.activeElement;
      // Another button has focus: Space presses it the native way.
      if (focused instanceof HTMLButtonElement && focused !== talkButton.current) return;
      if (kind === "ready" || kind === "disconnected") begin();
      else if (kind === "live") end();
      else return;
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
  const block = blockFor(phase, voice);
  const pill = pillFor(phase, liveSince === null ? "00:00" : formatSessionClock(now - liveSince));
  const waveDim = phase.kind === "starting" || phase.kind === "connecting" || phase.kind === "disconnected";
  // Compact while a talk is on screen: connecting, live, and after it while there is something to read back
  // (spec 0007, AC-6, AC-7; spec 0011).
  const afterTalk = phase.kind === "ready" || phase.kind === "disconnected";
  const finishedTalk = afterTalk ? talk : null;
  const compact = phase.kind === "connecting" || isLive || (afterTalk && (turns.length > 0 || talk !== null));
  const { review, retry } = useReview(info, finishedTalk);
  // No wave once a talk has a review: it would be a flat line taking the review's room (spec 0011, AC-11).
  const showWave = !finishedTalk && ["starting", "connecting", "ready", "disconnected", "live"].includes(phase.kind);

  let stageNotice: ReactNode = null;
  if (phase.kind === "missing") {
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
  } else if (phase.kind === "mic-blocked") {
    stageNotice = (
      <Notice
        tone="warning"
        title="Allow it in System Settings"
        command="Privacy & Security › Microphone"
        action={{ label: "Open", onPress: openMicSettings }}
        body="Turn on English Skills, then press Try again."
      />
    );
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
    <div className="es-window">
      <header className="es-header">
        <div className="es-brand">
          <span className="es-app-name">English Skills</span>
          <span className="es-tag">free talk</span>
        </div>
        <StatusPill tone={pill.tone} label={pill.label} />
      </header>

      <main className="es-scroll">
        <section className={`es-stage${compact ? " es-stage-compact" : ""}`}>
          {showWave && <VoiceWave mode={isLive ? waveModeFor(voice) : "idle"} dim={waveDim} levelRef={level} />}
          <div className="es-state">
            <p className={`es-label${block.tutor ? " es-label-tutor" : ""}`}>{block.label}</p>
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
        {phase.kind === "missing" && (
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

      <footer className="es-actions">
        {phase.kind === "mic-blocked" ? (
          <button type="button" className="es-button es-primary es-talk" onClick={start}>
            Try again
          </button>
        ) : phase.kind === "failed" ? (
          <button ref={restartButton} type="button" className="es-button es-primary es-talk" onClick={restart}>
            Restart the tutor
          </button>
        ) : (
          <TalkButton
            ref={talkButton}
            action={isLive ? "stop" : "start"}
            disabled={!(isLive || phase.kind === "ready" || phase.kind === "disconnected")}
            label={phase.kind === "connecting" ? "Connecting…" : undefined}
            onPress={isLive ? stop : start}
          />
        )}
      </footer>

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
