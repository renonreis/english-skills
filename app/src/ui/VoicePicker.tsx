// The voice screen (spec 0009): Google's preset voices by accent and gender, and the pick the next talk uses. It
// covers the talk view below the header; the list is the only part that scrolls. Picking is select then confirm, so
// arrowing through the list saves nothing.

import { type FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type BotInfo, fetchVoice, fetchVoices, saveVoice } from "../botLink";
import {
  ACCENTS,
  accentLabel,
  filterVoices,
  GENDERS,
  type Gender,
  noListLine,
  type PresetVoice,
  sameVoice,
  type VoiceChoice,
  voiceDetails,
  voiceSummary,
} from "../voices";
import "./VoicePicker.css";

interface Props {
  info: BotInfo;
  onSaved: (choice: VoiceChoice) => void;
  onBack: () => void;
}

type Load = { kind: "loading" } | { kind: "ready"; voices: PresetVoice[] } | { kind: "failed"; missing: string | null };

const FORM_ID = "es-voice-form";

/** A row of buttons where one is pressed. */
function Segments<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="es-segments" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          // WebKit skips buttons on Tab unless they name a tab index or macOS Keyboard navigation is on.
          tabIndex={0}
          className="es-segment"
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </fieldset>
  );
}

const ACCENT_OPTIONS = ACCENTS.map((accent) => ({ value: accent.language as string, label: accent.label }));

