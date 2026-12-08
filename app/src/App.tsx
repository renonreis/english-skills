// The tutor window (spec 0001 lifecycle, spec 0003 look): start the bot, wait for ready, then talk over local
// WebRTC. Every state uses the same frame: header, a scrolling stage, the caption area, and pinned actions.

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
  type Caption,
  captionMuted,
  captionOnSpoken,
  captionOnUserSpeech,
  EMPTY_CAPTION,
  echoProgress,
  formatEchoClock,
  formatSessionClock,
  nextVoice,
  type Voice,
  type VoiceEvent,
  waveModeFor,
} from "./live";
import { LocalMicManager } from "./localMedia";
import { CheckIcon, HeadphonesIcon, WarningIcon } from "./ui/icons";
import { Notice } from "./ui/Notice";
import { StatusPill, type Tone } from "./ui/StatusPill";
import { TalkButton } from "./ui/TalkButton";
import { TranscriptBubble } from "./ui/TranscriptBubble";
import { VoiceWave } from "./ui/VoiceWave";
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

/** An echo notice; it stays until the next Start, Stop, Disconnected, or echo message (AC-9). */
type Echo =
  | { kind: "running"; since: number }
  | { kind: "passed" }
  | { kind: "failed"; starts: number }
  | { kind: "suspected" };

// One line per item /health reports missing (spec 0001, value sourcing: health).
const MISSING_TEXT: Record<string, string> = {
  ollama: "Ollama is not installed.",
  ollama_server: "The tutor's Ollama server did not start.",
  stt_model: "The speech recognition model is not downloaded.",
  model: "The chat model is not installed.",
  tts_model: "The tutor's voice model is not downloaded.",
  tts_speech: "This Ollama cannot speak with the tutor's voice.",
};

const missingLine = (code: string) => MISSING_TEXT[code] ?? `Missing: ${code}.`;

// These do not recover by themselves: they need the app opened again.
const needsReopen = (health: Health) => health.missing.some((m) => m === "ollama_server" || m === "tts_speech");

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
  held: { label: "You", title: "Still listening", line: "Take your time and finish your thought." },
  thinking: { label: "Tutor", title: "Thinking", line: "Working on a reply.", tutor: true },
  speaking: { label: "Tutor", title: "Speaking", line: "Talk over it any time to cut in.", tutor: true },
};

const ECHO_BLOCK: Block = {
  label: "Echo test",
  title: "Stay quiet",
  line: "A clip plays. The tutor listens for itself.",
};

