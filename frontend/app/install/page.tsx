"use client";

import { CheckCircle2, Copy, Download, ExternalLink, Smartphone } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { isStandalone, useInstallPrompt } from "@/components/PwaSupport";

type Kind =
  | "in_app"          // WhatsApp / Instagram / Facebook / Telegram / Gmail in-app browser: can't install
  | "android_chrome"
  | "samsung"
  | "android_other"   // Mi browser, Opera, Firefox, UC…
  | "ios_safari"
  | "ios_other"
  | "desktop";

interface Env {
  kind: Kind;
  inAppName: string | null;
  android: string | null;
  secure: boolean;
  sw: "yes" | "no" | "unsupported" | "checking";
  manifest: "yes" | "no" | "checking";
  apk: string | null; // address of the Android app file, if one is on the server
}

function detect(): Pick<Env, "kind" | "inAppName" | "android"> {
  const ua = navigator.userAgent;
  const android = /Android\s([\d.]+)/.exec(ua)?.[1] ?? null;
  const inApp =
    /WhatsApp/i.test(ua) ? "WhatsApp" :
    /Instagram/i.test(ua) ? "Instagram" :
    /FBAN|FBAV|FB_IAB/i.test(ua) ? "Facebook" :
    /Telegram/i.test(ua) ? "Telegram" :
    /GSA\//.test(ua) ? "the Google app" :
    /; wv\)/.test(ua) ? "this app" : null;
  if (inApp) return { kind: "in_app", inAppName: inApp, android };
  if (/iPhone|iPad|iPod/i.test(ua)) {
    const safari = /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS/i.test(ua);
    return { kind: safari ? "ios_safari" : "ios_other", inAppName: null, android };
  }
  if (/Android/i.test(ua)) {
    if (/SamsungBrowser/i.test(ua)) return { kind: "samsung", inAppName: null, android };
    const chrome = /Chrome\/\d+/.test(ua) && !/EdgA|OPR|MiuiBrowser|XiaoMi|UCBrowser|Firefox|YaBrowser|HeyTap|VivoBrowser|Brave/i.test(ua);
    return { kind: chrome ? "android_chrome" : "android_other", inAppName: null, android };
  }
  return { kind: "desktop", inAppName: null, android };
}

const APK_FILES = ["/app/YesPrintCRM360.apk", "/app/CoreTeam360.apk"];

