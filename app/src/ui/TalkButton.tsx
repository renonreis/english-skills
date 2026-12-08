// The one primary control: start or stop the talk (spec 0003, TalkButton; AC-4, AC-10).

import { type Ref, useEffect, useRef } from "react";

interface Props {
  action: "start" | "stop";
  disabled: boolean;
  /** Overrides the visible label, e.g. "Connecting…" while connecting. */
  label?: string;
  onPress: () => void;
  ref?: Ref<HTMLButtonElement>;
}

/** Full width primary button with a key hint chip; takes focus when it appears or becomes enabled. */
export function TalkButton({ action, disabled, label, onPress, ref }: Props) {
  const own = useRef<HTMLButtonElement | null>(null);
  const text = label ?? (action === "start" ? "Start talking" : "Stop");
  const name = label ? label.replace(/…$/, "") : text;

  // Focus on appear or enable, keyed on disabled and action, never on a plain re-render.
  // biome-ignore lint/correctness/useExhaustiveDependencies: action is a deliberate trigger (Start becomes Stop).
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
      aria-label={name}
      onClick={onPress}
    >
      {action === "stop" && !disabled && <span className="es-stop-mark" aria-hidden />}
      <span>{text}</span>
      {!disabled && (
        <kbd className="es-key" aria-hidden>
          {action === "start" ? "Space" : "Esc"}
        </kbd>
      )}
    </button>
  );
}
