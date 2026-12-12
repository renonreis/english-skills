// One choice made before Start: a label and a native dropdown, whose keyboard and VoiceOver behavior come from macOS
// (spec 0010, AC-10).

import { useId } from "react";
import { ChevronIcon } from "./icons";

interface Props {
  label: string;
  options: { id: string; name: string }[];
  /** The id of the picked option. */
  value: string;
  onChange: (id: string) => void;
}

/** A mono label on the left and the dropdown filling the rest of the row. */
export function ChoiceRow({ label, options, value, onChange }: Props) {
  const id = useId();
  return (
    <div className="es-choice">
      <label className="es-label es-choice-label" htmlFor={id}>
        {label}
      </label>
      <span className="es-choice-field">
        <select id={id} className="es-choice-select" value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map((option) => (
            <option key={option.id} value={option.id}>
              {option.name}
            </option>
          ))}
        </select>
        <span className="es-choice-chevron">
          <ChevronIcon />
        </span>
      </span>
    </div>
  );
}