/** Public page (no login): helps each person install Yes Print CRM 360 on their phone, whatever browser they use. */
export default function InstallPage() {
  const { prompt, installed, install } = useInstallPrompt();
  const [env, setEnv] = useState<Env | null>(null);
  const [copied, setCopied] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    const base: Env = { ...detect(), secure: window.isSecureContext, sw: "checking", manifest: "checking", apk: null };
    setEnv(base);
    const swP: Promise<Env["sw"]> = "serviceWorker" in navigator
      ? navigator.serviceWorker.getRegistration("/").then((r) => (r ? "yes" : "no")).catch(() => "no")
      : Promise.resolve("unsupported");
    const mfP: Promise<Env["manifest"]> = fetch("/manifest.webmanifest", { cache: "no-store" })
      .then((r) => (r.ok ? r.json().then((j) => (j && j.name ? "yes" : "no")) : "no"))
      .catch(() => "no");
    // The new name first; the older CoreTeam360.apk still works if that is the only file.
    const apkP = (async () => {
      for (const f of APK_FILES) {
        try {
          const r = await fetch(f, { method: "HEAD", cache: "no-store" });
          if (r.ok) return f;
        } catch {
          /* try the next name */
        }
      }
      return null;
    })();
    Promise.all([swP, mfP, apkP]).then(([sw, manifest, apk]) => setEnv((e) => (e ? { ...e, sw, manifest, apk } : e)));
  }, []);

  const url = typeof window !== "undefined" ? `${window.location.origin}/` : "https://yescore.dpdns.org/";
  const host = url.replace(/^https?:\/\//, "").replace(/\/$/, "");
  const chromeIntent = `intent://${host}/install#Intent;scheme=https;package=com.android.chrome;end`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(`${url}install`);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  const standalone = typeof window !== "undefined" && isStandalone();

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-8">
      <div className="mx-auto max-w-md">
        <div className="mb-6 flex items-center gap-3">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/icons/icon-192.png?v=2" alt="" width={48} height={48} className="rounded-xl" />
          <div>
            <h1 className="text-xl font-semibold text-slate-900">Install Yes Print CRM 360</h1>
            <p className="text-sm text-slate-500">Get the app icon on your phone&apos;s home screen</p>
          </div>
        </div>

        {env?.apk && env.android && !standalone && (
          <Box tone="navy">
            <p className="mb-1 flex items-center gap-2 font-semibold"><Smartphone className="h-5 w-5" aria-hidden /> Install the Android app</p>
            <ol className="mb-3 list-decimal space-y-0.5 pl-5 text-sm">
              <li>Tap the button. The app file downloads.</li>
              <li>Open the downloaded file (from the notification or Downloads).</li>
              <li>If asked, turn on <b>Allow from this source</b>, then tap <b>Install</b>.</li>
            </ol>
            <a
              href={env.apk}
              download
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-navy-900 px-4 py-3 text-base font-semibold text-white"
            >
              <Download className="h-5 w-5" aria-hidden /> Download &amp; install app
            </a>
            <p className="mt-2 text-xs text-slate-600">
              If Play Protect warns about an unknown app, tap <b>More details → Install anyway</b>. It warns only because the app isn&apos;t
              from the Play Store. Remove any older CoreTeam 360 app first.
            </p>
          </Box>
        )}

        {(installed || standalone) && (
          <Box tone="green">
            <p className="flex items-center gap-2 font-medium"><CheckCircle2 className="h-5 w-5" aria-hidden /> Yes Print CRM 360 is installed.</p>
            <p className="mt-1 text-sm">Open it from the <b>Yes Print CRM 360</b> icon on your home screen or in your app list.</p>
          </Box>
        )}

        {!installed && !standalone && prompt && (
          <Box tone="navy">
            <p className="mb-3 text-sm">{env?.apk && env.android ? "Or install straight from Chrome:" : <>Your phone is ready. Tap the button and then <b>Install</b>.</>}</p>
            <button
              onClick={async () => {
                const r = await install();
                setMsg(r === "dismissed" ? "Install was cancelled. Tap the button again whenever you're ready." : null);
              }}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-navy-900 px-4 py-3 text-base font-semibold text-white"
            >
              <Download className="h-5 w-5" aria-hidden /> Install app
            </button>
            {msg && <p className="mt-2 text-sm text-amber-800">{msg}</p>}
          </Box>
        )}

        {env && !installed && !standalone && !prompt && !(env.apk && env.android) && <Steps env={env} chromeIntent={chromeIntent} copied={copied} onCopy={copy} />}

        <p className="mt-6 text-center text-sm">
          <Link href="/login" className="font-medium text-navy-700 hover:underline">Go to login</Link>
        </p>

        {env && (
          <details className="mt-6 rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-600">
            <summary className="cursor-pointer font-medium text-slate-700">Still not working? Phone check</summary>
            <p className="mt-2">Take a screenshot of this and send it to the Boss or Hitesh.</p>
            <ul className="mt-2 space-y-1">
              <Check ok={env.secure} label="Secure connection (https)" />
              <Check ok={env.manifest === "yes"} pending={env.manifest === "checking"} label="App details (manifest) loaded" />
              <Check ok={env.sw === "yes"} pending={env.sw === "checking"} label={env.sw === "unsupported" ? "This browser doesn't support apps" : "Offline helper (service worker) active"} />
              <Check ok={!!prompt || installed || standalone} label="Browser offered to install" />
              <li>Browser: {label(env)}{env.android ? ` · Android ${env.android}` : ""}</li>
              <li className="break-all text-[10px] text-slate-400">{typeof navigator !== "undefined" ? navigator.userAgent : ""}</li>
            </ul>
          </details>
        )}
      </div>
    </main>
  );
}

