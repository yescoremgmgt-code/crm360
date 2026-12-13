"use client";

import { Mic, MicOff } from "lucide-react";

import { cx } from "@/components/ui";
import type { DictationLang } from "@/lib/useDictation";

/** Mic toggle + language switch used next to text boxes. Hidden where the browser can't do voice typing. */
export function VoiceButton({
  supported,
  listening,
  lang,
  onToggle,
  onLang,
  disabled,
}: {
  supported: boolean;
  listening: boolean;
  lang: DictationLang;
  onToggle: () => void;
  onLang: (l: DictationLang) => void;
  disabled?: boolean;
}) {
  if (!supported) return null;
  return (
    <div className="mb-1 flex items-center">
      <button
        type="button"
        onClick={onToggle}
        disabled={disabled}
        className={cx(
          "rounded-md p-2 disabled:opacity-50",
          listening ? "animate-pulse bg-red-50 text-red-600 hover:bg-red-100" : "text-slate-500 hover:bg-slate-100",
        )}
        aria-pressed={listening}
        aria-label={listening ? "Stop voice typing" : "Start voice typing"}
        title={listening ? "Stop voice typing" : "Speak your message"}
      >
        {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
      </button>
      <button
        type="button"
        onClick={() => onLang(lang === "en-IN" ? "hi-IN" : "en-IN")}
        className="rounded-md px-1.5 py-1 text-[11px] font-semibold text-slate-500 hover:bg-slate-100"
        title={lang === "en-IN" ? "Speaking English — click for Hindi" : "Speaking Hindi — click for English"}
        aria-label={lang === "en-IN" ? "Voice language English, switch to Hindi" : "Voice language Hindi, switch to English"}
      >
        {lang === "en-IN" ? "EN" : "हिं"}
      </button>
    </div>
  );
}
