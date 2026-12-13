"use client";

import { Mic, MicOff } from "lucide-react";
import { useRef, type ReactNode, type RefObject } from "react";

import { appendText, useDictation } from "@/lib/useDictation";

type TextEl = HTMLInputElement | HTMLTextAreaElement;

/**
 * Put spoken words into a text box at the cursor, in a way React's onChange sees
 * (so it works with every existing form without changing its code).
 */
export function insertDictation(el: TextEl, spoken: string) {
  const multiline = el instanceof HTMLTextAreaElement;
  const text = multiline ? spoken : spoken.replace(/\s*\n\s*/g, " ");
  const value = el.value;
  const start = el.selectionStart ?? value.length;
  const end = el.selectionEnd ?? value.length;
  const before = appendText(value.slice(0, start), text);
  const rest = value.slice(end);
  let next = before + (rest && !/^[\s.,!?।]/.test(rest) ? " " : "") + rest;
  if (el.maxLength > 0 && next.length > el.maxLength) next = next.slice(0, el.maxLength);
  setNativeValue(el, next);
  const caret = Math.min(before.length, next.length);
  try {
    el.setSelectionRange(caret, caret);
  } catch {
    /* some input types don't support selection */
  }
}

function setNativeValue(el: TextEl, value: string) {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

/**
 * Wraps a text box and adds a mic button inside it (right edge).
 * `render(ref, padClass)` must put `ref` on the input/textarea and add `padClass` to its className.
 */
export function VoiceBox({
  render,
  multiline = false,
  enabled = true,
  className,
}: {
  render: (ref: RefObject<TextEl | null>, padClass: string) => ReactNode;
  multiline?: boolean;
  enabled?: boolean;
  className?: string;
}) {
  const ref = useRef<TextEl | null>(null);
  const d = useDictation({
    onFinal: (said) => {
      if (ref.current) insertDictation(ref.current, said);
    },
    onCommand: (cmd) => {
      if (cmd === "clear" && ref.current) setNativeValue(ref.current, "");
      // "send message" has no meaning outside chat: ignore it.
    },
  });
  const show = enabled && d.supported;

  return (
    <div className={className}>
      <div className="relative">
        {render(ref, show ? "pr-10" : "")}
        {show && (
          <button
            type="button"
            onClick={() => {
              d.clearError();
              if (!d.listening) ref.current?.focus();
              d.toggle();
            }}
            disabled={ref.current?.disabled}
            className={
              "absolute right-1.5 rounded-md p-1.5 disabled:opacity-40 " +
              (multiline ? "top-1.5 " : "top-1/2 -translate-y-1/2 ") +
              (d.listening
                ? "animate-pulse bg-red-50 text-red-600 hover:bg-red-100"
                : "text-slate-400 hover:bg-slate-100 hover:text-slate-600")
            }
            aria-pressed={d.listening}
            aria-label={d.listening ? "Stop voice typing" : "Voice typing"}
            title={d.listening ? "Stop voice typing" : "Speak instead of typing"}
          >
            {d.listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </button>
        )}
      </div>
      {show && d.listening && (
        <div className="mt-1 flex items-center gap-2 text-xs text-slate-500" aria-live="polite">
          <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-red-500" aria-hidden />
          <span className="min-w-0 flex-1 truncate">
            {d.interim ? <span className="italic text-slate-600">{d.interim}</span> : "Listening…"}
          </span>
          <button
            type="button"
            onClick={() => d.setLang(d.lang === "en-IN" ? "hi-IN" : "en-IN")}
            className="rounded px-1.5 py-0.5 font-semibold text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100"
            title="Switch voice language"
          >
            {d.lang === "en-IN" ? "EN" : "हिं"}
          </button>
        </div>
      )}
      {show && d.error && <p className="mt-1 text-xs text-amber-700">{d.error}</p>}
    </div>
  );
}
