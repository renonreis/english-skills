// A boxed message in a tone (spec 0003, Notice; AC-8, AC-9). The big form carries a mono command row; the compact
// form carries an icon, or a clock and a bar.

import { type ReactNode, useEffect, useRef, useState } from "react";
import type { Tone } from "./StatusPill";

interface Props {
  tone: Exclude<Tone, "neutral">;
  title: string;
  body?: string;
  /** Mono text in a row with a Copy button (a command or a log path). */
  command?: string;
  /** Replaces the row's Copy with another action, e.g. Open for the microphone settings. */
  action?: { label: string; onPress: () => void };
  icon?: ReactNode;
  /** 0 to 1: shows a bar (echo test running). */
  progress?: number;
  /** Text shown at the right of the title (echo test clock). */
  clock?: string;
}

const COPY_FEEDBACK_MS = 2000;

type CopyState = "idle" | "copied" | "failed";

/** The Copy button: "Copied" or "Copy failed" for 2 s after each click, then back to "Copy". */
function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  const copy = async () => {
    let next: CopyState;
    try {
      await navigator.clipboard.writeText(text);
      next = "copied";
    } catch (e) {
      console.warn("Copy failed", e);
      next = "failed";
    }
    setState(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), COPY_FEEDBACK_MS);
  };

  const label = state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : "Copy";
  return (
    <button type="button" className={`es-button es-inline es-copy-${state}`} onClick={copy}>
      {label}
    </button>
  );
}

/** A boxed message: title, optional command row, optional help line, or a compact icon, clock, and bar form. */
export function Notice({ tone, title, body, command, action, icon, progress, clock }: Props) {
  const big = command !== undefined;
  return (
    <div className={`es-notice es-tone-${tone} ${big ? "es-notice-big" : "es-notice-compact"}`}>
      {icon && <span className="es-notice-icon">{icon}</span>}
      <div className="es-notice-content">
        <div className="es-notice-head">
          <p className="es-notice-title">{title}</p>
          {clock !== undefined && <span className="es-notice-clock">{clock}</span>}
        </div>
        {command !== undefined && (
          <div className="es-command">
            <code className="es-command-text">{command}</code>
            {action ? (
              <button type="button" className="es-button es-inline" onClick={action.onPress}>
                {action.label}
              </button>
            ) : (
              <CopyButton text={command} />
            )}
          </div>
        )}
        {progress !== undefined && (
          <div className="es-progress" aria-hidden>
            <div className="es-progress-fill" style={{ width: `${Math.round(progress * 100)}%` }} />
          </div>
        )}
        {body && <p className="es-notice-body">{body}</p>}
      </div>
    </div>
  );
}
