// The one primary control: start or stop the talk, or cancel one that is still connecting (spec 0003, TalkButton;
// AC-4, AC-10).

import { type Ref, useEffect, useRef } from "react";

const ACTIONS = {
  start: { text: "Start talking", key: "Space" },
  stop: { text: "Stop", key: "Esc" },
  cancel: { text: "Cancel", key: "Esc" },
};

interface Props {
  action: keyof typeof ACTIONS;
  disabled: boolean;
  onPress: () => void;
  ref?: Ref<HTMLButtonElement>;
}

/** Full width primary button with a key hint chip; takes focus when it appears or becomes enabled. */
export function TalkButton({ action, disabled, onPress, ref }: Props) {
  const own = useRef<HTMLButtonElement | null>(null);
  const { text, key } = ACTIONS[action];

  // Focus on appear or enable, keyed on disabled and action, never on a plain re-render.
  // biome-ignore lint/correctness/useExhaustiveDependencies: action is a deliberate trigger (Start becomes Cancel).
  useEffect(() => {
    if (!disabled) own.current?.focus();
  }, [disabled, action]);

  const setRef = (el: HTMLButtonElement | null) => {
    own.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) ref.current = el;
  };

  return (
    <button
      ref={setRef}
      type="button"
      className="es-button es-primary es-talk"
      disabled={disabled}
      aria-label={text}
      // The second click of a double click, or a held Enter, must not press what the button just turned into.
      onClick={(e) => {
        if (e.detail <= 1) onPress();
      }}
      onKeyDown={(e) => {
        if (e.repeat) e.preventDefault();
      }}
    >
      {action === "stop" && !disabled && <span className="es-stop-mark" aria-hidden />}
      <span>{text}</span>
      {!disabled && (
        <kbd className="es-key" aria-hidden>
          {key}
        </kbd>
      )}
    </button>
  );
}
