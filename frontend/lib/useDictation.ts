"use client";

// Voice typing with the browser's built-in speech recognition (Chrome, Edge,
// Android Chrome, Safari 14.5+). Free, nothing to install, no API key.
// Note: Chrome/Edge send the audio to their own speech service to turn it into text.

import { useCallback, useEffect, useRef, useState } from "react";

export type DictationLang = "en-IN" | "hi-IN";
export type VoiceCommand = "send" | "clear" | "stop";

const LANG_KEY = "ct360-voice-lang";

/** Only one microphone can listen at a time: starting one stops the others. */
let stopActive: (() => void) | null = null;

/* Minimal typings: the Web Speech API is not in TypeScript's DOM library. */
interface SpeechAlternative { transcript: string }
interface SpeechResult { isFinal: boolean; 0: SpeechAlternative; length: number }
interface SpeechEvent { resultIndex: number; results: { length: number; [i: number]: SpeechResult } }
interface SpeechErrorEvent { error: string }
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: SpeechEvent) => void) | null;
  onerror: ((e: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionCtor = new () => Recognition;

function getCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/* Spoken punctuation and commands. Matched case-insensitively at word boundaries. */
const PUNCTUATION: [RegExp, string][] = [
  [/\s*\b(full stop|period)\b/gi, "."],
  [/\s*\bcomma\b/gi, ","],
  [/\s*\bquestion mark\b/gi, "?"],
  [/\s*\bexclamation mark\b/gi, "!"],
  [/\s*\b(new line|next line)\b\s*/gi, "\n"],
  [/\s*पूर्ण विराम/g, "।"],
  [/\s*(नई लाइन|नयी लाइन)\s*/g, "\n"],
];

const COMMANDS: [RegExp, VoiceCommand][] = [
  [/\bsend (the )?message\s*$/i, "send"],
  [/(मैसेज भेज दो|मैसेज भेजो|मैसेज सेंड करो)\s*$/, "send"],
  [/^\s*(clear message|clear all|delete all)\s*$/i, "clear"],
  [/^\s*(stop listening|stop recording)\s*$/i, "stop"],
  [/सुनना बंद करो\s*$/, "stop"],
];

/** Turns one finished phrase into text to insert plus an optional command. */
export function interpret(raw: string): { text: string; command: VoiceCommand | null } {
  let text = raw.trim();
  let command: VoiceCommand | null = null;
  for (const [re, cmd] of COMMANDS) {
    if (re.test(text)) {
      command = cmd;
      text = text.replace(re, "").trim();
      break;
    }
  }
  for (const [re, rep] of PUNCTUATION) text = text.replace(re, rep);
  return { text, command };
}

/** Joins dictated text onto what is already typed, with sensible spacing and capitals. */
export function appendText(current: string, addition: string): string {
  if (!addition) return current;
  const sentenceStart = !current.trim() || /[.!?।\n]\s*$/.test(current);
  let add = addition;
  if (sentenceStart) add = add.charAt(0).toUpperCase() + add.slice(1);
  if (!current || /\s$/.test(current) || /^[.,!?।\n]/.test(add)) return current + add;
  return `${current} ${add}`;
}

/** Android phones and iPhones (including the installed app) need phrase-by-phrase listening. */
function isMobile(): boolean {
  return typeof navigator !== "undefined" && /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
}

/** Stop after this many listening rounds in a row with no speech (about 20–30 seconds on phones). */
const MAX_SILENT_RUNS = 4;

function readLang(): DictationLang {
  try {
    return localStorage.getItem(LANG_KEY) === "hi-IN" ? "hi-IN" : "en-IN";
  } catch {
    return "en-IN";
  }
}

const ERRORS: Record<string, string> = {
  "not-allowed": "Microphone permission was blocked. Allow the microphone for this site in the browser's address bar, then try again.",
  "service-not-allowed": "Voice typing is blocked in this browser. Use Chrome or Edge.",
  "audio-capture": "No microphone was found on this device.",
  network: "Voice typing needs an internet connection.",
};

export function useDictation(opts: {
  onFinal: (text: string) => void;
  onCommand?: (cmd: VoiceCommand) => void;
}) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [interim, setInterimState] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [lang, setLangState] = useState<DictationLang>("en-IN");

  const rec = useRef<Recognition | null>(null);
  const restartTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const silentRuns = useRef(0);
  const lastFinal = useRef({ text: "", at: 0 });
  const interimRef = useRef("");
  const stopRef = useRef<() => void>(() => undefined);
  const wanted = useRef(false); // the user wants it on (Chrome stops by itself after silence)
  const handlers = useRef(opts);
  handlers.current = opts;
  const setInterim = useCallback((t: string) => {
    interimRef.current = t;
    setInterimState(t);
  }, []);

  useEffect(() => {
    setSupported(getCtor() !== null);
    setLangState(readLang());
    // Phones: switching apps or locking the screen turns the mic off.
    const onHide = () => {
      if (document.visibilityState === "hidden" && wanted.current) {
        wanted.current = false;
        rec.current?.abort();
        setListening(false);
      }
    };
    document.addEventListener("visibilitychange", onHide);
    return () => {
      document.removeEventListener("visibilitychange", onHide);
      wanted.current = false;
      if (restartTimer.current) clearTimeout(restartTimer.current);
      rec.current?.abort();
    };
  }, []);

  const stop = useCallback(() => {
    if (stopActive === stopRef.current) stopActive = null;
    wanted.current = false;
    if (restartTimer.current) clearTimeout(restartTimer.current);
    rec.current?.stop();
    setInterim("");
  }, [setInterim]);

  const start = useCallback(
    (language?: DictationLang) => {
      const Ctor = getCtor();
      if (!Ctor) return;
      if (stopActive && stopActive !== stopRef.current) stopActive();
      stopActive = stopRef.current;
      rec.current?.abort();
      if (restartTimer.current) clearTimeout(restartTimer.current);
      const mobile = isMobile();
      const r = new Ctor();
      r.lang = language ?? readLang();
      // Phones: "continuous" mode repeats words and misbehaves, so listen one phrase at a
      // time and start again automatically after each pause.
      r.continuous = !mobile;
      r.interimResults = true;

      let phrase = ""; // phones: the latest version of this phrase, committed when it ends
      let heard = false;

      const commit = (said: string) => {
        const now = Date.now();
        const clean = said.trim();
        // Some phones report the same finished phrase twice; ignore an immediate repeat.
        if (!clean || (clean === lastFinal.current.text && now - lastFinal.current.at < 2500)) return;
        lastFinal.current = { text: clean, at: now };
        const { text, command } = interpret(clean);
        if (text) handlers.current.onFinal(text);
        if (command === "stop") stop();
        else if (command) handlers.current.onCommand?.(command);
      };

      r.onresult = (e) => {
        heard = true;
        if (mobile) {
          // Phones resend the whole phrase so far: keep only the newest version.
          const last = e.results[e.results.length - 1];
          if (!last) return;
          const said = last[0].transcript;
          if (last.isFinal) {
            phrase = said;
            setInterim(said);
          } else {
            setInterim(said);
          }
          return;
        }
        let live = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const res = e.results[i];
          if (res.isFinal) commit(res[0].transcript);
          else live += res[0].transcript;
        }
        setInterim(live);
      };
      r.onerror = (e) => {
        if (e.error === "no-speech" || e.error === "aborted") return;
        wanted.current = false;
        setError(ERRORS[e.error] ?? `Voice typing stopped (${e.error}).`);
      };
      r.onend = () => {
        if (mobile) {
          if (phrase) commit(phrase);
          else if (heard) commit(interimRef.current); // phone ended without a final result
          phrase = "";
        }
        setInterim("");
        silentRuns.current = heard ? 0 : silentRuns.current + 1;
        if (wanted.current && silentRuns.current >= MAX_SILENT_RUNS) {
          wanted.current = false;
          setError("Stopped listening after a long silence. Tap the mic to speak again.");
        }
        if (wanted.current) {
          // Keep listening through pauses (a short gap avoids errors on phones).
          restartTimer.current = setTimeout(() => {
            if (!wanted.current) return setListening(false);
            try {
              start(r.lang as DictationLang);
            } catch {
              setListening(false);
            }
          }, mobile ? 250 : 0);
          return;
        }
        setListening(false);
      };
      rec.current = r;
      wanted.current = true;
      setError(null);
      try {
        r.start();
        setListening(true);
      } catch {
        wanted.current = false;
        setListening(false);
        setError("Could not start the microphone. Try again.");
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [stop],
  );

  stopRef.current = stop;

  const toggle = useCallback(() => {
    if (listening) return stop();
    silentRuns.current = 0;
    start();
  }, [listening, start, stop]);

  const setLang = useCallback(
    (l: DictationLang) => {
      try {
        localStorage.setItem(LANG_KEY, l);
      } catch {
        /* not saved; still used now */
      }
      setLangState(l);
      if (wanted.current) start(l);
    },
    [start],
  );

  return { supported, listening, interim, error, clearError: () => setError(null), lang, setLang, toggle, stop };
}
