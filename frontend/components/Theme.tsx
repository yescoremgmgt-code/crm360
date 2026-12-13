"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

export type ThemeChoice = "light" | "dark" | "system";
const KEY = "ct360-theme";

/** Runs before the page paints so dark mode does not flash. */
export const THEME_BOOT_SCRIPT = `try{var t=localStorage.getItem('${KEY}');if(t==='dark'||(t==='system'&&window.matchMedia('(prefers-color-scheme: dark)').matches)){document.documentElement.classList.add('dark')}}catch(e){}`;

function systemDark(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function readTheme(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "dark" || v === "system" ? v : "light";
  } catch {
    return "light";
  }
}

export function applyTheme(choice: ThemeChoice) {
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    /* storage unavailable: still apply for this visit */
  }
  const dark = choice === "dark" || (choice === "system" && systemDark());
  document.documentElement.classList.toggle("dark", dark);
  window.dispatchEvent(new CustomEvent("ct360-theme", { detail: choice }));
}

export function useTheme(): [ThemeChoice, (t: ThemeChoice) => void] {
  const [theme, setTheme] = useState<ThemeChoice>("light");
  useEffect(() => {
    setTheme(readTheme());
    const onChange = (e: Event) => setTheme((e as CustomEvent<ThemeChoice>).detail);
    window.addEventListener("ct360-theme", onChange);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onSystem = () => readTheme() === "system" && applyTheme("system");
    mq.addEventListener("change", onSystem);
    return () => {
      window.removeEventListener("ct360-theme", onChange);
      mq.removeEventListener("change", onSystem);
    };
  }, []);
  return [theme, applyTheme];
}

export function ThemeToggle() {
  const [theme, set] = useTheme();
  const dark = theme === "dark" || (theme === "system" && systemDark());
  return (
    <button
      onClick={() => set(dark ? "light" : "dark")}
      className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-700"
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Light mode" : "Dark mode"}
    >
      {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
}
