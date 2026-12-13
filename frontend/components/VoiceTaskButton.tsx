"use client";

import { Mic, MicOff, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { TaskFormModal } from "@/components/TaskFormModal";
import { Alert, Button, cx, Modal } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useDictation, type DictationLang } from "@/lib/useDictation";
import { parseVoiceTask, type VoiceDraft, type VoicePerson } from "@/lib/voiceTask";
import { tasksService } from "@/services/tasks";
import { usersService } from "@/services/users";
import { voiceTasksService, type VoiceSettings } from "@/services/voiceTasks";
import type { Task } from "@/types";

const EXAMPLES = [
  "Rahul ko kal tak Dr Mehta ki file cover design bhejni hai, urgent hai",
  "Mujhe Friday tak 15 purane clients ko follow-up call karni hai",
  "Hitesh ko next Monday tak Yes To Pharma campaign live karna hai. Pehle creatives banana, phir client approval lena",
  "सतीश को 20 तारीख तक कोटेशन भेजना है",
];

let settingsCache: VoiceSettings | null = null;

/** "Speak a task": say it in English, Hindi or Hinglish; it is understood on this device and shown as a draft. */
export function VoiceTaskButton({ onCreated }: { onCreated?: (t: Task) => void }) {
  const { user } = useAuth();
  const [settings, setSettings] = useState<VoiceSettings | null>(settingsCache);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    voiceTasksService
      .get()
      .then((r) => {
        settingsCache = r;
        setSettings(r);
      })
      .catch(() => setSettings(null));
  }, [open]);

  if (!user || !settings?.enabled) return null;
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)} title="Say the task instead of typing it">
        <Mic className="h-4 w-4" aria-hidden /> Speak a task
      </Button>
      {open && (
        <VoiceTaskFlow
          useAI={settings.ai_available}
          onClose={() => setOpen(false)}
          onCreated={(t) => { setOpen(false); onCreated?.(t); }}
        />
      )}
    </>
  );
}