function blockFor(phase: Phase, voice: Voice, echo: Echo | null): Block {
  switch (phase.kind) {
    case "starting":
      return { label: "Setup", title: "Getting ready", line: "Loading the models. The first start can take a minute." };
    case "connecting":
      return { label: "Free talk", title: "Connecting", line: "Opening the line to the tutor on this Mac." };
    case "ready":
      return {
        label: "Free talk",
        title: "Ready when you are",
        line: "Press Start and say hello. Everything runs on this Mac.",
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
      return echo?.kind === "running" ? ECHO_BLOCK : VOICE_BLOCK[voice];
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

function echoNotice(echo: Echo, now: number): ReactNode {
  switch (echo.kind) {
    case "running":
      return (
        <Notice
          tone="informative"
          title="Echo test · stay quiet"
          clock={formatEchoClock(now - echo.since)}
          progress={echoProgress(now - echo.since)}
        />
      );
    case "passed":
      return (
        <Notice
          tone="positive"
          icon={<CheckIcon />}
          title="Echo test passed"
          body="The tutor did not hear itself. Speakers are fine."
        />
      );
    case "failed":
      return (
        <Notice
          tone="warning"
          icon={<WarningIcon />}
          title={`Echo test failed · ${echo.starts} false start${echo.starts === 1 ? "" : "s"}`}
          body="The tutor heard itself. Use headphones."
        />
      );
    case "suspected":
      return (
        <Notice
          tone="informative"
          icon={<HeadphonesIcon />}
          title="The tutor may be hearing itself"
          body="Use headphones, or run the echo test."
        />
      );
  }
}

const silent = () => 0;

export default function App() {
  const [info, setInfo] = useState<BotInfo | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "starting" });
  const [voice, setVoice] = useState<Voice>("your-turn");
  const [caption, setCaption] = useState<Caption>(EMPTY_CAPTION);
  const [echo, setEcho] = useState<Echo | null>(null);
  const [liveSince, setLiveSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [client, setClient] = useState<PipecatClient | null>(null);
  const startedAt = useRef(Date.now());
  // Bumped on every Start, Stop, Disconnected, and failure: events from an older talk change nothing (AC-11).
  const session = useRef(0);
  const mic = useRef<LocalMicManager | null>(null);
  const level = useRef<() => number>(silent);
  const talkButton = useRef<HTMLButtonElement>(null);
  const echoButton = useRef<HTMLButtonElement>(null);
  // The Space keydown the window acted on; its keyup must not press the focused TalkButton a second time.
  const swallowSpaceUp = useRef(false);

  // The wave reads your microphone while you hold the floor, the tutor's level while it speaks, else nothing.
  useEffect(() => {
    level.current =
      voice === "listening" || voice === "held"
        ? () => mic.current?.micLevel() ?? 0
        : voice === "speaking"
          ? () => mic.current?.botLevel() ?? 0
          : silent;
  }, [voice]);

  /** Back to a quiet live view: wave at rest, no caption, no clock, no notice, levels at 0. */
  const resetLive = useCallback(() => {
    session.current++;
    setVoice("your-turn");
    setCaption(EMPTY_CAPTION);
    setEcho(null);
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

  // One tick a second drives the session clock and the echo test clock.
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
    pc.on(
      RTVIEvent.UserStartedSpeaking,
      live(() => {
        setVoice((v) => nextVoice(v, "user-started"));
        setCaption(captionOnUserSpeech);
      }),
    );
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
      RTVIEvent.BotOutput,
      live((data: { text?: string; spoken?: boolean }) => {
        if (data.spoken && data.text) setCaption((c) => captionOnSpoken(c, data.text as string));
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
      live((data: { type?: string; vad_starts?: number }) => {
        if (data.type === "turn_held") setVoice((v) => nextVoice(v, "turn-held"));
        else if (data.type === "turn_resumed") setVoice((v) => nextVoice(v, "turn-resumed"));
        else if (data.type === "echo_suspected") setEcho((e) => (e?.kind === "running" ? e : { kind: "suspected" }));
        else if (data.type === "echo_test_result") {
          const starts = data.vad_starts ?? 0;
          setEcho(starts === 0 ? { kind: "passed" } : { kind: "failed", starts });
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
    await client?.disconnect().catch(() => {});
    setClient(null);
    mic.current = null;
    boot(await restartBot());
  };

  const echoTest = () => {
    if (document.activeElement === echoButton.current) talkButton.current?.focus();
    setEcho({ kind: "running", since: Date.now() });
    setNow(Date.now());
    client?.sendClientMessage("echo_test");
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
  const block = blockFor(phase, voice, echo);
  const pill = pillFor(phase, liveSince === null ? "00:00" : formatSessionClock(now - liveSince));
  const showWave = ["starting", "connecting", "ready", "disconnected", "live"].includes(phase.kind);
  const waveDim = phase.kind === "starting" || phase.kind === "connecting" || phase.kind === "disconnected";

  let stageNotice: ReactNode = null;
  if (phase.kind === "missing") {
    const reopen = needsReopen(phase.health);
    const help = reopen ? "Then quit and open the app again." : "This screen recovers by itself once it finishes.";
    stageNotice = phase.health.fix ? (
      <Notice tone="warning" title="Run this in a terminal" command={phase.health.fix} body={help} />
    ) : (
      <Notice tone="warning" title={reopen ? "Quit and open the app again" : "This screen recovers by itself"} />
    );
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
          <span className="es-tag">{isLive ? "free talk" : "offline"}</span>
        </div>
        <StatusPill tone={pill.tone} label={pill.label} />
      </header>

      <main className="es-scroll">
        <section className="es-stage">
          {showWave && (
            <VoiceWave mode={isLive ? waveModeFor(voice) : "idle"} dim={waveDim || voice === "held"} levelRef={level} />
          )}
          <div className="es-state">
            <p className={`es-label${block.tutor ? " es-label-tutor" : ""}`}>{block.label}</p>
            <h1 className="es-state-title" aria-live="polite" aria-atomic="true">
              {block.title}
            </h1>
            <p className="es-state-line">{block.line}</p>
          </div>
          {stageNotice}
        </section>

        {isLive && (
          <section className="es-bottom" aria-label="Tutor caption">
            {caption.text && (
              <TranscriptBubble speaker="tutor" text={caption.text} muted={captionMuted(caption, voice)} />
            )}
            {echo && echoNotice(echo, now)}
          </section>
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
          <button type="button" className="es-button es-primary es-talk" onClick={restart}>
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
        {isLive && echo?.kind !== "running" && (
          <button ref={echoButton} type="button" className="es-button es-ghost" onClick={echoTest}>
            Echo test
          </button>
        )}
      </footer>

      {client && (
        <PipecatClientProvider client={client}>
          <PipecatClientAudio />
        </PipecatClientProvider>
      )}
    </div>
  );
}
