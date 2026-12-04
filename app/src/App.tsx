// The walking skeleton window (spec 0001): start the bot, wait for ready,
// then talk over local WebRTC. Feature 5 grows this into the tutor screen.

import { LogLevel, logger, PipecatClient, RTVIEvent } from "@pipecat-ai/client-js";
import { PipecatClientAudio, PipecatClientProvider } from "@pipecat-ai/client-react";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { listen } from "@tauri-apps/api/event";
import { useCallback, useEffect, useRef, useState } from "react";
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
import { LocalMicManager } from "./localMedia";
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

type Speaker = "idle" | "you" | "tutor";

// One line per item /health reports missing (spec 0001, value sourcing: health).
const MISSING_TEXT: Record<string, string> = {
  ollama: "Ollama is not installed.",
  ollama_server: "The tutor's Ollama server did not start.",
  stt_model: "The speech recognition model is not downloaded.",
  model: "The chat model is not installed.",
  tts_model: "The tutor's voice model is not downloaded.",
  tts_speech: "This Ollama cannot speak with the tutor's voice.",
};

export default function App() {
  const [info, setInfo] = useState<BotInfo | null>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "starting" });
  const [speaker, setSpeaker] = useState<Speaker>("idle");
  const [echoNote, setEchoNote] = useState<string | null>(null);
  const [client, setClient] = useState<PipecatClient | null>(null);
  const startedAt = useRef(Date.now());

  // Find the bot, then poll /health until it is ready (or fails).
  const boot = useCallback(async (fresh: BotInfo) => {
    setInfo(fresh);
    startedAt.current = Date.now();
    setPhase(fresh.error ? { kind: "failed", reason: fresh.error } : { kind: "starting" });
  }, []);

  useEffect(() => {
    getBotInfo().then(boot);
    const unlisten = listen<number>("bot-exited", (e) =>
      setPhase({ kind: "failed", reason: `The bot stopped (exit code ${e.payload}).` }),
    );
    return () => {
      unlisten.then((f) => f());
    };
  }, [boot]);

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

  const start = async () => {
    if (!info) return;
    const mic = await probeMicrophone();
    if (mic === "denied") {
      setPhase({ kind: "mic-blocked" });
      return;
    }
    console.info("Microphone settings", JSON.stringify(mic));
    setPhase({ kind: "connecting" });
    logger.setLevel(LogLevel.DEBUG);
    console.info("Connecting to", botUrl(info, "/api/offer"));
    setEchoNote(null);
    const pc = new PipecatClient({
      transport: new SmallWebRTCTransport({
        iceServers: [],
        // Offline: the default media manager loads Daily's script from the web.
        mediaManager: new LocalMicManager() as never,
      }),
      enableMic: true,
      enableCam: false,
    });
    pc.on(RTVIEvent.BotStartedSpeaking, () => setSpeaker("tutor"));
    pc.on(RTVIEvent.BotStoppedSpeaking, () => setSpeaker("idle"));
    pc.on(RTVIEvent.UserStartedSpeaking, () => setSpeaker("you"));
    pc.on(RTVIEvent.UserStoppedSpeaking, () => setSpeaker("idle"));
    pc.on(RTVIEvent.Disconnected, () => {
      setSpeaker("idle");
      setPhase((p) => (p.kind === "live" || p.kind === "connecting" ? { kind: "disconnected" } : p));
    });
    pc.on(RTVIEvent.ServerMessage, (data: { type?: string; vad_starts?: number }) => {
      if (data.type === "echo_suspected") setEchoNote("The tutor may be hearing itself. Try headphones.");
      if (data.type === "echo_test_result")
        setEchoNote(
          data.vad_starts === 0
            ? "Echo test passed: the tutor did not hear itself."
            : `Echo test failed: ${data.vad_starts} false voice starts. Use headphones.`,
        );
    });
    setClient(pc);
    try {
      await pc.connect({
        webrtcRequestParams: { endpoint: botUrl(info, "/api/offer"), headers: authHeaders(info) },
      });
      setPhase({ kind: "live" });
    } catch (e) {
      console.error("Connect failed", e);
      setPhase({ kind: "failed", reason: `Could not connect to the bot: ${String(e)}` });
    }
  };

  const stop = async () => {
    await client?.disconnect();
    setClient(null);
    setSpeaker("idle");
    setPhase({ kind: "ready" });
  };

  const restart = async () => {
    await client?.disconnect().catch(() => {});
    setClient(null);
    boot(await restartBot());
  };

  const echoTest = () => {
    setEchoNote("Echo test running: stay quiet for about 30 seconds…");
    client?.sendClientMessage("echo_test");
  };

  return (
    <main className="shell">
      <h1>English Skills</h1>
      <Status phase={phase} speaker={speaker} logPath={info?.log_path} />
      <div className="actions">
        {(phase.kind === "ready" || phase.kind === "disconnected") && (
          <button type="button" className="primary" onClick={start}>
            Start talking
          </button>
        )}
        {phase.kind === "live" && (
          <>
            <button type="button" className="primary" onClick={stop}>
              Stop
            </button>
            <button type="button" onClick={echoTest}>
              Echo test
            </button>
          </>
        )}
        {phase.kind === "mic-blocked" && (
          <>
            <button type="button" className="primary" onClick={openMicSettings}>
              Open microphone settings
            </button>
            <button type="button" onClick={start}>
              Try again
            </button>
          </>
        )}
        {phase.kind === "failed" && (
          <button type="button" className="primary" onClick={restart}>
            Restart
          </button>
        )}
      </div>
      {echoNote && <p className="note">{echoNote}</p>}
      {client && (
        <PipecatClientProvider client={client}>
          <PipecatClientAudio />
        </PipecatClientProvider>
      )}
    </main>
  );
}

function Status({ phase, speaker, logPath }: { phase: Phase; speaker: Speaker; logPath?: string }) {
  switch (phase.kind) {
    case "starting":
      return <p className="status">Starting the tutor…</p>;
    case "missing": {
      // These do not recover by themselves: they need the app opened again.
      const terminal = phase.health.missing.some((m) => m === "ollama_server" || m === "tts_speech");
      return (
        <div className="status warn">
          {phase.health.missing.map((m) => (
            <p key={m}>{MISSING_TEXT[m] ?? `Missing: ${m}.`}</p>
          ))}
          {terminal ? (
            <p>Fix: {phase.health.fix}. Then quit and open the app again.</p>
          ) : (
            <p>
              Run <code>{phase.health.fix}</code> in a terminal. This screen recovers by itself.
            </p>
          )}
        </div>
      );
    }
    case "failed":
      return (
        <div className="status error">
          <p>The bot failed. {phase.reason}</p>
          {logPath && (
            <p>
              Log: <code>{logPath}</code>
            </p>
          )}
        </div>
      );
    case "ready":
      return <p className="status">Ready. Press Start and say hello.</p>;
    case "mic-blocked":
      return <p className="status warn">Microphone blocked. Allow English Skills in Privacy &amp; Security.</p>;
    case "connecting":
      return <p className="status">Connecting…</p>;
    case "disconnected":
      return <p className="status warn">Disconnected. Press Start to talk again.</p>;
    case "live":
      return (
        <p className={`status speaker-${speaker}`}>
          {speaker === "tutor" ? "Tutor is speaking" : speaker === "you" ? "Listening to you" : "Your turn"}
        </p>
      );
  }
}