function VoiceTaskFlow({ useAI, onClose, onCreated }: { useAI: boolean; onClose: () => void; onCreated: (t: Task) => void }) {
  const { user } = useAuth();
  const isBoss = user?.role === "admin";
  const [text, setText] = useState("");
  const [people, setPeople] = useState<VoicePerson[] | null>(null);
  const [draft, setDraft] = useState<VoiceDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [thinking, setThinking] = useState(false);
  const skipAI = useRef<(() => void) | null>(null);

  const dict = useDictation({ onFinal: (said) => setText((t) => (t ? `${t.trimEnd()} ${said}` : said)) });

  useEffect(() => {
    if (!user) return;
    const me: VoicePerson = { id: user.id, full_name: user.full_name };
    (isBoss ? usersService.list({ role: "employee" }).then((us) => us.filter((u) => u.is_active)) : tasksService.assignable())
      .then((list) => setPeople([me, ...list.map((u) => ({ id: u.id, full_name: u.full_name }))]))
      .catch((e) => setError(errorMessage(e)));
  }, [user, isBoss]);

  if (!user) return null;

  async function understand() {
    if (!people || !user) return;
    dict.stop();
    const me = { id: user.id, full_name: user.full_name };
    let local: VoiceDraft;
    try {
      local = parseVoiceTask(text, { people, me, isBoss });
    } catch {
      // Very old browsers (e.g. iPhone before iOS 16.4) can't run the text matching: fall back to a plain draft.
      setDraft({ title: text.trim().slice(0, 120), description: `Spoken: “${text.trim()}”`, priority: "medium", due_date: null,
        assignee_ids: isBoss ? [] : [user.id], ambiguous: [], unmatched: [], milestones: [],
        understood: ["Couldn't read the details on this phone. Please fill them in."] });
      return;
    }
    if (!useAI) {
      setDraft(local);
      return;
    }
    // Names, dates and priority come from the exact built-in understanding; the AI only words the task well.
    setThinking(true);
    const skipped = new Promise<null>((resolve) => {
      skipAI.current = () => resolve(null);
      window.setTimeout(() => resolve(null), 20_000);
    });
    const ai = await Promise.race([voiceTasksService.tidy(text).catch(() => null), skipped]);
    skipAI.current = null;
    setThinking(false);
    if (ai && ai.ok) {
      const spoken = local.description;
      setDraft({
        ...local,
        title: ai.title,
        description: [ai.description, spoken].filter(Boolean).join("\n\n"),
        milestones: ai.milestones.length ? ai.milestones : local.milestones,
        understood: [...local.understood, "Title and description written by AI"],
      });
    } else {
      setDraft({ ...local, understood: [...local.understood, ...(ai && !ai.ok ? [`AI not used: ${ai.reason}`] : [])] });
    }
  }

  if (thinking) {
    return (
      <Modal open title="Speak a task" onClose={() => skipAI.current?.()}>
        <div className="flex flex-col items-center gap-3 py-6 text-center">
          <Sparkles className="h-8 w-8 animate-pulse text-violet-600" aria-hidden />
          <p className="text-sm text-slate-700">AI is writing a clear title and description…</p>
          <Button variant="secondary" onClick={() => skipAI.current?.()}>Skip AI</Button>
        </div>
      </Modal>
    );
  }

  if (draft) {
    const others = draft.assignee_ids.some((id) => id !== user.id) || draft.ambiguous.length > 0;
    const canAssign = isBoss || (user.assign_scope ?? "none") !== "none";
    return (
      <TaskFormModal
        draft={draft}
        selfUserId={isBoss ? undefined : user.id}
        assignMode={!isBoss && canAssign && (others || draft.unmatched.length > 0)}
        onClose={onClose}
        onSaved={onCreated}
      />
    );
  }

  const langs: [DictationLang, string][] = [["en-IN", "English / Hinglish"], ["hi-IN", "हिन्दी"]];
  return (
    <Modal
      open
      size="lg"
      title="Speak a task"
      onClose={() => {
        dict.stop();
        onClose();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => { dict.stop(); onClose(); }}>Cancel</Button>
          <Button onClick={() => void understand()} disabled={text.trim().length < 4 || !people}>
            <Sparkles className="h-4 w-4" aria-hidden /> Make the task
          </Button>
        </>
      }
    >
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <p className="mb-3 text-sm text-slate-600">
        Say who it&apos;s for, what needs doing, by when, and how urgent it is. Steps can be said with &quot;pehle… phir…&quot;
        or &quot;first… then…&quot;. You&apos;ll check everything before it is saved.
      </p>

      <div className="mb-3 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="group" aria-label="Language">
        {langs.map(([l, label]) => (
          <button key={l} type="button" onClick={() => dict.setLang(l)}
            className={cx("rounded-md px-3 py-1.5", dict.lang === l ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100")}>
            {label}
          </button>
        ))}
      </div>

      <div className="flex flex-col items-center gap-2 py-2">
        {dict.supported ? (
          <button
            type="button"
            onClick={() => dict.toggle()}
            aria-pressed={dict.listening}
            aria-label={dict.listening ? "Stop listening" : "Start speaking"}
            className={cx(
              "flex h-20 w-20 items-center justify-center rounded-full text-white shadow-lg transition",
              dict.listening ? "animate-pulse bg-red-600" : "bg-navy-900 hover:bg-navy-800",
            )}
          >
            {dict.listening ? <MicOff className="h-8 w-8" aria-hidden /> : <Mic className="h-8 w-8" aria-hidden />}
          </button>
        ) : (
          <Alert tone="amber">Voice typing isn&apos;t available in this browser. Use Chrome, or type the task below.</Alert>
        )}
        <span className="text-xs text-slate-500">{dict.listening ? "Listening… tap to stop" : dict.supported ? "Tap the mic and speak" : ""}</span>
        {dict.error && <p className="text-sm text-red-700">{dict.error}</p>}
      </div>

      <label className="mb-1 block text-sm font-medium text-slate-700" htmlFor="voice-text">What you said (you can correct it)</label>
      <textarea
        id="voice-text"
        rows={4}
        value={dict.interim ? `${text}${text ? " " : ""}${dict.interim}` : text}
        onChange={(e) => setText(e.target.value)}
        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        placeholder="Your words appear here…"
      />

      <details className="mt-3 text-sm text-slate-600">
        <summary className="cursor-pointer font-medium text-slate-700">Examples</summary>
        <ul className="mt-2 space-y-1.5">
          {EXAMPLES.map((ex) => (
            <li key={ex}>
              <button type="button" className="text-left text-navy-700 hover:underline" onClick={() => setText(ex)}>“{ex}”</button>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-slate-500">
          {useAI
            ? "Names, dates and priority are understood on your own system. To write a clear title and description, only the sentence is sent to Groq, the AI service the Boss set up."
            : "Understood on your own system. Nothing is sent to an AI service."}{" "}
          The phone&apos;s voice typing (Chrome) turns speech into text.
        </p>
      </details>
    </Modal>
  );
}
