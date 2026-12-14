"use client";

import { BellRing, BellOff } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { disablePush, enablePush, getPushState, sendTestPush, type PushState } from "@/lib/push";

const HELP: Record<PushState, string> = {
  on: "This phone or computer will ring for new tasks, messages, approvals and deadline reminders, even when Yes Print CRM 360 is closed.",
  off: "Turn this on so this phone or computer rings when the boss gives a task, sends a message or decides on your work.",
  blocked:
    "Notifications are blocked for Yes Print CRM 360 on this device. Android: Settings → Apps → Yes Print CRM 360 (or Chrome) → Notifications → Allow. Computer: click the lock icon next to the address → Notifications → Allow. Then reload.",
  "needs-install":
    "On iPhone, first add Yes Print CRM 360 to the Home Screen (Safari → Share → Add to Home Screen), open it from there, then turn notifications on.",
  unsupported: "This browser can't show notifications. Use Chrome or Edge, or the Yes Print CRM 360 app.",
};

/** "Phone notifications" on/off, per device. Used in Settings, My Profile and Notifications. */
export function PushCard({ compact = false }: { compact?: boolean }) {
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    getPushState().then(setState).catch(() => setState("unsupported"));
  }, []);

  async function run(fn: () => Promise<PushState | void>, done?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await fn();
      if (next) setState(next);
      if (done) setNotice(done);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!state) return null;
  const on = state === "on";

  return (
    <Card className={compact ? "p-4" : "p-5"}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 gap-3">
          {on ? (
            <BellRing className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden />
          ) : (
            <BellOff className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" aria-hidden />
          )}
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900">
              Phone notifications {on ? "are on" : "are off"}
            </h2>
            <p className="text-sm text-slate-500">{HELP[state]}</p>
          </div>
        </div>
        <div className="flex gap-2">
          {on && (
            <Button variant="secondary" disabled={busy} onClick={() => run(sendTestPush, "Test sent — it should arrive in a few seconds.")}>
              Send test
            </Button>
          )}
          {(state === "off" || on) && (
            <Button
              variant={on ? "ghost" : "primary"}
              loading={busy}
              onClick={() => run(on ? disablePush : enablePush)}
            >
              {on ? "Turn off" : "Turn on"}
            </Button>
          )}
        </div>
      </div>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      {notice && <div className="mt-3"><Alert tone="green">{notice}</Alert></div>}
    </Card>
  );
}

/** One-time banner inviting people to turn on phone notifications. */
export function PushPrompt() {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let dismissed = false;
    try {
      // v2.62: "Not now" hides the reminder for 7 days, then it asks again
      const v = localStorage.getItem("ct360-push-prompt");
      dismissed = v === "no" ? false : !!v && Date.now() - Number(v) < 7 * 86_400_000;
    } catch {
      /* ignore */
    }
    if (!dismissed) getPushState().then((s) => setShow(s === "off" && Notification.permission === "default")).catch(() => undefined);
  }, []);
  if (!show) return null;
  const close = () => {
    try {
      localStorage.setItem("ct360-push-prompt", String(Date.now()));
    } catch {
      /* ignore */
    }
    setShow(false);
  };
  return (
    <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-navy-200 bg-navy-50 px-4 py-3 text-sm text-navy-900">
      <BellRing className="h-5 w-5 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">
        {/Android|iPhone|iPad/i.test(typeof navigator !== "undefined" ? navigator.userAgent : "")
          ? "Get a ring on your phone for new tasks, group messages and approvals."
          : "Get Windows pop-up notifications on this computer for new tasks, group messages and approvals - even when the CRM is minimised."}
      </span>
      <Button
        loading={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await enablePush();
          } catch {
            /* the card in Settings / My Profile explains problems */
          }
          setBusy(false);
          close();
        }}
      >
        Turn on
      </Button>
      <button onClick={close} className="text-xs font-medium text-navy-700 hover:underline">
        Not now
      </button>
    </div>
  );
}
