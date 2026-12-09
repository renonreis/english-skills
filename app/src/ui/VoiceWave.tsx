// The live voice wave (spec 0003, VoiceWave; AC-5, AC-6, AC-12): siriwave 2.4.0 in the ios9 style, colored from the
// --es-voice-*-rgb tokens. Levels are read each animation frame through a getter, never through React state.

import { useEffect, useRef, useState } from "react";
import SiriWave, { type IiOS9CurveDefinition } from "siriwave";
import { REDUCE_MOTION, stillAmplitude, type WaveMode, waveAmplitude, waveSpeed } from "../live";

interface Props {
  mode: WaveMode;
  dim?: boolean;
  /** Returns the level the wave follows, 0 to 1. */
  levelRef: { current: () => number };
}

/** Curve colors per mode, read once per instance from the tokens: [support line, back, middle, front]. */
type Palette = Record<WaveMode, [string, string, string, string]>;

const RESIZE_SETTLE_MS = 150;
/** Synchronous draws for the Reduce motion still frame, enough for ios9 curves to grow to full height. */
const STILL_FRAME_DRAWS = 80;

function readPalette(el: HTMLElement): Palette {
  const css = getComputedStyle(el);
  const triplet = (name: string) => css.getPropertyValue(`--es-voice-${name}-rgb`).trim();
  const idle = triplet("idle");
  const set = (group: string): [string, string, string, string] => [
    idle,
    triplet(`${group}-3`),
    triplet(`${group}-2`),
    triplet(`${group}-1`),
  ];
  return { idle: [idle, idle, idle, idle], listening: set("you"), thinking: set("thinking"), speaking: set("tutor") };
}

/** The parts of siriwave's runtime the still frame needs; they are private in its types. */
interface WaveInternals {
  amplitude: number;
  speed: number;
  interpolation: { amplitude: number | null; speed: number | null };
  clear(): void;
  draw(): void;
}

/** Draw one still frame at the mode's rest or still amplitude, without starting the animation loop (AC-6). */
function drawStill(wave: SiriWave, mode: WaveMode) {
  wave.stop();
  const w = wave as unknown as WaveInternals;
  w.interpolation = { amplitude: null, speed: null };
  w.amplitude = stillAmplitude(mode);
  w.speed = waveSpeed(mode);
  for (let i = 0; i < STILL_FRAME_DRAWS; i++) {
    w.clear();
    w.draw();
  }
}

/** Full width wave that shows who has the floor; one siriwave instance, recreated only when its size changes. */
export function VoiceWave({ mode, dim, levelRef }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const wave = useRef<SiriWave | null>(null);
  const curves = useRef<IiOS9CurveDefinition[]>([]);
  const palette = useRef<Palette | null>(null);
  const reduced = useRef(false);
  const [size, setSize] = useState({ width: 0, height: 0 });

  // Follow Reduce motion; a change takes effect at the next mode change.
  useEffect(() => {
    const query = matchMedia(REDUCE_MOTION);
    reduced.current = query.matches;
    const onChange = (e: MediaQueryListEvent) => {
      reduced.current = e.matches;
    };
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  // Track the container size, settled for 150 ms, so the canvas stays sharp at any width and when the wave goes compact.
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const measure = () => ({ width: Math.round(el.clientWidth), height: Math.round(el.clientHeight) });
    const settle = (next: { width: number; height: number }) =>
      setSize((prev) => (prev.width === next.width && prev.height === next.height ? prev : next));
    settle(measure());
    let timer: ReturnType<typeof setTimeout> | undefined;
    const observer = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(() => settle(measure()), RESIZE_SETTLE_MS);
    });
    observer.observe(el);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, []);

  // One instance per size. The cleanup leaves no canvas and no loop, so StrictMode's create, clean, create
  // ends with exactly one of each.
  useEffect(() => {
    const el = host.current;
    if (!el || size.width === 0) return;
    palette.current ??= readPalette(el);
    curves.current = palette.current.idle.map((color, i) => ({ color, supportLine: i === 0 }));
    const instance = new SiriWave({
      container: el,
      style: "ios9",
      autostart: false,
      width: size.width,
      height: size.height,
      curveDefinition: curves.current,
    });
    wave.current = instance;
    return () => {
      instance.stop();
      instance.dispose();
      wave.current = null;
      el.replaceChildren();
    };
  }, [size]);

  // Mode: recolor the curves in place, then animate with the level, or draw one still frame.
  // biome-ignore lint/correctness/useExhaustiveDependencies: size is a trigger, a new size means a new instance.
  useEffect(() => {
    const instance = wave.current;
    const colors = palette.current?.[mode];
    if (!instance || !colors) return;
    curves.current.forEach((curve, i) => {
      curve.color = colors[i];
    });
    if (reduced.current) {
      drawStill(instance, mode);
      return;
    }
    instance.setSpeed(waveSpeed(mode));
    instance.start();
    let frame = 0;
    const tick = () => {
      instance.setAmplitude(waveAmplitude(mode, levelRef.current()));
      frame = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(frame);
  }, [mode, size, levelRef]);

  return <div ref={host} className={`es-wave${dim ? " es-wave-dim" : ""}`} aria-hidden />;
}
