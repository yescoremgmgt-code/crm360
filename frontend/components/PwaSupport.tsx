"use client";

import { Download } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

export interface InstallPromptEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

declare global {
  interface Window {
    __ct360Install?: InstallPromptEvent | null;
    __ct360Installed?: boolean;
  }
}

/** The browser's install offer, caught early by the <head> script (lib/pwaBoot.ts). */
export function useInstallPrompt() {
  const [prompt, setPrompt] = useState<InstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);
  useEffect(() => {
    const read = () => {
      setPrompt(window.__ct360Install ?? null);
      setInstalled(!!window.__ct360Installed || isStandalone());
    };
    read();
    window.addEventListener("ct360-install-ready", read);
    return () => window.removeEventListener("ct360-install-ready", read);
  }, []);
  async function install(): Promise<"accepted" | "dismissed" | "unavailable"> {
    const p = window.__ct360Install;
    if (!p) return "unavailable";
    await p.prompt();
    const choice = await p.userChoice.catch(() => ({ outcome: "dismissed" as const }));
    window.__ct360Install = null; // an offer can be used only once
    setPrompt(null);
    if (choice.outcome === "accepted") setInstalled(true);
    return choice.outcome;
  }
  return { prompt, installed, install };
}

/** Already running as an installed app (home-screen icon / APK)? */
export function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia?.("(display-mode: standalone)").matches ||
    window.matchMedia?.("(display-mode: fullscreen)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true ||
    document.referrer.startsWith("android-app://")
  );
}

/** Kept for the root layout; the service worker is now registered by the <head> script. */
export function PwaSupport() {
  return null;
}

/** Header button: installs directly when the browser offers it, otherwise opens the install help page. */
export function InstallAppButton() {
  const { prompt, installed, install } = useInstallPrompt();
  const [mobile, setMobile] = useState(false);
  useEffect(() => setMobile(/Android|iPhone|iPad|iPod/i.test(navigator.userAgent)), []);
  if (installed || (!prompt && !mobile)) return null;
  const cls = "inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100";
  const inner = (
    <>
      <Download className="h-4 w-4" aria-hidden /> <span className="hidden sm:inline">Install app</span>
    </>
  );
  if (prompt) {
    return (
      <button onClick={() => void install()} className={cls} title="Install Yes Print CRM 360 as an app" aria-label="Install Yes Print CRM 360 as an app">
        {inner}
      </button>
    );
  }
  return (
    <Link href="/install" className={cls} title="How to install Yes Print CRM 360" aria-label="How to install Yes Print CRM 360">
      {inner}
    </Link>
  );
}
