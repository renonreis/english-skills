// Where you paste the Gemini API key (spec 0008). The key stays in the field until you save it: it is never held in
// React state, shown back, or logged.

import { type FormEvent, useEffect, useRef } from "react";

interface Props {
  /** The form's id, so the Save button in the actions row can submit it. */
  id: string;
  /** Google rejected the stored key: the field is marked. */
  rejected: boolean;
  onTyped: (hasText: boolean) => void;
  /** Gets the field's text once; the field is already empty again. */
  onSave: (key: string) => void;
  onGetKey: () => void;
}

/** A masked field that takes the focus, and a button that opens the page where you get a key. */
export function KeyForm({ id, rejected, onTyped, onSave, onGetKey }: Props) {
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => {
    field.current?.focus();
    onTyped(false);
  }, [onTyped]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const input = field.current;
    if (!input) return;
    const key = input.value;
    input.value = "";
    onTyped(false);
    if (key.trim()) onSave(key);
  };

  return (
    <form id={id} className="es-key-form" onSubmit={submit}>
      <input
        ref={field}
        type="password"
        className={`es-field${rejected ? " es-field-rejected" : ""}`}
        aria-label="Gemini API key"
        aria-invalid={rejected}
        placeholder="Paste your key here"
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        onInput={(event) => onTyped(event.currentTarget.value !== "")}
      />
      <div className="es-hint-row">
        <p className="es-hint">No key yet? Google AI Studio gives one free.</p>
        <button type="button" className="es-button es-inline" onClick={onGetKey}>
          Get a key
        </button>
      </div>
    </form>
  );
}