function Steps({ env, chromeIntent, copied, onCopy }: { env: Env; chromeIntent: string; copied: boolean; onCopy: () => void }) {
  const copyBtn = (
    <button onClick={onCopy} className="mt-3 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800">
      <Copy className="h-4 w-4" aria-hidden /> {copied ? "Link copied" : "Copy link"}
    </button>
  );
  switch (env.kind) {
    case "in_app":
      return (
        <Box tone="amber">
          <p className="font-medium">This page is open inside {env.inAppName}, which can&apos;t install apps.</p>
          <p className="mt-1 text-sm">Open it in Chrome instead:</p>
          {env.android ? (
            <a href={chromeIntent} className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg bg-navy-900 px-4 py-3 font-semibold text-white">
              <ExternalLink className="h-5 w-5" aria-hidden /> Open in Chrome
            </a>
          ) : (
            <p className="mt-2 text-sm">Tap the <b>⋯</b> or <b>Share</b> button and choose <b>Open in Safari</b>.</p>
          )}
          <p className="mt-3 text-sm">If that doesn&apos;t work: tap <b>⋮</b> at the top right and choose <b>Open in Chrome</b> (or <b>Open in browser</b>), or copy the link and paste it into Chrome.</p>
          {copyBtn}
        </Box>
      );
    case "android_chrome":
      return (
        <Box>
          <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
            <li>Tap Chrome&apos;s <b>⋮</b> menu at the top right.</li>
            <li>Tap <b>Install app</b>, or <b>Add to Home screen</b> and then <b>Install</b>.</li>
            <li>The <b>Yes Print CRM 360</b> icon appears on your home screen.</li>
          </ol>
          <p className="mt-3 text-xs text-slate-500">
            Don&apos;t see &quot;Install app&quot;? It may already be installed. Check your app list. If you tapped &quot;Cancel&quot; on an install
            offer earlier, use <b>Add to Home screen</b>. Also update Chrome from the Play Store if it&apos;s old.
          </p>
        </Box>
      );
    case "samsung":
      return (
        <Box>
          <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
            <li>Tap the <b>☰</b> menu at the bottom right.</li>
            <li>Tap <b>Add page to</b> → <b>Home screen</b> (or <b>Install</b> if shown).</li>
          </ol>
          <p className="mt-3 text-sm">For the best result (notifications, voice typing), use Chrome instead:</p>
          <a href={chromeIntent} className="mt-2 inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
            <ExternalLink className="h-4 w-4" aria-hidden /> Open in Chrome
          </a>
        </Box>
      );
    case "android_other":
      return (
        <Box tone="amber">
          <p className="font-medium">This browser can&apos;t install Yes Print CRM 360 properly.</p>
          <p className="mt-1 text-sm">Please use Google Chrome. It&apos;s already on almost every Android phone.</p>
          <a href={chromeIntent} className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg bg-navy-900 px-4 py-3 font-semibold text-white">
            <ExternalLink className="h-5 w-5" aria-hidden /> Open in Chrome
          </a>
          <p className="mt-2 text-xs">No Chrome? Install it free from the Play Store, then open this link in it.</p>
          {copyBtn}
        </Box>
      );
    case "ios_safari":
      return (
        <Box>
          <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
            <li>Tap the <b>Share</b> button (square with an arrow) at the bottom.</li>
            <li>Scroll down and tap <b>Add to Home Screen</b>.</li>
            <li>Tap <b>Add</b>. Open Yes Print CRM 360 from the new icon.</li>
          </ol>
          <p className="mt-3 text-xs text-slate-500">Phone notifications on iPhone need iOS 16.4 or newer and work only from the home-screen icon.</p>
        </Box>
      );
    case "ios_other":
      return (
        <Box tone="amber">
          <p className="font-medium">On iPhone, apps can only be installed from Safari.</p>
          <p className="mt-1 text-sm">Copy the link, open <b>Safari</b>, paste it, then tap <b>Share → Add to Home Screen</b>.</p>
          {copyBtn}
        </Box>
      );
    default:
      return (
        <Box>
          <p className="text-sm text-slate-700">
            Open this page on your phone: <b>{typeof window !== "undefined" ? `${window.location.host}/install` : "/install"}</b>. On a computer, Chrome
            or Edge can also install it from the install icon in the address bar.
          </p>
        </Box>
      );
  }
}

function label(env: Env): string {
  return {
    in_app: `In-app browser (${env.inAppName})`,
    android_chrome: "Chrome (Android)",
    samsung: "Samsung Internet",
    android_other: "Other Android browser",
    ios_safari: "Safari (iPhone)",
    ios_other: "Other iPhone browser",
    desktop: "Computer",
  }[env.kind];
}

function Box({ tone, children }: { tone?: "green" | "amber" | "navy"; children: ReactNode }) {
  const cls =
    tone === "green" ? "border-emerald-200 bg-emerald-50 text-emerald-900" :
    tone === "amber" ? "border-amber-200 bg-amber-50 text-amber-900" :
    tone === "navy" ? "border-navy-200 bg-navy-50 text-navy-900" : "border-slate-200 bg-white text-slate-800";
  return <div className={`mb-4 rounded-xl border p-4 ${cls}`}>{children}</div>;
}

function Check({ ok, pending, label: text }: { ok: boolean; pending?: boolean; label: string }) {
  return (
    <li className="flex items-center gap-2">
      <span className={pending ? "text-slate-400" : ok ? "text-emerald-600" : "text-red-600"}>{pending ? "…" : ok ? "✓" : "✗"}</span>
      {text}
    </li>
  );
}