/** The voice screen, from the line under the header to the bottom buttons. */
export function VoicePicker({ info, onSaved, onBack }: Props) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [current, setCurrent] = useState<VoiceChoice | null>(null);
  const [accent, setAccent] = useState<string>(ACCENTS[0].language);
  const [gender, setGender] = useState<Gender>("all");
  const [marked, setMarked] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);
  // Bumped by Try again.
  const [round, setRound] = useState(0);
  const saving = useRef(false);
  const list = useRef<HTMLFormElement>(null);
  // Where the row you just picked sat in the list, so it can stay there as the rows around it change height.
  const anchor = useRef<number | null>(null);
  const backButton = useRef<HTMLButtonElement>(null);
  const retryButton = useRef<HTMLButtonElement>(null);

  // biome-ignore lint/correctness/useExhaustiveDependencies: round asks again after Try again.
  useEffect(() => {
    let stale = false;
    setLoad({ kind: "loading" });
    Promise.all([fetchVoice(info), fetchVoices(info)]).then(([choice, { voices, missing }]) => {
      if (stale) return;
      if (voices.length === 0) {
        setLoad({ kind: "failed", missing });
        return;
      }
      // Open on the current voice's accent with it marked; a voice the list no longer holds marks nothing.
      const listed = choice && voices.find((voice) => sameVoice(voice.id, choice.voice));
      setCurrent(choice);
      setMarked(listed?.id ?? null);
      if (choice && ACCENTS.some((a) => a.language === choice.language)) setAccent(choice.language);
      setLoad({ kind: "ready", voices });
    });
    return () => {
      stale = true;
    };
  }, [info, round]);

  const shown = load.kind === "ready" ? filterVoices(load.voices, accent, gender) : [];
  const pick = shown.find((voice) => voice.id === marked);
  const canUse = pick !== undefined && !(current && sameVoice(pick.id, current.voice));

  // Bring the marked row into view when the list or a filter changes (arrow keys already follow the focus).
  // biome-ignore lint/correctness/useExhaustiveDependencies: the list and the filters are the triggers.
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    const row = el.querySelector<HTMLInputElement>("input:checked")?.parentElement;
    el.scrollTop = row ? row.offsetTop - (el.clientHeight - row.offsetHeight) / 2 : 0;
  }, [load, accent, gender]);

  // The marked row opens and the one before it closes: keep the new one where it was, then show all of it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: marked is the trigger.
  useLayoutEffect(() => {
    const el = list.current;
    const row = el?.querySelector<HTMLInputElement>("input:checked")?.parentElement;
    if (!el || !row || anchor.current === null) return;
    el.scrollTop = row.offsetTop - anchor.current;
    anchor.current = null;
    const below = row.offsetTop + row.offsetHeight - el.scrollTop - el.clientHeight;
    if (below > 0) el.scrollTop += Math.min(below, row.offsetTop - el.scrollTop);
  }, [marked]);

  // The keyboard starts where you are: the marked voice, or the button the state offers.
  useEffect(() => {
    if (load.kind === "loading") backButton.current?.focus();
    else if (load.kind === "failed") retryButton.current?.focus();
    else {
      const radio =
        list.current?.querySelector<HTMLInputElement>("input:checked") ?? list.current?.querySelector("input");
      (radio ?? backButton.current)?.focus({ preventScroll: true });
    }
  }, [load.kind]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!pick || !canUse || saving.current) return;
    saving.current = true;
    setSaveFailed(false);
    const saved = await saveVoice(info, pick.id);
    saving.current = false;
    if (saved) onSaved(saved);
    else setSaveFailed(true);
  };

  return (
    <div className="es-picker">
      <section className="es-picker-body" aria-label="Sam’s voice">
        <div className="es-state">
          <p className="es-label">Voice</p>
          <h1 className="es-state-title">Sam’s voice</h1>
          <p className="es-state-line">Sam uses it from your next talk.</p>
        </div>

        {load.kind === "loading" && (
          <div className="es-picker-message" role="status">
            <div className="es-review-dots" aria-hidden>
              <span className="es-dot" />
              <span className="es-dot" />
              <span className="es-dot" />
            </div>
            <p className="es-hint">Loading voices…</p>
          </div>
        )}
        {load.kind === "failed" && (
          <p className="es-picker-message es-picker-line" role="alert">
            {noListLine(load.missing)}
          </p>
        )}
        {load.kind === "ready" && (
          <>
            <Segments label="Accent" options={ACCENT_OPTIONS} value={accent} onChange={setAccent} />
            <Segments label="Gender" options={GENDERS} value={gender} onChange={setGender} />
            <form ref={list} id={FORM_ID} className="es-voices" onSubmit={submit}>
              <fieldset className="es-voice-group" aria-label={`${accentLabel(accent)} voices`}>
                {shown.map((voice) => (
                  <label key={voice.id} className="es-voice">
                    <input
                      type="radio"
                      name="es-voice"
                      className="es-visually-hidden"
                      value={voice.id}
                      checked={marked === voice.id}
                      onChange={(e) => {
                        const row = e.currentTarget.parentElement;
                        if (row && list.current) anchor.current = row.offsetTop - list.current.scrollTop;
                        setMarked(voice.id);
                      }}
                    />
                    <span className="es-voice-head">
                      <span className="es-voice-name">{voice.name}</span>
                      <span className="es-voice-details">
                        {marked === voice.id ? voiceDetails(voice) : voiceSummary(voice)}
                      </span>
                    </span>
                    <span className="es-voice-text">{voice.description}</span>
                  </label>
                ))}
              </fieldset>
              {shown.length === 0 && <p className="es-hint">No voices with this accent and gender.</p>}
            </form>
          </>
        )}
        {saveFailed && (
          <p className="es-picker-error" role="alert">
            Could not save your choice. Try again.
          </p>
        )}
      </section>

      <footer className="es-actions">
        <button ref={backButton} type="button" tabIndex={0} className="es-button es-ghost" onClick={onBack}>
          Back
        </button>
        {load.kind === "failed" ? (
          <button
            ref={retryButton}
            type="button"
            tabIndex={0}
            className="es-button es-primary es-talk"
            onClick={() => setRound((n) => n + 1)}
          >
            Try again
          </button>
        ) : (
          <button type="submit" form={FORM_ID} tabIndex={0} className="es-button es-primary es-talk" disabled={!canUse}>
            Use this voice
          </button>
        )}
      </footer>
    </div>
  );
}
