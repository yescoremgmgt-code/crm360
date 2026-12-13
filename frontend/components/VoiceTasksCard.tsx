"use client";

import { Mic, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { voiceTasksService, type TidyResult, type VoiceSettings } from "@/services/voiceTasks";

/** Boss: "Speak a task" on/off, the AI tidy-up (Groq) and the title language. */
export function VoiceTasksCard() {
  const [s, setS] = useState<VoiceSettings | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [test, setTest] = useState<(TidyResult & { sample: string }) | null>(null);

  useEffect(() => {
    voiceTasksService.get().then(setS).catch((e) => setError(errorMessage(e)));
  }, []);

  async function save(key: string, body: Parameters<typeof voiceTasksService.set>[0]) {
    setBusy(key);
    setError(null);
    try {
      setS(await voiceTasksService.set(body));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  async function runTest() {
    setBusy("test");
    setTest(null);
    try {
      setTest(await voiceTasksService.test());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Mic className="h-4 w-4 text-slate-400" aria-hidden /> Speak a task
        </h2>
        {s && <Badge tone={s.enabled ? "green" : "slate"}>{s.enabled ? "On" : "Off"}</Badge>}
      </div>
      <p className="mb-3 text-sm text-slate-500">
        Everyone can say a task in English, Hindi or Hinglish instead of typing it. Names, dates and priority are
        understood on your own system. People can only give tasks to those you allowed, and they always check the task
        before saving.
      </p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {s && (
        <>
          <Button variant={s.enabled ? "secondary" : "primary"} loading={busy === "enabled"} onClick={() => void save("enabled", { enabled: !s.enabled })}>
            {s.enabled ? "Switch off" : "Switch on"}
          </Button>

          <div className="mt-5 border-t border-slate-100 pt-4">
            <div className="mb-1 flex items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <Sparkles className="h-4 w-4 text-violet-500" aria-hidden /> AI title and description (Groq, free)
              </h3>
              <Badge tone={s.ai_available ? "green" : s.ai_configured ? "slate" : "amber"}>
                {s.ai_available ? "Working" : !s.ai_configured ? "Key missing" : "Off"}
              </Badge>
            </div>
            <p className="mb-3 text-sm text-slate-500">
              Turns what was said into a clear title, a short description and neat steps. Only the spoken sentence is sent
              to Groq. If the AI is slow or unavailable, the built-in version is used, so voice tasks always work.
            </p>
            {!s.ai_configured && (
              <div className="mb-3">
                <Alert tone="amber">
                  Add your free Groq key to <code>backend\.env</code> as <code>GROQ_API_KEY=…</code>, then restart Yes Print CRM 360.
                  The steps are in docs\VOICE_TASKS.md.
                </Alert>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" disabled={!s.ai_configured} loading={busy === "ai"} onClick={() => void save("ai", { ai_enabled: !s.ai_enabled })}>
                {s.ai_enabled ? "Turn AI off" : "Turn AI on"}
              </Button>
              <Button variant="secondary" disabled={!s.ai_configured} loading={busy === "test"} onClick={() => void runTest()}>
                Test AI
              </Button>
            </div>
            <fieldset className="mt-3">
              <legend className="mb-1.5 text-sm font-medium text-slate-700">Title and description language</legend>
              <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
                {([["english", "English (recommended)"], ["same", "Same as spoken"]] as const).map(([k, label]) => (
                  <button key={k} type="button" onClick={() => void save("lang", { title_language: k })}
                    className={cx("rounded-md px-3 py-1.5", s.title_language === k ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100")}>
                    {label}
                  </button>
                ))}
              </div>
            </fieldset>
            {test && (
              <div className={cx("mt-3 rounded-lg border p-3 text-sm", test.ok ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50")}>
                <p className="text-xs text-slate-500">Said: “{test.sample}”</p>
                {test.ok ? (
                  <>
                    <p className="mt-1"><b>Title:</b> {test.title}</p>
                    <p className="mt-0.5"><b>Description:</b> {test.description || "—"}</p>
                    {test.milestones.length > 0 && <p className="mt-0.5"><b>Steps:</b> {test.milestones.join(" → ")}</p>}
                    <p className="mt-1 text-xs text-slate-500">Took {(test.ms / 1000).toFixed(1)} s</p>
                  </>
                ) : (
                  <p className="mt-1 text-amber-900">Not working: {test.reason}</p>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </Card>
  );
}
